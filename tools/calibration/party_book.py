#!/usr/bin/env python3
"""Run the unchanged forecast code with every member's party, taken from the live directory (states/member_party.py).

The locked code reads a member's party from `openstates_va_people.json`, saved once and matched by name. It cannot learn a
member who joined or came back later, and it drops what it cannot place. That code and file are pinned by the 2027 tests
and stay as they are; this swaps only the answers it could not give, in memory, for whoever calls `install()`.

  import venue_fix, first_vote, content_votes, party_book      # whatever the job uses, then:
  book = party_book.install()          # people from $VA_PEOPLE_DIR (the checkout the daily jobs already make)
  ...build rows, predict...
  party_book.check(book, data)         # prints the counts; raises when someone serving now has no party

  * An answer the saved file already gives is never changed (0 disagreements on 2,375,084 votes, 2026-12-28), and a person
    it knows keeps the name it uses, so nobody's record splits in two.
  * Bills by a member it could not place had no sponsor party and got no forecast at all: they are filled in too.
  * Caches go to files of their own (`_party`), so a pinned cache is never read or written with these answers.

Scores with and without: docs/testing/first_vote.md. Keep the locked answer where there is one; use this for the members and bills it cannot call.

  python3 tools/calibration/party_book.py       # who the saved file misses, by session, and what is still missing
"""
from __future__ import annotations

import collections
import datetime
import os
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import corpus                                       # noqa: E402
from states import member_party, members            # noqa: E402

PARTIES = {"D": "Democratic", "R": "Republican"}
PEOPLE_DIR = os.environ.get("VA_PEOPLE_DIR", os.path.join(ROOT, ".openstates_people", "data", "va"))
FIRST_DAY = "2017-01-01"                            # the oldest session in the training data
_lookup, _load = corpus._party_lookup, corpus.load   # the pinned originals


class _Lookup:
    """(party, person) with the same two questions as corpus._party_lookup, plus the members it cannot place."""

    def __init__(self, book):
        self.book = book
        self.old_party, self.old_person = _lookup()
        self.seen: dict = {}

    def _new(self, name):
        if name not in self.seen:
            letter, who, _why = self.book.find(name=name, start=FIRST_DAY, end="9999")
            known = who and next((n for n in map(self.old_person, (who.name, *who.aliases)) if n), None)
            self.seen[name] = (PARTIES.get(letter), (known or who.name) if who else None)
        return self.seen[name]

    def party(self, name):
        p = self.old_party(name)
        return p if p in PARTIES.values() or not name else self._new(name)[0]

    def person(self, name):
        return self.old_person(name) or (self._new(name)[1] if name else None)


def _fill(data, look):
    """corpus bills with the sponsor parties the saved file could not give."""
    out = []
    for b in data["bills"]:
        if b["chief_party"] not in PARTIES.values() and look.party(b["chief"]):
            p = look.party(b["chief"])
            b = {**b, "chief_party": p, "chief_key": look.person(b["chief"]) or b["chief"],
                 "standing": "majority" if b["majority"] == p else "minority"}
        out.append({**b, "cop_parties": [q or look.party(c) for c, q in zip(b["cops"], b["cop_parties"])]})
    return {**data, "bills": out}


def install(people_dir: str = ""):
    people, unreadable = members.load_people(people_dir or PEOPLE_DIR, members.va_keys)
    book = member_party.PartyBook(people)
    look = _Lookup(book)
    book.unreadable, book.look = unreadable, look

    def lookup():
        return look.party, look.person

    def load(*a, **k):
        # corpus writes its own shared cache, which the locked models read too: any rebuild must use its own lookup
        corpus._party_lookup = _lookup
        try:
            return _fill(_load(*a, **k), look)
        finally:
            corpus._party_lookup = lookup
    for m in list(sys.modules.values()):            # modules that did `from corpus import ...` hold their own name for it
        for attr, was, now in (("_party_lookup", _lookup, lookup), ("load", _load, load)):
            if getattr(m, "__dict__", {}).get(attr) is was and m is not sys.modules[__name__]:
                setattr(m, attr, now)
    for name in ("content_votes", "first_vote"):
        m = sys.modules.get(name)
        for attr in ("CACHE", "ROWS"):
            path = getattr(m, attr, None)
            if path and not path.endswith("_party.pkl"):
                setattr(m, attr, path.replace(".pkl", "_party.pkl"))
    return book


