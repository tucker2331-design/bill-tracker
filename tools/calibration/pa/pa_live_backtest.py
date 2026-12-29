#!/usr/bin/env python3
"""pa_live_calls run on last session as it stood on one day, scored against what happened. Prints counts.

What it can't copy: PA's feed no longer lists last session's committees, so a room's members are whoever had voted in it
in the 120 days before (in January, whoever voted there first). Co-sponsors are the final list.
"""
import collections
import datetime
import json

import numpy as np

import pa_corpus
import pa_live_calls as L
import pa_member_model as MM
import pa_vote_pack

CODE = "2025_0"


def main(day):
    D = pa_corpus.load()
    pack = pa_vote_pack.load()
    before = [r for r in pack if r["date"] < day]
    mine = [r for r in pack if r["session"] == CODE and r["room"]]
    lo = (datetime.date.fromisoformat(day) - datetime.timedelta(days=120)).isoformat()
    roster = collections.defaultdict(dict)
    for r in mine:
        room = (r["chamber"], L.committee_key(r["room"]))
        if lo <= r["date"] < day:
            roster[room].update(r["yes"] + r["no"])
    for r in mine:
        room = (r["chamber"], L.committee_key(r["room"]))
        if room not in roster:
            roster[room].update(r["yes"] + r["no"])
    people = {w: (w, p) for room in roster.values() for w, p in room.items()}
    first = {}
    for r in sorted(mine, key=lambda r: r["date"]):
        first.setdefault((r["bill"].replace(" ", ""), r["chamber"]), r)
    voted = {k for k, r in first.items() if r["date"] < day}
    until = datetime.date.fromisoformat(day) - datetime.timedelta(days=1)
    places = {}
    for b in D[CODE]["bills"]:
        if b["intro_date"] and b["intro_date"] <= until and not (b["law"] and all(a[0] and a[0] <= until for a in b["actions"])):
            places[f"{b['body']}B{b['number']}"] = L.place_of(b["actions"], until)
    chosen, why, _lost = L.plan(places, voted, {k: sorted(v) for k, v in roster.items()}, people)
    majority = {(s, c): m for s, d in D.items() for c, m in d["majority"].items()}
    te, ev, st = L.predict(D, before, CODE, chosen, majority, day)
    print(json.dumps({"day": day, "open_bills": len(places), "reasons": dict(collections.Counter(why.values())), **st}))
    spending = {b for _s, b in MM.spending_bills({CODE: D[CODE]})}
    rows = L.list_rows(te, ev, chosen, {w: w for w in people}, collections.defaultdict(str, {k: k[1] for k in roster}), "2025", spending=spending)
    size = [len(r[10]) for r in rows.values()]
    print(f"lists {len(rows)}, members {sum(r[4] for r in rows.values())}, called {sum(r[6] for r in rows.values())}, "
          f"{sum(size) / 1e6:.1f} MB of lists, longest {max(size):,}")
    n = collections.Counter()
    for bill, who, ch, p, same in zip(te.bill, te.who, te.chamber, te.p, te.same_party):
        r = first.get((bill.replace(" ", ""), ch))
        if r is None:
            continue
        cast = {**{w: 1 for w, _p in r["yes"]}, **{w: 0 for w, _p in r["no"]}}
        ahead = (datetime.date.fromisoformat(r["date"]) - datetime.date.fromisoformat(day)).days
        span = "within 7 days" if ahead <= 7 else "8 to 30 days" if ahead <= 30 else "31 to 90 days" if ahead <= 90 else "later"
        if who not in cast:
            n["listed, did not vote"] += 1
            continue
        y = cast[who]
        n["voted"] += 1
        n["no votes"] += not y
        if MM.call_of(p) == "yes" and (same or bill not in spending):
            for k in ("all", span) + (() if same else ("other party",)):
                n["called " + k] += 1
                n["called right " + k] += y
        else:
            n["no votes among can't call"] += not y
    got = [k for k in ((b, c["chamber"]) for b, c in chosen.items()) if k in first]
    n["bills that got a vote"] = len(got)
    listed = {(b, c["chamber"]): {m[0] for m in c["members"]} for b, c in chosen.items()}
    n["voters"] = sum(len(first[k]["yes"] + first[k]["no"]) for k in got)
    n["voters not listed"] = sum(w not in listed[k] for k in got for w, _p in first[k]["yes"] + first[k]["no"])
    for k in sorted(n):
        print(f"  {k}: {int(np.int64(n[k])):,}")
    return 0
