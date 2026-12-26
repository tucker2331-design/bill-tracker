#!/usr/bin/env python3
"""After a committee approves a bill, which MEMBERS vote for it the next time? Built on next_party_vote.py's forecast.
Results: docs/testing/next_party_vote.md, "Naming the members". Internal research, nothing shown on the site.

  python3 tools/calibration/next_member_vote.py [rows.json]     rows.json: the file next_party_vote.py saved, if there is one

Members are learned from 2024 on (2023 has no year-ahead party forecast to learn with) and scored on 2025 and 2026.
"""
from __future__ import annotations

import collections
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import next_party_vote as N  # noqa: E402
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402

COLS = ["party forecast", "patron's party", "backs this side's bills", "breaks from own party on them", "votes seen", "own latest vote on this bill", "has voted on it", "next is the floor",
        "patron's party today", "other party today", "is the patron", "was a subcommittee", "House", "co-patron"]


def table(rs: list) -> tuple:
    import committee_votes as CV
    from corpus import _party_lookup, load
    s = np.array([r["session"] for r in rs])
    G = {w: N.ahead(rs, w, N.adopted(rs, w)) for w in ("opp", "own")}
    party, person = _party_lookup()
    bills = {(b["session"], b["bill"]): b for b in load()["bills"]}
    d = CV.load()
    who = {n: (person(n) or n, party(n)) for n in {v["name"] for v in d["votes"]}}
    ballots, seq = collections.defaultdict(list), collections.defaultdict(list)
    for v in d["votes"]:
        if v["opt"] in ("yes", "no") and who[v["name"]][1] in (N.D, N.R):
            ballots[(v["session"], v["vote_id"])].append((*who[v["name"]], v["opt"] == "yes"))
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        if m and e.get("date") and e["n"] >= 5 and not N.MOTION.search(e["desc"]) and T.iso(e["date"])[:4] == ses:
            seq[(ses, f"{m[1]} {int(m[2])}")].append((T.iso(e["date"]), vid, bool(P.STOPS.search(e["desc"]))))
    votes, asks = collections.defaultdict(list), collections.defaultdict(list)
    for k, v in seq.items():
        v.sort()
        if k in bills and bills[k]["chief_party"] in (N.D, N.R):
            for x in v:
                votes[x[0]].append((k, *x[1:]))
    for i, r in enumerate(rs):
        if s[i] > "2023":
            asks[r["date"]].append(i)
    back, away = (collections.defaultdict(lambda: [0.0, 0]) for _ in range(2))
    X, Y, at = [], [], []
    for day in sorted(set(votes) | set(asks)):
        for i in asks[day]:                                  # asked before today's votes are added to anyone's record
            r = rs[i]
            k = (r["session"], r["bill"])
            b = bills[k]
            side = b["chief_party"]
            _, vid, kills = next(x for x in seq[k] if x[0] == r["next"]["date"])
            said = {p: float(y != x[2]) for x in seq[k] if x[:2] <= (day, r["vid"]) for p, _, y in ballots[(k[0], x[1])]}
            with_it = {person(c) or c for c in b["cops"]}
            for p, pp, y in ballots[(k[0], vid)]:
                a, z = back[(p, side)], away[(p, side)]
                X.append([G["own" if pp == side else "opp"][i], pp == side, (a[0] + 4) / (a[1] + 5), z[0] / (z[1] + 5), a[1], said.get(p, .5), p in said, r["next"]["venue"] == "floor",
                          r["own_yes"], r["opp_yes"], p == b["chief_key"], r["sub"], r["house"], p in with_it])
                Y.append(y != kills)
                at.append(i)
        for k, vid, kills in votes[day]:
            side, v = bills[k]["chief_party"], [(p, pp, float(y != kills)) for p, pp, y in ballots[(k[0], vid)]]
            mean = {pp: np.mean([y for _, q, y in v if q == pp]) for pp in {q for _, q, _ in v}}
            for p, pp, y in v:
                back[(p, side)][0] += y
                back[(p, side)][1] += 1
                away[(p, side)][0] += y - mean[pp]
                away[(p, side)][1] += 1
    return np.array(X, float), np.array(Y, float), np.array(at)


def main(path: str = "") -> None:
    from sklearn.ensemble import HistGradientBoostingClassifier
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rs = json.load(fh)
    else:
        rs = N.rows()
    X, y, at = table(rs)
    s, bill = np.array([r["session"] for r in rs])[at], np.array([r["session"] + r["bill"] for r in rs])[at]
    print(f"{len(y)} member votes on {len(set(bill))} bills")
    arms = {"party forecast only": [0, 1, 7, 11, 12], "own record and today's vote only": list(range(1, 14)), "both": list(range(14))}
    for yr in ("2025", "2026"):
        a, t = s < yr, s == yr
        g = {k: HistGradientBoostingClassifier(max_depth=5, max_iter=250, learning_rate=.05, min_samples_leaf=200, l2_regularization=5., random_state=0).fit(X[a][:, c], y[a]).predict_proba(X[t][:, c])[:, 1]
             for k, c in arms.items()}
        o, u = y[t], np.unique(bill[t], return_inverse=True)[1]
        split = (X[t, 0] > .2) & (X[t, 0] < .8) & (X[t, 1] == 0)
        for k, p in g.items():
            m = np.bincount(u, T.losses(p, o) - T.losses(g["both"], o)) / np.bincount(u)
            z = f"both beats it by z {m.mean() / (m.std(ddof=1) / len(m) ** .5):.1f}" if k != "both" else ""
            print(f"{yr} {k:33s} right {np.mean((p > .5) == (o > .5)):.1%}; other party when split {np.mean((p > .5)[split] == (o > .5)[split]):.1%} of {split.sum()}  {z}")
        # Calls on one vote stand or fall together, so also count the votes where most of the calls were wrong.
        p, i = g["both"], at[t]
        floor = np.array([r["next"]["venue"] == "floor" for r in rs])[i]
        money = np.array([bool(r["to_money"]) for r in rs])[i] & ~floor
        sure, ok = (p >= .81) | (p <= .19), (p > .5) == (o > .5)
        for lab, q in (("floor", floor), ("money committee", money), ("other committee", ~floor & ~money)):
            v, w = np.unique(i[q & sure], return_inverse=True)
            wrong = np.bincount(w, ~ok[q & sure]) / np.bincount(w)
            print(f"     next vote {lab}: called {(q & sure).sum()} of {q.sum()}, right {ok[q & sure].mean():.1%}; most calls wrong on {(wrong > .5).sum()} of {len(v)} votes")
        for lo in (.2, .3, .4):
            c = split & (np.abs(g["both"] - .5) >= lo)
            print(f"     split, at least {.5 + lo:.0%} sure of a member: {c.sum()} votes, right {np.mean((g['both'][c] > .5) == (o[c] > .5)):.1%}")


if __name__ == "__main__":
    main(*sys.argv[1:])
