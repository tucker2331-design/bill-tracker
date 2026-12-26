#!/usr/bin/env python3
"""What Virginia's Senate subcommittees recommend, heard in meeting captions, and whether the full committee follows. LIS publishes nothing for them.
Results: docs/testing/committee_behaviour.md. Internal research: words, not source codes, so nothing here may be shown on the site.

  python3 tools/calibration/senate_subcommittees.py CAPTION_DIR IA_ROWS.json [sample N]"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_predict as T  # noqa: E402
from committee_behaviour import SENT, ending  # noqa: E402
from corpus import load  # noqa: E402

SUB = re.compile(r"SFAC:|Education (?:&|and) Health(?::| ?-) ?H|Education & Health:|GLAT:|Senate (?:Education|Public Education|Higher Education|Health Professions|Health Care|Health and Human Resources|Housing|Resources|Capital Outlay) Meeting")
PARENT = [(re.compile(r"SFAC|Health and Human Resources|Senate Resources|Capital Outlay"), "Finance and Appropriations"), (re.compile(r"GLAT|Housing"), "General Laws and Technology"), (re.compile("."), "Education and Health")]
GAP = r"(?: [\w',]+){0,10}"
SAID = [("put off", re.compile(rf"\b(?:MOVE|MOTION|MOVED|RECOMMEND\w*|REQUEST\w*){GAP} (?:CARRY|CARRIED|CARRYING|CONTINUED?|CONTINUING)\b|CARR(?:Y|IED|YING)(?: \w+){{0,4}} OVER\b|(?:BILL|IT)(?: WILL| BE)+ (?:CARRIED|CONTINUED)\b")),
        ("stop", re.compile(rf"PASS(?:ED|ING)?(?: \w+){{0,4}} (?:BY )?INDEFINITELY|\bP\.?B\.?I(?:'?E?D)?\b|RECOMMEND\w* (?:NOT|AGAINST) REPORT|FAILS? TO REPORT|MOTION FAILS")),
        ("later", re.compile(r"\bBY FOR (?:THE|A) (?:DAY|WEEK)|PASS(?:ED)? (?:IT |THIS |THE BILL )?BY FOR|WITHOUT (?:A )?RECOMMENDATION|TAKE (?:IT|THIS) UP (?:IN|AT) (?:THE )?FULL|HEAR (?:IT|THIS|THIS BILL) IN (?:THE )?FULL")),
        ("report", re.compile(rf"\b(?:MOVE|MOTION|MOVED|SECONDED|RECOMMEND\w*){GAP} REPORT(?:ED|ING)?\b(?! (?:ITS|OF|TO THE|TO CHAIR|BACK|DUE|ON))|\b(?:BILL|SUBSTITUTE)(?: \w+){{0,2}} (?:WILL BE|IS|BE) (?:RECOMMENDED FOR )?REPORT(?:ED|ING)|\bBILL REPORTS\b|RECOMMENDED FOR REPORTING"))]


def outcome(text: str) -> str:
    """The last motion named in the talk on the bill. "" when none is heard."""
    t = re.sub(r"\[[^\]]*\]|>>|[.?!]", " ", text.upper().replace("&GT;", ">"))
    t = re.sub(r"\s+", " ", t)
    got = [(m.end(), k) for k, p in SAID for m in p.finditer(t)]
    return max(got)[1] if got else ""


def heard(cap_dir: str, ia_rows: str) -> list:
    hold, acts = collections.defaultdict(list), {}
    for b in load()["bills"]:
        if b["bill"][:3] not in ("HB ", "SB ") or b["chief_party"] not in ("Democratic", "Republican"):
            continue
        here = b["bill"][0]
        acts[(b["session"], b["bill"])] = b
        for i, (d, t, _) in enumerate(b["actions"]):
            m = SENT.search(t) or re.search(r"re-?referred to (?:Committee on )?(.+?)(?: \(|$)", t, re.I)
            if m and here == "S":
                hold[(b["session"], b["bill"])].append((d, m[1].strip(), i))
            if re.search(r"\bpassed (?:house|senate)\b", t, re.I):
                here = "S" if re.search("passed house", t, re.I) else "H"
    out, lost = {}, collections.Counter()
    with open(ia_rows, encoding="utf-8") as fh:
        items = json.load(fh)
    for date, ident, title, added in items:
        path = os.path.join(cap_dir, f"{ident}.vtt")
        if "-senate-" not in ident or not SUB.search(title) or not "01-08" <= date[5:] <= "03-15" or not os.path.exists(path):
            continue
        parent = next(n for p, n in PARENT if p.search(title))
        ses = date[:4]
        docket = {b: h for (s, b), h in hold.items() if s == ses and any(d <= date and n == parent for d, n, _ in h)}
        with open(path, encoding="utf-8", errors="replace") as fh:
            segs = T.segments(fh.read(), set(docket))
        for bill, seg in segs.items():
            if len(seg["text"].split()) < 30:
                lost["under 30 words"] += 1
                continue
            b = acts[(ses, bill)]
            i = max(i for d, n, i in docket[bill] if d <= date and n == parent)
            after = [(k, a) for k, a in enumerate(b["actions"]) if k > i]
            left = next((a for k, a in after if re.match(r"Reported from|Rereferred|Passed by indefinitely|Continued to|Left in|Failed to report|Stricken|Incorporated|Tabled", a[1], re.I)), None)
            if left is None or left[0] < date:
                lost["the committee had already acted"] += 1
                continue
            r = {"session": ses, "bill": bill, "date": date, "meeting": ident, "parent": parent, "said": outcome(seg["text"]), "then": ending([a for _, a in after]), "when": left[0], "lag": (dt.date.fromisoformat(added[:10]) - dt.date.fromisoformat(date)).days,
                 "wait": (dt.date.fromisoformat(left[0]) - dt.date.fromisoformat(date)).days, "minority": b["standing"] == "minority", "visitor": bill[0] == "H",
                 "last_no": next((int(m[2]) / max(1, int(m[1]) + int(m[2])) for d, t, _ in reversed(b["actions"]) for m in [re.search(r"\((\d+)-Y (\d+)-N", t)] if m and d < date and "Block" not in t), -1.0), "text": seg["text"]}
            if (ses, bill, parent) not in out or out[(ses, bill, parent)]["date"] <= date:      # the last subcommittee meeting before the committee's
                out[(ses, bill, parent)] = r
    print(len(out), "bills heard by a Senate subcommittee; left out:", dict(lost))
    return list(out.values())


def main(cap_dir: str, ia_rows: str, what: str = "", n: str = "40") -> None:
    rs = heard(cap_dir, ia_rows)
    if not rs:
        print("nothing to score: no Senate subcommittee hearing found")
        return
    if what == "sample":
        rng = np.random.default_rng(7)
        rs = [r for r in rs if r["said"]]
        for i in rng.choice(len(rs), int(n), replace=False):
            r = rs[i]
            print(f"\n#{i} {r['bill']} {r['date']} {r['parent']} SAID={r['said'] or 'nothing heard'}\n   ...{r['text'][-650:]}")
        return
    print("days from the subcommittee to the committee's vote (10th, middle, 90th):", np.percentile([r["wait"] for r in rs], [10, 50, 90]), "; days until the recording was posted:", np.percentile([r["lag"] for r in rs], [10, 50, 90]))
    on = {"reported": 1, "sent on": 1, "stopped by a vote": 0, "put off to next year": 0, "left with no vote": 0}
    use = [r for r in rs if r["then"] in on]
    print(f"\n{len(use)} bills with a clear ending; the rest: {collections.Counter(r['then'] for r in rs if r['then'] not in on)}")
    for parent in ["all"] + sorted({r["parent"] for r in use}):
        v = [r for r in use if parent in ("all", r["parent"])]
        print(parent)
        for k in ("report", "put off", "stop", "later", ""):
            w = [r for r in v if r["said"] == k]
            if w:
                print(f"   heard '{k or 'nothing'}': went on {sum(on[r['then']] for r in w)} of {len(w)} ({np.mean([on[r['then']] for r in w]):.0%})   {dict(collections.Counter(r['then'] for r in w))}")
    score(use, np.array([on[r["then"]] for r in use]))


def score(rs: list, y: np.ndarray) -> None:
    """Learn on four fifths of the bills, score the rest, ten shuffles averaged; the forecast without the recommendation against the one with it."""
    from sklearn.linear_model import LogisticRegression
    rooms = sorted({r["parent"] for r in rs})
    base = np.array([[r["parent"] == p for p in rooms] + [r["minority"], r["visitor"], max(0, r["last_no"]), r["last_no"] < 0, r["visitor"] * (r["parent"] == "Finance and Appropriations")] for r in rs], float)
    said = np.array([[r["said"] == k for k in ("report", "put off", "stop", "later")] for r in rs], float)
    names = np.array([f"{r['session']} {r['bill']}" for r in rs])
    uniq = np.unique(names)
    out = {}
    for lab, X in (("without", base), ("with", np.hstack([base, said]))):
        p = np.zeros(len(y))
        for seed in range(10):
            f = dict(zip(uniq, np.random.default_rng(seed).permutation(len(uniq)) % 5))
            fold = np.array([f[n] for n in names])
            for k in range(5):
                p[fold == k] += LogisticRegression(C=1.0, max_iter=2000).fit(X[fold != k], y[fold != k]).predict_proba(X[fold == k])[:, 1] / 10
        out[lab] = p
        sure = (p >= .81) | (p <= .19)
        print(f"{lab} the recommendation: right side {np.mean((p > .5) == y):.1%}; loss {-np.mean(np.log(np.where(y == 1, p, 1 - p))):.3f}; sure on {sure.sum()} of {len(y)}, right on {np.sum(((p > .5) == y) & sure)}")
    ls = {k: -np.log(np.where(y == 1, p, 1 - p)) for k, p in out.items()}
    d = np.array([np.mean((ls["without"] - ls["with"])[names == n]) for n in uniq])
    print(f"gain per bill {d.mean():+.3f}, z {d.mean() / (d.std(ddof=1) / len(d) ** .5):+.1f} over {len(d)} bills")


if __name__ == "__main__":
    main(*sys.argv[1:])
