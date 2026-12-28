#!/usr/bin/env python3
"""Pennsylvania bill fate, round 6: round 5 plus how many co-sponsors sit on the bill's first committee.
Results: docs/testing/pa_replication.md, "Bill fate, round 6". Internal research, nothing shown on the site. Rounds 4 and 5 stay locked and unchanged.

Who sits in a room is read from named roll calls (Open States, CC0) dated before the bill was filed: this session's if there are any, else last session's.
ASSUMED: the co-sponsor list is the one from filing day. PA's file is undated and lists late signers too, at the end (13 of 13 changes between two copies,
2026-10-31 and 2026-12-28). How it could break: supporters who join because a bill is moving would flatter this score. What would show it: `first eight signers`,
printed beside it, can't hold most late signers; and in 2027 the lists should be saved on filing day.

  python3 tools/calibration/pa/pa_fate_v6.py [freeze | score2027]        the same three uses as pa_fate_v4.py
"""
from __future__ import annotations

import collections
import hashlib
import inspect
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_batch3 as B3  # noqa: E402
import pa_corpus  # noqa: E402
import pa_fate_v4 as V  # noqa: E402
import pa_fate_v5 as V5  # noqa: E402

FROZEN = os.path.join(V.HERE, "..", "frozen", "prereg_2027_pa_fate_v6.json")
RESULTS = os.path.join(V.HERE, "results_fate_v6.json")
SCORED = ("2019_0", "2021_0", "2023_0", "2025_0")      # named votes start in 2017
HELD_OUT = "2021_0"                                    # scored once, after the version was final


def signers(F) -> list:
    """Each bill's co-sponsors in list order, spelled the way the roll calls spell them."""
    with open(pa_corpus.CACHE, "rb") as fh:
        data = pickle.load(fh)["data"]
    by = {(s, b["sid"]): [f"{c['body'] or b['body']}|{B3.norm(c['surname'])}" for c in sorted(b["cosponsors"], key=lambda c: int(c["seq"] or 999))]
          for s, d in data.items() for b in d["bills"]}
    return [by.get(k, []) for k in zip(F.session, F.sid)]


def room_seats(F) -> dict:
    """(session, chamber, room) -> {member: (first roll call there, party)}."""
    E, B, _unresolved = B3.load(F)
    com = E[E.committee & E.chamber.notna()][["eid", "session", "chamber", "org", "date"]]
    j = B.dropna(subset=["who"]).merge(com, on="eid")
    j["room"], j["day"] = j.org.map(V.V3.room_key), pd.to_datetime(j.date, errors="coerce")
    seats: dict = collections.defaultdict(dict)
    for (s, b, r, w, p), t in j.dropna(subset=["day"]).groupby(["session", "chamber", "room", "who", "party"]).day.min().items():
        seats[s, b, r][w] = (t, p)
    return seats


def signers_in_room(F, seats, lists) -> np.ndarray:
    """[seats known this session, known from last session, majority signers, their share, minority signers, their share, seats seen]"""
    s_all = sorted(F.session.unique())
    before, out = dict(zip(s_all[1:], s_all)), []
    for s, b, c, d, names, maj in zip(F.session, F.body, F.cmte, F.intro, lists, F.majority):
        r, names = V.V3.room_key(c), set(names)
        now = {w: p for w, (t, p) in seats.get((s, b, r), {}).items() if pd.notna(d) and t < d}
        old = {w: p for w, (t, p) in seats.get((before.get(s), b, r), {}).items()}
        room = now or old
        mine, theirs = [w in names for w, p in room.items() if p == maj], [w in names for w, p in room.items() if p != maj]
        out.append([bool(now), bool(old and not now), sum(mine), np.mean(mine) if mine else 0, sum(theirs), np.mean(theirs) if theirs else 0, len(room)])
    return np.array(out, float)


