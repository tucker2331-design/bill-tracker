#!/usr/bin/env python3
"""Virginia roll calls 2019 to 2026 in one shape, for forecast candidates. Internal research, nothing shown on the site.

Two things the locked forecasts (next_party_vote.py and what is built on it) do not have, and which this adds BESIDE them:
  1. 2019 to 2022, from the Open States session files (CC0, manifest in tools/historical_cache/openstates_va), so a forecast learns from more years.
  2. The members whose party the shared name lookup cannot find (Hashmi, Ware, both Fowlers, Guzman, Brewer, Morrissey). Their votes were left out of every
     party count. Their party is worked out from whom they vote with, and that method is checked on the members whose party is known: see `check`.

  python3 tools/calibration/va_rolls.py check      party method against known members, and the 2024 Open States file against Virginia's own
"""
from __future__ import annotations

import collections
import contextlib
import csv
import io
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import committee_votes as CV  # noqa: E402
import corpus  # noqa: E402

ZIPS = os.path.join(HERE, "..", "historical_cache", "openstates_va", "VA_%s.zip")
OLD = ("2019", "2020", "2021", "2022")          # 2017 and 2018 have no names on committee votes; 2023 on comes from Virginia's own files
PARTIES = ("Democratic", "Republican")
FLOOR = 26                                       # ballots: committees have at most 22, a floor vote at least 30 (first_vote.md, venue fix)


def _key(name: str) -> tuple:
    """One spelling for a person the roster lacks: surname and first full given name."""
    t = corpus._tk(name)
    given = [x for x in t[:-1] if len(x) > 1]
    return (t[-1], given[0]) if t and given else (tuple(t) or (name,))


def openstates(years=OLD) -> dict:
    out = {"votes": [], "events": {}, "counters": collections.Counter()}
    for s in years:
        with zipfile.ZipFile(ZIPS % s) as z:
            def rd(suffix, z=z):
                return csv.DictReader(io.TextIOWrapper(z.open(next(n for n in z.namelist() if n.endswith(suffix))), "utf-8"))
            bills = {r["id"]: r["identifier"].replace(" ", "") for r in rd("_bills.csv")}
            cast = collections.defaultdict(list)
            for r in rd("_vote_people.csv"):
                if r["option"] in ("yes", "no"):
                    cast[r["vote_event_id"]].append((r["voter_name"], r["option"]))
            votes = list(rd("_votes.csv"))
        biggest = collections.defaultdict(int)
        for r in votes:
            if r["start_date"][:4] == s and r["motion_text"].startswith("VOTE:"):          # only the House floor writes "VOTE:"
                biggest[r["organization_id"]] += 1
        house = max(biggest, key=biggest.get) if biggest else None
        if house is None:                                                                   # 2019 has no such wording: the chamber whose votes pass 41
            house = next(r["organization_id"] for r in votes if 41 < len(cast[r["id"]]) <= 100)
        for i, r in enumerate(votes):
            c, day, bill = cast.get(r["id"], []), r["start_date"][:10], bills.get(r["bill_id"], "")
            if not c or bill[:2] not in ("HB", "SB"):
                out["counters"][f"{s} no names, or not a bill"] += 1
                continue
            n, yes, t = len(c), sum(o == "yes" for _, o in c), r["motion_text"].strip()
            venue = "floor" if n >= FLOOR else "subcommittee" if "subcommittee" in t.lower() else "committee"
            vid = f"{('subcommittee', 'committee', 'floor').index(venue)}{i:06d}"           # same-day order: smaller room first, then the file's own order
            out["events"][(s, vid)] = {"session": s, "bill": bill, "date": f"{int(day[5:7])}/{int(day[8:])}/{day[:4]}", "venue": venue, "yes": yes, "no": n - yes, "n": n,
                                       "chamber": "H" if r["organization_id"] == house else "S",
                                       "desc": f"{'H' if r['organization_id'] == house else 'S'} {t}"}
            out["votes"] += [{"session": s, "vote_id": vid, "name": who, "opt": o} for who, o in c]
    return out


