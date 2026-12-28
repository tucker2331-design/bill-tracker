#!/usr/bin/env python3
"""Pennsylvania's past roll calls in one small committed file, so the daily job never downloads five sessions of zips.

  python3 tools/calibration/pa/pa_vote_pack.py     # rebuild votes_pack.json.gz from the Open States zips (MANIFEST.json)

What is in it: every 2017-2026 roll call on a House or Senate bill with the members who voted yes and no, as
pa_batch3.load reads them (a voter it could not name is left out there and counted: 4,015 of 2.1 million ballots).
Newer sessions come from the Member_Votes tab, never from here. Source: Open States session CSVs, public domain (CC0).
"""
from __future__ import annotations

import collections
import gzip
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.join(HERE, "votes_pack.json.gz")


def load(path=PACK):
    """[{session, bill 'HB 12', date, chamber, room (''=floor), action, yes: [(who, party)], no: [...]}]"""
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    who = [tuple(w) for w in d["voters"]]
    return [{"session": s, "bill": b, "date": day, "chamber": ch, "room": room, "action": act,
             "yes": [who[i] for i in y], "no": [who[i] for i in n]} for s, b, day, ch, room, act, y, n in d["roll_calls"]]


def build():
    sys.path.insert(0, HERE)
    import pa_batch3 as B3
    F = B3.frame()
    E, B, unresolved = B3.load(F)
    bills = {(s, f"{b}B {n}") for s, b, n in zip(F.session, F.body, F.number)}
    B = B[B.opt.isin(["yes", "no"]) & B.party.isin(["D", "R"]) & B.who.notna()]
    voters = sorted(set(zip(B.who, B.party)))
    ix = {w: i for i, w in enumerate(voters)}
    side = collections.defaultdict(lambda: ([], []))
    for e, w, p, o in zip(B.eid, B.who, B.party, B.opt):
        side[e][o == "no"].append(ix[w, p])
    rows = []
    for r in E.sort_values(["date", "session", "bill", "eid"], na_position="last").itertuples():
        if (r.session, r.bill) in bills and r.date and r.eid in side:
            y, n = side[r.eid]
            rows.append([r.session, r.bill, r.date, r.chamber, r.org if r.committee else "", r.action, sorted(y), sorted(n)])
    d = {"source": "Open States Pennsylvania session CSVs, 2017-2026 (CC0); files and hashes in tools/historical_cache/pa/openstates",
         "ballots_not_named": int(sum(unresolved.values())), "voters": voters, "roll_calls": rows}
    with open(PACK, "wb") as fh:
        fh.write(gzip.compress(json.dumps(d, separators=(",", ":")).encode(), 9, mtime=0))
    print(f"{len(rows):,} roll calls, {sum(len(r[6]) + len(r[7]) for r in rows):,} ballots, {os.path.getsize(PACK):,} bytes")


if __name__ == "__main__":
    build()