def ahead(F, G, extra, scored=SCORED) -> np.ndarray:
    """Round 5's two models, with `extra` inputs beside the old ones. Each session learned from earlier ones only."""
    from sklearn.ensemble import ExtraTreesClassifier
    s, ses, y = sorted(F.session.unique()), F.session.to_numpy(), F.out.to_numpy()
    Z, out = np.hstack([G[n] for n in V5.NAMES[:-1]] + [V5.filed_together(F)] + extra), np.full(len(F), np.nan)
    for t in scored:
        a, b = ses < t, ses == t
        w = np.array([V.DECAY ** (s.index(t) - s.index(x)) for x in ses[a]])
        more = ExtraTreesClassifier(**V5.TREES).fit(Z[a], y[a], sample_weight=w).predict_proba(Z[b])[:, 1]
        out[b] = (1 - V5.SHARE) * V.fit(Z[a], y[a], w, Z[b]) + V5.SHARE * more
    return out


def report(F, scored=SCORED) -> dict:
    G, seats, lists = V.inputs(F), room_seats(F), signers(F)
    whole = signers_in_room(F, seats, lists)
    got = {"round 5": ahead(F, G, [], scored), "round 6": ahead(F, G, [whole], scored),
           "first eight signers": ahead(F, G, [signers_in_room(F, seats, [x[:8] for x in lists])], scored)}
    y, ses, old = F.out.to_numpy(), F.session.to_numpy(), got["round 5"]
    q = ~np.isnan(old)
    hard = q & (old >= .2) & (old < .8)
    print(f"bills with no known seats in their room: {int((q & (whole[:, 6] == 0)).sum())} of {int(q.sum())}")
    res = {lab: V.show(F, got, "round 5", m, scored) for lab, m in (("every bill", q), ("hard bills", hard))}
    for t in scored:
        c = q & (ses == t)
        res[t] = {k: {"hard bills called right": round(float(((p[hard & c] >= .5) == (y[hard & c] == 1)).mean()), 4),
                      "at least 80% sure: bills, right": [int(m.sum()), round(float(((p[m] >= .5) == (y[m] == 1)).mean()), 3)]}
                  for k, p in got.items() for m in [c & ((p >= .8) | (p < .2))]}
    n = whole[:, 2]
    res["got out, by majority co-sponsors in the room"] = {lab: [int(m.sum()), round(float(y[m].mean()), 3)] for lab, lo, hi in (("0", 0, 0), ("1", 1, 1), ("2 or 3", 2, 3), ("4 or more", 4, 99))
                                                         for m in [q & (whole[:, 6] > 0) & (F.in_maj.to_numpy() == 1) & (n >= lo) & (n <= hi)] if m.any()}
    print(json.dumps({k: v for k, v in res.items() if k not in ("every bill", "hard bills")}, indent=1))
    return res


def pinned() -> dict:
    mine = (signers, room_seats, signers_in_room, ahead, B3.load, B3.norm, B3.resolve)
    return V5.pinned() | {f"v6 {f.__name__}": hashlib.sha256(inspect.getsource(f).encode()).hexdigest() for f in mine}


def main() -> None:
    res = report(V.V3.frame().reset_index(drop=True))
    with open(RESULTS, "w", encoding="utf-8") as fh:
        json.dump({"held out, scored once": HELD_OUT} | res, fh, indent=1)
        fh.write("\n")


def freeze() -> None:
    if os.path.exists(FROZEN):
        raise SystemExit("stopped: already frozen, and a frozen forecast is never rewritten")
    with open(FROZEN, "w", encoding="utf-8") as fh:
        json.dump({"frozen_on": "2026-12-28", "rule": "learn every session to 2025-26, score every 2027-28 House and Senate bill on what was known the day it was filed, once the session is over",
                   "pass": "z of 3 or more over round 5, one value per title", "code_sha256": pinned()}, fh, indent=1)
        fh.write("\n")


def score2027() -> None:
    with open(FROZEN, encoding="utf-8") as fh:
        want = json.load(fh)["code_sha256"]
    moved = [k for k, v in pinned().items() if want.get(k) != v]
    if moved:
        raise SystemExit(f"stopped: changed since the freeze: {moved}")
    if "2027_0" not in V.V3.pa_batch3.frame.__globals__["SESSIONS"]:
        raise SystemExit("stopped: no 2027-28 bills to score yet")
    report(V.V3.frame().reset_index(drop=True), ("2027_0",))


if __name__ == "__main__":
    {"freeze": freeze, "score2027": score2027}[sys.argv[1]]() if sys.argv[1:] in (["freeze"], ["score2027"]) else main()