def by_company(d: dict, party) -> tuple:
    """Party from whom a member votes with, on votes where the two parties' majorities differ. Returns it for everyone, so it can be checked."""
    ev = collections.defaultdict(list)
    for v in d["votes"]:
        if v["opt"] in ("yes", "no"):
            ev[(v["session"], v["vote_id"])].append((v["name"], v["opt"] == "yes"))
    known, seen = {}, collections.defaultdict(lambda: [0, 0])
    for votes in ev.values():
        side = {p: [y for n, y in votes if known.setdefault(n, party(n)) == p] for p in PARTIES}
        if min(map(len, side.values())) < 2:
            continue
        m = {p: sum(v) / len(v) > .5 for p, v in side.items()}
        if m[PARTIES[0]] != m[PARTIES[1]]:
            for n, y in votes:
                seen[n][0] += y == m[PARTIES[0]]
                seen[n][1] += 1
    return {n: (PARTIES[0] if a / b > .5 else PARTIES[1], a / b, b) for n, (a, b) in seen.items() if b >= 20}, known


def lookup(d: dict) -> tuple:
    """(party, person) like corpus._party_lookup, plus the members it cannot place."""
    party, person = corpus._party_lookup()
    guess, known = by_company(d, party)
    extra = collections.defaultdict(collections.Counter)
    for n, (p, share, votes) in guess.items():
        if known.get(n) not in PARTIES and abs(share - .5) > .2:
            extra[_key(n)][p] += votes
    extra = {k: v.most_common(1)[0][0] for k, v in extra.items()}
    # an extra key only ever answers when the roster has no answer
    return (lambda n: party(n) if party(n) in PARTIES else extra.get(_key(n)) if n else None), (lambda n: person(n) or (" ".join(_key(n)) if n and _key(n) in extra else None)), extra


def everything(old=OLD) -> dict:
    new, was = CV.load(), openstates(old)
    return {"votes": was["votes"] + new["votes"], "events": {**was["events"], **new["events"]}, "counters": was["counters"] + new["counters"], "members": new["members"]}


@contextlib.contextmanager
def in_place(old=OLD, names=True):
    """Run the unchanged forecast code on this data: only its two loaders and the name lookup are swapped, and put back after."""
    d = everything(old)
    keep = CV.load, corpus._party_lookup, corpus.load
    if names:
        party, person, _ = lookup(d)
        base = corpus.load()
        bills = []
        for b in base["bills"]:
            if b["chief_party"] not in PARTIES and party(b["chief"]) in PARTIES and b["session"][:4].isdigit():
                p = party(b["chief"])
                ctl = corpus.CONTROL[int(b["session"][:4])]["HS".index(b["chamber"])]
                b = {**b, "chief_party": p, "chief_key": person(b["chief"]) or b["chief"], "standing": "majority" if ctl == p else "minority"}
            b = {**b, "cop_parties": [q if q in PARTIES else party(c) for c, q in zip(b["cops"], b["cop_parties"])]}
            bills.append(b)
        corpus._party_lookup = lambda: (party, person)
        corpus.load = lambda *a, **k: {**base, "bills": bills}
    CV.load = lambda: d
    try:
        yield d
    finally:
        CV.load, corpus._party_lookup, corpus.load = keep


def check() -> None:
    d = everything()
    party, _ = corpus._party_lookup()
    guess, known = by_company(d, party)
    both = [n for n in guess if known.get(n) in PARTIES]
    wrong = [n for n in both if guess[n][0] != known[n]]
    print(f"party from company: right on {len(both) - len(wrong)} of {len(both)} spellings whose party is known; wrong: {[(n, known[n], guess[n]) for n in wrong]}")
    lost = collections.Counter(v["session"] for v in d["votes"] if known.get(v["name"]) not in PARTIES)
    print("member votes the roster could not place, by year:", dict(lost), "of", len(d["votes"]))
    party2, _, extra = lookup(d)
    print("added:", {" ".join(k): v for k, v in extra.items()})
    print("still unplaced:", collections.Counter(v["name"] for v in d["votes"] if party2(v["name"]) not in PARTIES).most_common(8))
    ours, theirs = CV.load(), openstates(("2024",))
    bag = lambda e: collections.Counter((x["bill"], x["date"], x["yes"], x["no"], x["chamber"]) for x in e if x["bill"][:2] in ("HB", "SB"))  # noqa: E731
    a = bag({**e, "date": "/".join(str(int(q)) if len(q) < 3 else q for q in e["date"].split("/"))} for k, e in ours["events"].items() if k[0] == "2024")
    b = bag({**e, "date": e["date"].replace("/2024", "/24") if len(next(iter(a))[1].split("/")[-1]) == 2 else e["date"]} for e in theirs["events"].values())
    print(f"2024, same bill, day, chamber and count: {sum((a & b).values())}; Virginia's files {sum(a.values())}, Open States {sum(b.values())}")


if __name__ == "__main__":
    check()
