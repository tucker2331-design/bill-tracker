#!/usr/bin/env python3
"""Does rewriting a bill in committee bring the other party round by the next vote? Results: docs/testing/next_party_vote.md.

  python3 tools/calibration/next_party_moves.py [rows.json]     rows.json: the file next_party_vote.py saved, if there is one

Expected share: the next_party_vote.py inputs WITHOUT "was it changed", in five parts split by bill. Then: did changed bills do better than expected?"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import next_party_vote as N  # noqa: E402
import transcript_predict as T  # noqa: E402


def main(path: str = "") -> None:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rs = json.load(fh)
    else:
        rs = N.rows()
    y, x = np.array([r["next"]["opp"] for r in rs]), np.array([r["opp_yes"] for r in rs])
    X = np.hstack([np.delete(N.base(rs), N.BASE.index("changed"), 1), N.twin_votes(rs), N.similar(rs, "opp"), N.who_voted(rs)])
    fold, p = np.array([T.hash_group(r) for r in rs]) % 5, np.zeros(len(rs))
    for f in range(5):
        p[fold == f] = N.fit(X[fold != f], y[fold != f], X[fold == f])
    changed, bill = np.array([r["changed"] for r in rs]), np.array([r["session"] + r["bill"] for r in rs])
    for name, q in (("all yes today", x == 1), ("split today", (x > 0) & (x < 1)), ("all no today", x == 0)):
        print(f"other party {name}: {q.sum()} approvals; yes share today {x[q].mean():.0%}, next time {y[q].mean():.0%}")
        for lab, w in (("changed", changed), ("not changed", ~changed)):
            c = q & w
            u = np.unique(bill[c], return_inverse=True)[1]
            m = np.bincount(u, (y - p)[c]) / np.bincount(u)
            print(f"    {lab}: {c.sum()}, next time {y[c].mean():.0%}, beyond expected {m.mean():+.3f} (z {m.mean() / (m.std(ddof=1) / len(m) ** .5):+.1f})")


if __name__ == "__main__":
    main(*sys.argv[1:])
