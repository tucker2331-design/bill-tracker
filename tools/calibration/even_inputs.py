#!/usr/bin/env python3
"""Does any input of the Virginia first-vote forecast know how a bill ended? And even subject labels for the sessions where official ones do.

Found 2026-12-29 (docs/testing/first_vote.md, "Two inputs gave 2025 and 2026 away"). From 2025 on we held a bill's filed summary, and its official subjects,
far more often for one outcome than the other. A forecast that relearns weekly picks such a hint up, so 2025 and 2026 scored better than they should have.

  hints(rows)            every input's lean toward bills that passed, by session, against the sessions before it. An input that suddenly leans is a hint
  python3 tools/calibration/even_inputs.py check ROWS.pkl     prints the largest; exit 1 when one passes LIMIT or a session could not be judged
  python3 tools/calibration/even_inputs.py subjects           2025 and 2026 subjects from the labeller alone, for every bill, into subject_labels.json

Assumption: a real change in how a session votes moves an input's lean by less than LIMIT. Measured on the repaired rows the largest was .108;
before the repair the summaries moved theirs by .59, and subjects, alike bills and co-sponsors by .13 to .25.
"""
from __future__ import annotations

import json
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LIMIT = .12
FEWEST = 100                             # bills of each outcome before a session is judged
UNEVEN = ("2025", "2026")                # official subjects held for 55% and 83% of the bills that passed, 0% and 17% of those that failed
AXES = ("ip_m1", "ip_m2", "ip_b1", "ip_b2")        # the map of members: which way an axis points is arbitrary and flips between sessions
SKIP = {"yr", "y", *AXES, *(f"ra_{w}_{a}" for w in ("own", "oth") for a in AXES)}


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
    The first two sessions only set the usual spread."""
    names = [k for k, v in rows[0].items() if k not in SKIP and isinstance(v, (int, float, np.number))]
    got, out, unjudged = {}, [], []
    for s in sessions:
        now = lean([r for r in rows if r["yr"] == s and r["y"] >= 0], names)
        if now is None:
            print(f"[even_inputs] WARN DATA_ANOMALY: too few decided bills to judge {s}")
            unjudged.append(s)
            continue
        if len(got) >= 2:
            old = np.array(list(got.values()))
            far = np.maximum(np.maximum(now - old.max(0), old.min(0) - now), 0)
            out += [(round(float(f), 3), k, s) for f, k in zip(far, names)]
            if far.max() > LIMIT:
                continue                                         # a session with a hint must not widen what counts as usual
        got[s] = now
    return sorted(out, reverse=True), unjudged


def subjects() -> dict:
    """{'2025|HB 1': [subject]} from the labeller, taught by the sessions whose official subjects are whole. Unsure = no label, as in the live job."""
    import subject_label as L
    import subjects as S
    import summary_memory as SM
    with open(os.path.join(HERE, "subject_labels.json"), encoding="utf-8") as f:
        saved = json.load(f)
    texts, filed = S._abstracts(), SM.summaries()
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
    with open(argv[1], "rb") as f:
        rows = pickle.load(f)
    found, unjudged = hints(rows, [s for s in sorted({r["yr"] for r in rows}) if s >= 2021])       # summaries start in 2021
    for far, name, session in found[:10]:
        print(f"{'HINT' if far > LIMIT else 'ok':5}{far:.3f}  {name}  {session}")
    return int(not found or found[0][0] > LIMIT or bool(unjudged))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
