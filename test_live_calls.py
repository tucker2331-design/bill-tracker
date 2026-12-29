"""Goldens for tools/calibration/live_calls.py: which 2027 bills get a member list, and what stays put after a vote.

Run: python3 test_live_calls.py   (no network, no zips, no credentials)
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "calibration"))
import live_calls as L  # noqa: E402

_n = 0


def ok(cond, msg):
    global _n
    _n += 1
    if not cond:
        raise AssertionError(msg)


def h(action, date, refid=""):
    return {"action": action, "date": date, "refid": refid}


ok(L.iso("1/5/2027") == "2027-01-05" and L.iso("") == "" and L.iso("soon") == "", "dates: LIS's form, or nothing")
ok(L.corpus_bill("HB12") == "HB 12" and L.corpus_bill("HJ12") is None, "bills only, never resolutions")

# where a bill is, from LIS's codes
ref = h("Referred to Committee on Labor and Commerce", "2027-01-10", "H14")
asg = h("Assigned HCL sub: Subcommittee #3", "2027-01-15", "003")
ok(L.place_of([ref], 2027) == {"committee": "H14", "sub": None, "voted": False}, "referred, not assigned")
ok(L.place_of([ref, asg], 2027)["sub"] == "H14003", "committee code + assignment code = LIS's subcommittee number")
ok(L.place_of([ref, asg, h("Referred to Committee on Rules", "2027-01-16", "H20")], 2027) ==
   {"committee": "H20", "sub": None, "voted": False}, "a new referral clears the old assignment")
ok(L.place_of([h("Referred", "2027-01-10", "S2")], 2027)["committee"] == "S02", "LIS writes some Senate codes without the zero")
ok(L.place_of([asg], 2027)["sub"] is None, "an assignment with no committee is not a room")
voted = h("Subcommittee recommends reporting (5-Y 2-N)", "2027-01-20", "H14003V2710001")
ok(L.place_of([ref, asg, voted], 2027)["voted"], "a vote id is a vote")
ok(L.place_of([ref, asg, h("Subcommittee recommends reporting (5-Y 2-N)", "2027-01-20")], 2027)["voted"],
   "a printed count is a vote even when LIS sent no vote id (the event list never does)")
ok(not L.place_of([ref, h("Continued to 2027 (15-Y 0-N)", "2026-02-10", "H14V2610001")], 2027)["voted"],
   "last year's vote on a carried-over bill is not this session's first vote")

# LIS's per-bill list also carries an action code and LIS's number for the committee: they settle a blank or wrong field
codes = {"5": "S02", "26": "S05", "22": "S01", "7": "H07", "1": "H01"}
ev = lambda action, date, refid, code, to: {**h(action, date, refid), "event_code": code, "to": to, "code": code[0]}   # noqa: E731
first = ev("Referred to Committee on Commerce", "2027-01-10", "S02", "S0201", "Committee:5")
blank = ev("Rereferred to Finance and Appropriations", "2027-01-20", "", "S0502", "Committee:26")
ok(L.place_of([first, blank], 2027, codes)["committee"] == "S05", "a referral with a blank field: LIS's committee number says where (SB642)")
ok(L.place_of([first, blank], 2027)["committee"] == "S02", "without LIS's committee list it stays where it was")
ok(L.place_of([ev("Left in Finance", "2027-01-20", "S01", "S0594", "Vote:22")], 2027, codes)["committee"] == "S05",
   "a wrong field: LIS's action code wins (HB49)")
ok(L.place_of([ev("Referred from Agriculture and referred to Counties (Voice Vote)", "2027-01-20", "", "H0114", "Vote:7")], 2027, codes)["committee"]
   == "H07", "sent on by voice vote: the number says where (HB1238)")
ok(L.place_of([first, ev("Offered", "2027-01-20", "", "S0508", "Vote:26")], 2027, codes)["committee"] == "S02", "any other action with a blank field moves nothing")
ok(L.place_of([h("Referred", "2027-01-10", "H01"), ev("Assigned HCCT sub: #1", "2027-01-21", "001", "H0712", "Subcommittee:40")], 2027, codes)["sub"]
   == "H07001", "a subcommittee assignment names its own committee")
ok(L.place_of([ev("Left in", "2027-01-20", "S01", "S9994", "Vote:22")], 2027, codes)["committee"] == "S01", "a code LIS does not list changes nothing")
ok(L.place_of([{**ev("Left in", "2027-01-20", "S01", "H0794", "Vote:22"), "code": "S"}], 2027, codes)["committee"] == "S01", "nor one of the other chamber")

# which chambers hear bills in subcommittee first is measured, on the latest full year
two = [(who, "Democratic", True) for who in "abcde"]
rolls = [("2026", f"HB {i}", f"v{i}", "2026-01-20", "sub", two) for i in range(9)] + \
        [("2026", "HB 90", "v90", "2026-01-20", "com", two)] + \
        [("2026", "HB 1", "later", "2026-02-20", "floor", two)] + \
        [("2026", f"SB {i}", f"s{i}", "2026-01-20", "com", two) for i in range(9)] + \
        [("2025", f"SB {i}", f"o{i}", "2025-01-20", "sub", two) for i in range(50)] + \
        [("2027", f"SB {i}", f"n{i}", "2027-01-20", "sub", two) for i in range(50)]
ok(L.sub_first_chambers(rolls, 2027) == {"H"}, "House in subcommittee, Senate not; only 2026 decides")

ok(L.seats([("H1", "Chair"), ("H2", ""), ("H3", "Ex-Officio")]) == ["H1", "H2"], "ex officio seats do not vote there")
ok(L.seats([("H1", "Chair"), ("H2", "Emeritus")]) is None, "a role LIS has not used before refuses the room")

rooms = {"H14": {"name": "Labor and Commerce", "subs": True}, "H20": {"name": "Rules", "subs": False},
         "S02": {"name": "Commerce and Labor", "subs": True}}
rosters = {"H14003": [("H1", "Chair"), ("H2", "Member")], "H20": [("H1", "")], "S02": [("S1", "Chair"), ("S9", "")],
           "H14": [("H1", ""), ("H2", ""), ("H3", "")]}
people = {"H1": ("Ann", "Democratic"), "H2": ("Bo", "Republican"), "S1": ("Cy", "Democratic"), "H3": ("Di", "Democratic")}


def p(com, sub=None, voted_=False):
    return {"committee": com, "sub": sub, "voted": voted_}


got, why, missing = L.plan({"HB1": p("H14", "H14003"), "HB2": p("H14"), "HB3": p("H20"), "HB4": p(None), "HB5": p("H14", "H14003", True),
                            "SB6": p("H14"), "HB7": p("H99"), "HB8": p("H14", "H14009"), "SB9": p("S02")},
                           {"H"}, rooms, lambda c: rosters.get(c, []), people)
ok(set(got) == {"HB1", "HB3"}, f"only bills whose room and members are known: {sorted(got)}")
ok(got["HB1"]["venue"] == "sub" and got["HB1"]["members"] == [people["H1"], people["H2"]] and got["HB1"]["room"] == "H:Labor and Commerce",
   "the subcommittee's own members, not the full committee's")
ok(got["HB3"]["venue"] == "com", "a committee with no subcommittees votes as a whole")
ok(why == collections.Counter(listed=2, no_subcommittee_yet=1, no_committee_yet=1, voted=1, in_the_other_chamber=1, committee_not_listed=1,
                              room_without_members=1, member_not_in_directory=1), f"every other bill is counted under its reason: {dict(why)}")
ok(missing == ["S9"], "a seat nobody can name is reported, and the short list is not shown")


# what was said before a vote stays as it was
def m(who, call, actual="", pr=.9):
    return {"who": who, "party": "Democratic", "p": pr, "call": call, "actual": actual, "ev": {}}


def row(bill, date, *ms):
    return L._row(bill, "2027", "H:Rules", date, list(ms))


before = row("HB1", "", m("Ann", "yes"), m("Bo", "no", pr=.1), m("Di", "cant_call", pr=.5))
replay = row("HB1", "2027-01-20", m("Ann", "no", "no", .1), m("Bo", "no", "no", .1), m("Eve", "yes", "yes"))
out, n = L.merge({"HB1": before}, {"HB1": replay, "HB2": row("HB2", "", m("Ann", "yes"))}, ["HB1"], "2027")
kept = {x["who"]: x for x in json.loads(out["HB1"][10])}
ok(kept["Ann"]["call"] == "yes" and kept["Ann"]["actual"] == "no", "a wrong call is kept and shown wrong, never redone after the vote")
ok(kept["Di"]["actual"] == "" and kept["Eve"]["actual"] == "yes", "absent stays blank; a stand-in is added")
ok(out["HB1"][3] == "2027-01-20" and out["HB1"][4] == 4 and out["HB1"][9] == 1, f"date and counts match the members: {out['HB1'][:10]}")
ok((n["voters"], n["voters_not_listed"], n["finished_now"]) == (3, 1, 1), f"the stand-in is counted: {dict(n)}")
ok(out["HB2"][3] == "", "an open bill keeps an open list")
again, n2 = L.merge(out, {"HB1": replay}, ["HB1"], "2027")
ok(again["HB1"] == out["HB1"] and n2["finished_now"] == 0, "a finished list never changes again")
ok((n2["voters"], n2["voters_not_listed"], n2["calls_scored"], n2["calls_right"]) == (3, 1, 2, 1) == tuple(n[k] for k in
   ("voters", "voters_not_listed", "calls_scored", "calls_right")), f"the running record is the same on every later day: {dict(n2)}")
out3, n3 = L.merge({"HB1": before}, {}, ["HB1", "HB7"], "2027")
ok(out3 == {"HB1": before} and n3["waiting_for_ballots"] == 1 and n3["voted_before_listed"] == 1,
   "voted but no ballots yet: the list stays; voted before any list: none is made up")
gone, n4 = L.merge({"HB1": before}, {}, [], "2027")
ok(not gone and n4["dropped_no_longer_open"] == 1, "a bill that died without a vote loses its list, counted")

live = {"voters": 1000, "voters_not_listed": 20, "calls_scored": 2000, "calls_right": 1900, "reasons": {}, "model_gave_no_row": []}
ok(L.alarms(live, 0) == [], "a normal day is quiet")
ok(L.alarms({**live, "voters_not_listed": 101}, 0) and L.alarms({**live, "calls_right": 1699}, 0), "wrong rooms or wrong calls fail the run")
ok(L.alarms({**live, "voters": 100, "voters_not_listed": 50}, 0) == [], "too few ballots to judge")
ok(L.alarms({**live, "reasons": {"committee_not_listed": 1}}, 0), "a committee LIS does not list is said out loud")

# the pinned file's year list is still the line this code extends
ok(L._ideal_points_through(2026) is L.FV.ideal_points and callable(L._ideal_points_through(2027)), "2027 joins the pinned code's years")

print(f"live_calls: {_n} checks passed")
