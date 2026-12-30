#!/usr/bin/env python3
"""Does any input of the Virginia first-vote forecast know how a bill ended? And even subject labels for the sessions where official ones do.

Found 2026-12-29 (docs/testing/first_vote.md, "Two inputs gave 2025 and 2026 away"). From 2025 on we held a bill's filed summary, and its official subjects,
far more often for one outcome than the other. A forecast that relearns weekly picks such a hint up, so 2025 and 2026 scored better than they should have.

  hints(rows)            every input's lean toward bills that passed, by session, against the sessions before it. An input that suddenly leans is a hint
  python3 tools/calibration/even_inputs.py check ROWS.pkl     prints the largest; exit 1 when one off a bill's own record passes LIMIT or a session could not be judged
  python3 tools/calibration/even_inputs.py wording            phrases in the filed summaries that nearly only one result carries; exit 1 when there are any
  python3 tools/calibration/even_inputs.py subjects           2025 and 2026 subjects from the labeller alone, for every bill, into subject_labels.json

Assumption: a real change in how a session votes moves an input's lean by less than LIMIT. Measured on the repaired rows the largest was .108;
before the repair the summaries moved theirs by .59, and subjects, alike bills and co-sponsors by .13 to .25.
"""
from __future__ import annotations

import collections
import json
import os
import pickle
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LIMIT = .12
FEWEST = 100                             # bills of each outcome before a session is judged
COMMON, ONE_SIDED = 40, .04              # a phrase in 40 bills or more, 4% or fewer of them on the other side. Real wording reached 35 (for taxable years, 2025)
UNEVEN = ("2025", "2026")                # official subjects held for 55% and 83% of the bills that passed, 0% and 17% of those that failed
AXES = ("ip_m1", "ip_m2", "ip_b1", "ip_b2")        # the map of members: which way an axis points is arbitrary and flips between sessions
SKIP = {"yr", "y", *AXES, *(f"ra_{w}_{a}" for w in ("own", "oth") for a in AXES)}

# Inputs counted from votes taken on earlier days, by member, sponsor or room. first_vote.features fills them before it learns from the day's own votes,
# so they can't know a bill's result; they move with which committees vote first in a year. Shown and counted, never a stop.
# Everything else comes off the bill's own record (summary, subject, sponsors, twins, alike bills), and so does any new input nobody has placed yet.
COUNTED = {"defect", "mdef_ses", "room_rate", "room_n", "pat_rate", "pat_n", "mroom_rate", "mroom_n", "k_mroom", "n_mroom", "mpat_rate", "mpat_n", "k_mpat", "n_mpat",
           "subroom_rate", "subroom_n", "ses_rate", "ses_n", "pat_in_room"}


def stops(name: str) -> bool:
    """Does a hint in this input stop a run? Room averages (ra_own_, ra_oth_) follow the input they average."""
    return re.sub(r"^ra_(own|oth)_", "", name) not in COUNTED


def lean(rows, names) -> np.ndarray | None:
    """Per input: how often a bill that passed its first vote ranks above one that failed (.5 = no lean). None when there are too few to say."""
    from scipy.stats import rankdata
    at = np.unique([str(r["bill"]) for r in rows], return_inverse=True)[1]
    n = np.bincount(at)
    ok = np.bincount(at, [r["y"] for r in rows]) / n > .5
    yes, no = int(ok.sum()), int((~ok).sum())
    if min(yes, no) < FEWEST:
        return None
    out = []
    for k in names:
        rank = rankdata(np.bincount(at, [float(r[k] or 0) for r in rows]) / n)
        out.append((rank[ok].sum() - yes * (yes + 1) / 2) / (yes * no))
    return np.array(out)


