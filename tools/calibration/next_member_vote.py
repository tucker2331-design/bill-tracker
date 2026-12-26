#!/usr/bin/env python3
"""After a committee approves a bill, which MEMBERS vote for it the next time? Built on next_party_vote.py's forecast.
Results: docs/testing/next_party_vote.md, "Naming the members". Internal research, nothing shown on the site.

  python3 tools/calibration/next_member_vote.py [rows.json]     rows.json: the file next_party_vote.py saved, if there is one
  python3 tools/calibration/next_member_vote.py score2027       after the 2027 session, with 2027 added to next_party_vote.YEARS

Members are learned from 2024 on (2023 has no year-ahead party forecast to learn with) and scored on 2025 and 2026.
"""
from __future__ import annotations

import collections
import hashlib
import inspect
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import next_party_vote as N  # noqa: E402
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402

COLS = ["party forecast", "patron's party", "backs this side's bills", "breaks from own party on them", "votes seen", "own latest vote on this bill", "has voted on it", "sent to the floor",
        "patron's party today", "other party today", "is the patron", "was a subcommittee", "House", "co-patron"]


def gate(rs: list, d: dict) -> np.ndarray:
    """Where the committee's own report sends the bill that day. Where the next vote really was is only known later."""
    said = [d["events"][(r["session"], r["vid"])]["desc"] for r in rs]
    return np.array(["money committee" if r["to_money"] else "other committee" if r["sub"] or re.search(r"re-?referred", t, re.I) else "floor" for r, t in zip(rs, said)])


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
    sent = gate(rs, d)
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
                X.append([G["own" if pp == side else "opp"][i], pp == side, (a[0] + 4) / (a[1] + 5), z[0] / (z[1] + 5), a[1], said.get(p, .5), p in said, sent[i] == "floor",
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


def forecast(A, y, B) -> np.ndarray:
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_depth=5, max_iter=250, learning_rate=.05, min_samples_leaf=200, l2_regularization=5., random_state=0).fit(A, y).predict_proba(B)[:, 1]


def together(lab: str, p, o, i) -> None:
    """Calls on one vote stand or fall together, so also count the votes where most of the calls were wrong."""
    sure, ok = (p >= .81) | (p <= .19), (p > .5) == (o > .5)
    if not sure.any():
        print(f"     sent to {lab}, next vote: no calls to score ({len(p)} member votes)")
        return
    v, w = np.unique(i[sure], return_inverse=True)
    wrong = np.bincount(w, ~ok[sure]) / np.bincount(w)
    print(f"     sent to {lab}, next vote: calls right {ok[sure].sum()} of {sure.sum()} ({ok[sure].mean():.1%}), can't call {(~sure).sum()} of {len(p)}; most calls wrong on {(wrong > .5).sum()} of {len(v)} votes")


def sticks(X, y, s, floor) -> None:
    """Counts only: how a member who sat on the committee votes at the next floor vote, by how they and their party voted in committee."""
    own, sat = X[:, 1] == 1, (X[:, 6] == 1) & floor
    party = np.where(own, X[:, 8], X[:, 9])
    for yr in sorted(set(s)):
        for side, q in (("patron's party", own), ("other party", ~own)):
            for lab, c in (("no while the party said yes", (X[:, 5] < .5) & (party > .65)), ("yes with the party", (X[:, 5] > .5) & (party > .65)), ("yes while the party said no", (X[:, 5] > .5) & (party < .35))):
                c = c & q & sat & (s == yr)
                if c.sum() > 20:
                    print(f"{yr} {side}, {lab}: {(y[c] < .5).sum()} of {c.sum()} voted no on the floor ({(y[c] < .5).mean():.1%})")


def main(path: str = "") -> None:
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            rs = json.load(fh)
    else:
        rs = N.rows()
    X, y, at = table(rs)
    import committee_votes as CV
    sent = gate(rs, CV.load())
    s, bill = np.array([r["session"] for r in rs])[at], np.array([r["session"] + r["bill"] for r in rs])[at]
    print(f"{len(y)} member votes on {len(set(bill))} bills")
    sticks(X, y, s, np.array([r["next"]["venue"] == "floor" for r in rs])[at])
    arms = {"party forecast only": [0, 1, 7, 11, 12], "own record and today's vote only": list(range(1, 14)), "both": list(range(14))}
    for yr in ("2025", "2026"):
        a, t = s < yr, s == yr
        g = {k: forecast(X[a][:, c], y[a], X[t][:, c]) for k, c in arms.items()}
        o, u = y[t], np.unique(bill[t], return_inverse=True)[1]
        split = (X[t, 0] > .2) & (X[t, 0] < .8) & (X[t, 1] == 0)
        for k, p in g.items():
            m = np.bincount(u, T.losses(p, o) - T.losses(g["both"], o)) / np.bincount(u)
            z = f"both beats it by z {m.mean() / (m.std(ddof=1) / len(m) ** .5):.1f}" if k != "both" else ""
            print(f"{yr} {k:33s} right {np.mean((p > .5) == (o > .5)):.1%}; other party when split {np.mean((p > .5)[split] == (o > .5)[split]):.1%} of {split.sum()}  {z}")
        for lab in ("floor", "money committee", "other committee"):
            q = sent[at[t]] == lab
            together(lab, g["both"][q], o[q], at[t][q])
        for lo in (.2, .3, .4):
            c = split & (np.abs(g["both"] - .5) >= lo)
            print(f"     split, at least {.5 + lo:.0%} sure of a member: {c.sum()} votes, right {np.mean((g['both'][c] > .5) == (o[c] > .5)):.1%}")


FROZEN = os.path.join(N.HERE, "frozen", "prereg_2027_next_member_vote.json")


def pinned() -> dict:
    return N.pinned() | {f.__name__ + " (members)": hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in (gate, table, forecast, together)}


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-26", "rule": "learn 2024 to 2026, score every member's next recorded vote after a 2027 committee report that sends the bill to the floor; a call is 81 in 100 or more either way",
                   "pass": "calls right 95% of the time or more, and most calls wrong on no more than 3% of votes",
                   "expected_from_2025_2026": {"right": [0.971, 0.969], "votes_mostly_wrong": ["26 of 1556", "36 of 2112"]}, "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    import committee_votes as CV
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved or "2027" not in N.YEARS:
        raise SystemExit(f"stopped: changed since the freeze: {moved}; 2027 in YEARS: {'2027' in N.YEARS}")
    rs = N.rows()
    X, y, at = table(rs)
    s, sent = np.array([r["session"] for r in rs])[at], gate(rs, CV.load())[at]
    t = (s == "2027") & (sent == "floor")
    if not t.any():
        raise SystemExit("stopped: no 2027 votes to score yet")
    together("floor", forecast(X[s < "2027"], y[s < "2027"], X[t]), y[t], at[t])


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else main(*sys.argv[1:])
