"""Goldens for states/member_party.py: every member gets a party, or a counted reason. Network-free; every case happened.

Run: python3 test_member_party.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from states import members as M  # noqa: E402
from states.member_party import PartyBook  # noqa: E402

_n = 0


def ok(cond, msg):
    global _n
    _n += 1
    if not cond:
        raise AssertionError(msg)


def who(pid, name, roles, party="Democratic", aliases=(), lis="", parties=None):
    return {"id": pid, "name": name, "family_name": name.split()[-1], "other_names": [{"name": a} for a in aliases],
            "party": parties if parties is not None else [{"name": party}] if party else [],
            "roles": [{"type": t, "district": "1", "start_date": s, "end_date": e} for t, s, e in roles],
            "links": [{"url": f"https://house.vga.virginia.gov/members/{lis}"}] if lis else []}


RECORDS = [
    who("p/guzman", "Liz Guzmán", [("lower", "2026-01-14", None), ("lower", "2018-01-10", "2024-01-08")],
        aliases=["Guzman, Elizabeth R."], lis="H0297"),
    who("p/ware-l", "Lee Ware", [("lower", None, None)], "Republican", ["R. Lee Ware"]),
    who("p/ware-o", "Onzlee Ware", [("lower", None, "2013-11-30")]),
    who("p/cole-m", "Mark Cole", [("lower", None, "2019-12-31")], "Republican"),
    who("p/cole-j", "Josh Cole", [("lower", None, "2021-12-31")]),
    who("p/camp", "Ellen Campbell", [("lower", "2023-01-11", "2024-01-08")], "Republican", ["Campbell, Ronnie R."]),
    who("p/switch", "Pat Switch", [("lower", "2012-01-01", None)],
        parties=[{"name": "Independent"}, {"name": "Democratic", "end_date": "2014-06-30"}]),
    who("p/blank", "New Member", [("lower", "2027-01-13", None)], party=""),
]
book = PartyBook([M.person(r, M.va_keys) for r in RECORDS])
f = book.find
ok(f("p/guzman", "x")[0] == "D" and f("H0297")[0] == "D", "by the vote file's person id, and by the state's own number")
for spelling in ("Elizabeth R. Guzman", "Guzman, Elizabeth R.", "Guzman"):
    ok(f(name=spelling, chamber="House", start="2026-02-01")[0] == "D", f"back in office after a gap: {spelling}")
ok(f(name="Ware, R. Lee", start="2010-01-01")[0] == "R", "R. Lee Ware is Lee, not Onzlee")
ok(f(name="Ware", start="2020-01-20")[0] == "R", "a surname alone, when one of the two had left")
ok(f(name="Campbell, Ronnie R.", start="2020-02-01")[0] == "R", "a listed spelling counts though the seat dates have a hole")
ok(f("p/switch", start="2013-01-01")[0] == "D" and f("p/switch", start="2020-01-01")[0] == "I", "the party held that day")
ok(not book.alarm and book.report()["votes_other_party"] == 1, "an independent is known: counted, no alarm")

ok(f(name="Cole", start="2019-02-01", votes=7)[::2] == ("", "two_people"), "two parties fit the name: no guess")
ok(f("H9999", "Nobody Here", votes=3)[::2] == ("", "no_such_id"), "an id the directory lacks")
ok(f("p/blank")[::2] == ("", "no_party_on_record"), "a member with no party on record")
r = book.report()
ok(book.alarm and r["members_without_party"] == 3 and r["votes_without_party"] == 11, f"all three counted: {r}")
ok(r["members_without_party_sample"][0] == "Cole: two_people (7)", "the biggest loss is named first")

# Open States moves a person to the folder of the office they hold today: Hashmi (executive), a delegate turned mayor.
with tempfile.TemporaryDirectory() as d:
    import yaml
    seat = [("upper", "2020-01-08", "2026-01-17")]
    for folder, rec in (("legislature", RECORDS[0]), ("executive", who("p/hashmi", "Ghazala Hashmi", seat)),
                        ("municipalities", who("p/mayor", "Former Delegate", seat)),
                        ("municipalities", who("p/never", "Only Mayor", []))):
        os.makedirs(os.path.join(d, folder), exist_ok=True)
        with open(os.path.join(d, folder, rec["id"][2:] + ".yml"), "w", encoding="utf-8") as fh:
            yaml.safe_dump(rec, fh)
    people, bad = M.load_people(d, M.va_keys)
ok(sorted(p.ocd_id for p in people) == ["p/guzman", "p/hashmi", "p/mayor"] and not bad,
   f"everyone who held a seat, whatever folder: {[p.ocd_id for p in people]}")

# California prints one co-author under a name its own author table spells another way: filled; an unknown one is counted
recs = [{"bill": "AB1", "copatrons": [{"name": "Ghazala Hashmi", "member_id": "", "party": ""},
                                      {"name": "Who Knows", "member_id": "", "party": ""}, {"name": "X", "party": "R"}]}]
st = M.fill_parties(recs, people, "2025-01-01", "2025-06-01")
ok([c["party"] for c in recs[0]["copatrons"]] == ["D", "", "R"], "the blank is filled, the unknown stays unknown")
ok(st["sponsor_party_filled"] == 1 and st["sponsor_party_unknown"] == 1, f"both counted: {st}")


# a source row with a blank id is nobody, never the first member whose own id is blank
odd = M.person({**who("p/odd", "Odd Keys", [("lower", "2020-01-01", None)])}, lambda _r: {"", " "})
ok("" not in PartyBook([odd]).by_id and PartyBook([odd]).find("  ", "")[2] == "no_name", "a blank id never matches")

# a rebuild of the vote corpus writes the cache the locked models share, so it must use their own lookup, not ours
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
import corpus  # noqa: E402
import party_book  # noqa: E402
own, used = corpus._party_lookup, []
corpus.build = lambda: used.append(corpus._party_lookup) or {"bills": []}
with tempfile.TemporaryDirectory() as d:
    corpus.CACHE = os.path.join(d, "corpus_cache.pkl")
    os.makedirs(os.path.join(d, "legislature"))
    with open(os.path.join(d, "legislature", "a.yml"), "w", encoding="utf-8") as fh:
        json.dump(RECORDS[0], fh)
    party_book.install(d)
    corpus.load(rebuild=True)
ok(used == [own] and corpus._party_lookup is not own, "the shared cache is built with the pinned lookup, then ours is back")

print(f"member party: {_n} checks passed")