def hints(rows, sessions) -> tuple[list, list]:
    """([(how far outside the earlier sessions, input, session)], largest first; [sessions it could not judge]).
    The first two sessions only set the usual spread. Whether a hint stops a run: stops(input)."""
    names = [k for k, v in rows[0].items() if k not in SKIP and isinstance(v, (int, float, np.number))]
    by = {s: [r for r in rows if r["yr"] == s and r["y"] >= 0] for s in sessions}
    usual, out, unjudged = [], [], []
    for s in sessions:
        now = lean(by[s], names)
        if now is None:
            print(f"[even_inputs] WARN DATA_ANOMALY: too few decided bills to judge {s}")
            unjudged.append(s)
            continue
        if len(usual) >= 2:
            # A session still running is held against the same stretch of the earlier ones: which committees vote first moves many inputs for a few weeks.
            # An earlier session with too few bills by that day is used whole.
            upto = max(r.get("day", 1) for r in by[s])
            old = []
            for e in usual:
                same = lean([r for r in by[e] if r.get("day", 1) <= upto], names)
                old.append(lean(by[e], names) if same is None else same)
            old = np.array(old)
            far = np.maximum(np.maximum(now - old.max(0), old.min(0) - now), 0)
            out += [(round(float(f), 3), k, s) for f, k in zip(far, names)]
            if far.max() > LIMIT:
                continue                                         # a session with a hint must not widen what counts as usual
        usual.append(s)
    return sorted(out, reverse=True), unjudged


def wording(texts, passed) -> list:
    """[(session, phrase, bills that passed with it, bills that failed with it)]: phrases of one to three words that nearly only one result carries.

    Each session alone, because a hint that is there every year never looks like a change. texts and passed: {(session, bill): text / True or False}."""
    count = collections.defaultdict(lambda: [0, 0])
    for k, text in texts.items():
        if k in passed:
            w = re.findall(r"[a-z]+", text.lower())
            for phrase in {" ".join(w[i:i + n]) for n in (1, 2, 3) for i in range(len(w) - n + 1)}:
                count[k[0], phrase][not passed[k]] += 1
    return sorted((s, p, yes, no) for (s, p), (yes, no) in count.items() if yes + no >= COMMON and min(yes, no) <= ONE_SIDED * (yes + no))


def subjects() -> dict:
    """{'2025|HB 1': [subject]} from the labeller, taught by the sessions whose official subjects are whole. Unsure = no label, as in the live job."""
    import subject_label as L
    import subjects as S
    import summary_memory as SM
    with open(os.path.join(HERE, "subject_labels.json"), encoding="utf-8") as f:
        saved = json.load(f)
    texts, filed = S._abstracts(), SM.summaries(heading=True)
    S._abstracts = lambda: {**{k: v for k, v in texts.items() if k[0] not in UNEVEN}, **{k: v for k, v in filed.items() if k[0] in UNEVEN}}
    d = S.build()
    bills = {(r["session"], r["bill"]): r for r in d["bills"]}
    known = {tuple(k.split("|", 1)): set(v) for k, v in saved["labels_coarse"].items() if k[:4] not in UNEVEN}
    model, cut = L.Model(bills, known, d["vocab"]), saved["measured"]["coarse"]["accept_conf"]
    out = {k: v for k, v in saved["labels_coarse"].items() if k[:4] not in UNEVEN}
    for (s, b), r in bills.items():
        if s in UNEVEN:
            label, sure, _ = model.predict(r)
            if label is not None and sure >= cut:
                out[f"{s}|{b}"] = [label]
    return {**saved, "labels_coarse": out}


def main(argv) -> int:
    if argv[:1] == ["subjects"]:
        new = subjects()
        with open(os.path.join(HERE, "subject_labels.json"), "w", encoding="utf-8") as f:
            json.dump(new, f, indent=0, sort_keys=True)
        print({s: sum(k.startswith(s) for k in new["labels_coarse"]) for s in UNEVEN})
        return 0
    if argv[:1] == ["wording"]:
        import corpus
        import summary_memory as SM
        bad = wording(SM.summaries(), {(b["session"], b["bill"]): b["passed"] for b in corpus.load()["bills"]})
        for s, phrase, yes, no in bad:
            print(f"HINT {s}  {phrase!r}: {yes} bills that passed, {no} that failed")
        return int(bool(bad))
    with open(argv[1], "rb") as f:
        rows = pickle.load(f)
    found, unjudged = hints(rows, [s for s in sorted({r["yr"] for r in rows}) if s >= 2021])       # summaries start in 2021
    for far, name, session in found[:max(10, sum(far > LIMIT for far, _, _ in found))]:
        print(f"{('HINT' if stops(name) else 'shown') if far > LIMIT else 'ok':6}{far:.3f}  {name}  {session}")
    over = [name for far, name, _ in found if far > LIMIT]
    print(f"{sum(map(stops, over))} over the limit of {LIMIT} from bills' own records, {len(over) - sum(map(stops, over))} from counts of earlier votes")
    return int(not found or any(map(stops, over)) or bool(unjudged))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