def check(book, data=None, today: str = "") -> dict:
    """The alarm. Every serving member must get a party under every spelling on record that is more than a surname, or
    the run stops. `data` = content_votes.build(): the old votes still without one are counted out of all votes. Those
    are 2017 to 2019 files that print a surname two members share, and no date reaches this lookup to choose by."""
    today = today or datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()      # Virginia's day
    lost = []
    for p in book.people:
        if any((s or "0000") <= today <= (e or "9999") for _c, _d, s, e in p.roles):
            names = [n for n in (p.name, *p.aliases) if len(member_party._tokens(n)) > 1 and len(n.split()[0].strip(".,")) > 1]
            bad = [n for n in names if book.look.party(n) not in PARTIES.values()]
            lost += [f"{p.name} ({bad[0]})"] if bad and p.party in PARTIES else [] if p.party else [p.name]
    r = {"serving_without_party": len(lost), "serving_without_party_sample": sorted(lost)[:10],
         "member_files_unreadable": len(book.unreadable)}
    if data is not None:
        dropped = sum(data["unresolved"].values())
        r.update(old_votes_without_party=dropped, votes_kept=sum(len(x[5]) for x in data["rolls"]),
                 old_votes_without_party_sample=data["unresolved"].most_common(6))
    print("parties:", r)
    if lost:
        raise RuntimeError(f"DATA_ANOMALY: no party for {len(lost)} serving member(s): {sorted(lost)[:10]}")
    return r


def main() -> int:
    """Every yes or no vote, asked the way the daily jobs should ask: by id when there is one, else by name and day."""
    import csv
    import glob
    import io
    import re
    import zipfile
    import content_votes as CV
    old = CV._party_resolver()
    people, unreadable = members.load_people(PEOPLE_DIR, members.va_keys)
    total = collections.Counter()
    for f in sorted(glob.glob(os.path.join(CV.ZIPS, "VA_*.zip"))):
        house = {"lower": "House", "upper": "Senate"}
        with zipfile.ZipFile(f) as z:
            def read(end, z=z):
                hit = [x for x in z.namelist() if x.endswith(end)]
                if not hit:              # 2017 to 2020 ship no chamber list, 2021's second special session no votes: said out loud
                    print(f"::warning::{os.path.basename(f)} has no file ending {end}")
                    return ()
                if len(hit) > 1:
                    raise RuntimeError(f"DATA_ANOMALY: {os.path.basename(f)} holds {len(hit)} files ending {end}")
                return csv.DictReader(io.TextIOWrapper(z.open(hit[0]), "utf-8"))
            org = {r["id"]: house.get(r["classification"], "") for r in read("_organizations.csv")}
            roll = {r["id"]: (r["start_date"][:10], org.get(r["organization_id"], "")) for r in read("_votes.csv")}
            asks = collections.Counter((r["voter_id"], r["voter_name"], *roll[r["vote_event_id"]])
                                       for r in read("_vote_people.csv") if r["option"] in ("yes", "no"))
        book, missed, differ = member_party.PartyBook(people), collections.Counter(), 0
        for (i, name, day, chamber), n in asks.items():
            letter, _who, _why = book.find(i, name, chamber, day, votes=n)
            was = old(name)[0]
            missed[name] += n * (was not in PARTIES.values())
            differ += n * (was in PARTIES.values() and bool(letter) and PARTIES.get(letter) != was)
        r = book.report()
        print(f"{re.search(r'VA_(.+).zip', f)[1]}: {r['votes_asked']:,} votes; the saved file missed {sum(missed.values()):,} "
              f"{dict((+missed).most_common(6))}; now missing {r['votes_without_party']:,} {r['members_without_party_sample']}; "
              f"changed {differ:,}")
        total.update(asked=r["votes_asked"], missed=sum(missed.values()), now=r["votes_without_party"], changed=differ)
    print("all:", dict(total), "| unreadable member files:", len(unreadable))
    return 0


if __name__ == "__main__":
    sys.exit(main())
