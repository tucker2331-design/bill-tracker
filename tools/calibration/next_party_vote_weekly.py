#!/usr/bin/env python3
"""A candidate BESIDE the locked next_party_vote.py, which it does not change. Two differences:
  1. it counts the members the locked version leaves out because the name lookup has no party for them (va_rolls.py)
  2. it is learned again at the start of each week, adding this session's bills whose next vote has already happened
Results, and the ideas that did not make it: docs/testing/next_party_vote.md, "Second round". Internal research, nothing shown on the site.

  python3 tools/calibration/next_party_vote_weekly.py            2024 to 2026, against the locked version, on the same bills and the same true votes
  python3 tools/calibration/next_party_vote_weekly.py freeze     lock it for 2027 (refuses to overwrite)
  python3 tools/calibration/next_party_vote_weekly.py score2027  after the session, once committee_votes.py and next_party_vote.YEARS hold 2027
"""
from __future__ import annotations

import datetime
import hashlib
import inspect
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import next_party_vote as N  # noqa: E402
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402
import va_rolls as VR  # noqa: E402

FROZEN = os.path.join(N.HERE, "frozen", "prereg_2027_next_party_vote_weekly.json")
ENOUGH = 50                 # this session's settled bills needed before a week learns from them


def weekly(rs, who, X, years) -> np.ndarray:
    """N.ahead(), learned again each week. The title score stays as it was at the start of the year."""
    s, y = np.array([r["session"] for r in rs]), np.array([r["next"][who] for r in rs])
    date, settled = np.array([r["date"] for r in rs]), np.array([r["next"]["date"] for r in rs])
    out = np.full(len(rs), np.nan)
    for yr in years:
        a, b = np.flatnonzero(s < yr), np.flatnonzero(s == yr)
        tr, q = [rs[i] for i in a], np.full(len(rs), np.nan)
        g = np.array([T.hash_group(r) for r in tr]) % 5
        for f in range(5):
            q[a[g == f]] = N.words([r for r, z in zip(tr, g) if z != f], [r for r, z in zip(tr, g) if z == f], y[a][g != f])
        q[b] = N.words(tr, [rs[i] for i in b], y[a])
        Z = np.c_[X, q]
        week = np.array([datetime.date.fromisoformat(d).isocalendar()[:2] for d in date[b]])
        for w in np.unique(week, axis=0):
            now = b[(week == w).all(1)]
            known = b[settled[b] < min(date[now])]
            learn = np.r_[a, known] if len(known) >= ENOUGH else a
            out[now] = N.fit(Z[learn], y[learn], Z[now])
    return out


def both(years) -> tuple:
    """The locked forecast on its own rows, this one on the fuller rows; compared on bills both have, against the fuller count of the true vote."""
    old = N.rows()
    a, b = N.ahead(old, "opp", N.base(old), False), N.ahead(old, "opp", N.adopted(old, "opp"))
    with VR.in_place(()):
        new = N.rows()
        c = weekly(new, "opp", N.adopted(new, "opp"), years)
    at = {(r["session"], r["bill"], r["vid"]): i for i, r in enumerate(old)}
    pairs = [(at[k], j) for j, r in enumerate(new) if r["session"] in years for k in [(r["session"], r["bill"], r["vid"])] if k in at]
    i, j = (np.array(v, int) for v in zip(*pairs)) if pairs else (np.zeros(0, int),) * 2
    return [new[k] for k in j], a[i], b[i], c[j], sum(r["session"] in years for r in new)


def report(years) -> None:
    rs, start, locked, mine, seen = both(years)
    if not rs:
        raise SystemExit("stopped: nothing to score yet")
    s, hard = np.array([r["session"] for r in rs]), (start > .2) & (start < .8)
    print(f"{len(rs)} approvals both can score, {hard.sum()} hard; {seen - len(rs)} more that only this one can score")
    for lab, q in [("all", np.ones(len(rs), bool)), ("hard", hard)] + [(f"hard {y}", hard & (s == y)) for y in years]:
        P.report([r for r, z in zip(rs, q) if z], locked[q], mine[q], "opp", f"over locked, {lab}")


def pinned() -> dict:
    return N.pinned() | {f"{f.__name__} (weekly)": hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in (weekly, both, VR._key, VR.by_company, VR.lookup, VR.everything, VR.in_place)} | {
        "ENOUGH": str(ENOUGH)}


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-28", "rule": "score every 2027 approval the locked next_party_vote.py also scores; hard is the same as there", "pass": "other party, hard bills: z of 3 or more over the locked version",
                   "caution": "picked from 26 versions of 6 ideas tried on 2024 to 2026, and most of its gain is 2024, when the locked version had one past year to learn from; 2025 and 2026 gained little",
                   "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved or "2027" not in N.YEARS:
        raise SystemExit(f"stopped: changed since the freeze: {moved}; 2027 in YEARS: {'2027' in N.YEARS}")
    report(("2027",))


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else report(("2024", "2025", "2026"))
