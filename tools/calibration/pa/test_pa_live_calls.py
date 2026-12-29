#!/usr/bin/env python3
"""Pennsylvania's Members lists: which bills get one, who is on it, what stays once the committee votes."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pa_live_calls as L                            # noqa: E402
import pa_member_model as MM                         # noqa: E402
import pa_vote_pack                                  # noqa: E402

n = 0


def ok(c, what):
    global n
    assert c, what
    n += 1


ref = lambda d, ch, com: (d, ch, "Referred to", "referral", com, None)   # noqa: E731
rep = lambda d, ch, com: (d, ch, "Reported as committed,", "reported", com, None)   # noqa: E731
P = L.place_of
ok(P([ref(1, "H", "Aging & Older Adult Services")])["room"] == ("H", "AGING AND OLDER ADULT SERVICES"), "referred: it is in that room")
ok(P([ref(1, "H", "HEALTH"), ref(2, "H", "FINANCE")])["room"] == ("H", "FINANCE"), "sent on to another room without a vote")
p = P([ref(1, "H", "HEALTH"), rep(2, "H", "HEALTH"), ref(3, "H", "APPROPRIATIONS")])
ok(p == {"room": ("H", "APPROPRIATIONS"), "reported": {"H"}}, "a second committee, after the first has voted")
ok(P([ref(1, "H", "HEALTH"), rep(5, "H", "HEALTH")], until=4)["room"] == ("H", "HEALTH"), "a day in the past knows nothing later")
ok(P([(1, "H", "Final passage,", "passed", "", None)])["room"] is None, "on the floor is not in a room")

people = {"1": ("H|A", "D"), "2": ("H|B", "R")}
roster = {("H", "HEALTH"): ["1", "2"], ("H", "FINANCE"): ["1", "9"]}
at = lambda ch, room, done=(): {"room": room and (ch, room), "reported": set(done)}   # noqa: E731
chosen, why, lost = L.plan({"HB1": at("H", "HEALTH"), "HB2": at("H", "FINANCE"), "HB3": at("S", "HEALTH"), "HB4": at("H", "RULES"), "HB5": at("H", "HEALTH", "H"),
                            "HB6": at("H", "HEALTH"), "HB7": at("H", None)}, {("HB6", "H")}, roster, people)
ok(list(chosen) == ["HB1"] and chosen["HB1"]["members"] == [("1", "H|A", "D"), ("2", "H|B", "R")], "one list, with the room's own members")
ok(why == {"HB2": "member_not_in_directory", "HB3": "committees_not_named_yet", "HB4": "committee_not_in_feed", "HB5": "already_voted_in_this_chamber",
           "HB6": "already_voted_in_this_chamber", "HB7": "not_in_a_committee"} and lost == ["9"], f"every other bill is named under its own reason: {why}")
ok(L.plan({"HB2": at("H", "FINANCE")}, set(), roster, people, {"9"})[1] == {"HB2": "member_without_a_party"}, "in our directory but of neither party is its own reason")


def bill(surname, district, cos=(), body="H"):
    s = [{"surname": x, "party": "D", "district": d, "body": body} for x, d in ((surname, district),) + tuple(cos)]
    return {"prime": s[0], "cosponsors": s[1:], "body": body, "number": 1, "title": "An Act amending the act known as The Example Code, in x"}


D = {"2025_0": {"bills": [bill("T. JONES", "98"), bill("M. JONES", "93")], "majority": {"H": "D", "S": "R"}},
     "2027_0": {"bills": [bill("YOUNG", "7")], "majority": {"H": "D"}}}
who, st = L.who_keys([("1", "Tom Jones", "H", "98", "R"), ("2", "Mike Jones", "H", "093", "R"), ("3", "Al Young", "H", "7", "D"), ("4", "New Person", "H", "5", "D"),
                      ("5", "Ind Pendent", "H", "6", "I"), ("6", "Other Young", "H", "98", "D")], D, "2027_0")
ok(who["1"] == ("H|TJONES", "R") and who["2"] == ("H|MJONES", "R"), "the seat ties two members of one surname to their own records")
ok(who["4"] == ("H|PERSON", "D") and who["6"] == ("H|OTHERYOUNG", "D"), "a new member has no record and never borrows one")
ok("5" not in who and st["members_no_party"] == 1, "no side for an independent: counted, and that room is refused")

V = L.V
row = ["2027_0", "C-H-9-5", "HB1", "2027-02-01", "H HEALTH", "m", 1, 1, json.dumps({"1": "Y", "2": "N", "3": "O", "77": "Y"}), json.dumps([["X", "Y", "two_people"]]), "same_day"]
rolls, c = L.stored_rolls([row, ["2027_0", "C-H-9-6", "HR1"] + row[3:]], {"2027_0": people})
ok(len(rolls) == 1 and rolls[0]["yes"] == [("H|A", "D")] and rolls[0]["no"] == [("H|B", "R")] and rolls[0]["room"] == "HEALTH", "a stored vote in the model's shape")
ok(c["ballots_not_used"] == 2, "votes by people we can't place are counted, not used")

mem = [{"id": "1", "who": "Ann A", "party": "D", "p": .97, "call": "yes", "ev": {}}, {"id": "2", "who": "Bob B", "party": "R", "p": .4, "call": "cant_call", "ev": {}}]
listed = L.row_of("HB1", "2027", "House HEALTH", "", mem)
ok(listed[4:10] == [2, 2, 1, 0, 1, 0], "the counts the page checks")
names = {"1": "Ann A", "2": "Bob B", "3": "Cy C"}
votes = {("HB1", "H"): ("2027-02-01", {"1": "no", "3": "yes"})}
out, past, m = L.merge({"HB1": listed}, {}, {}, votes, names, {**people, "3": ("H|C", "D")})
got = json.loads(out["HB1"][10])
ok(out["HB1"][3] == "2027-02-01" and [x.get("actual") for x in got] == ["no", "", "yes"] and got[0]["p"] == .97, "the list from before the vote stays, with the votes beside it")
r = L.record(out.values())
ok(r == {"votes_scored": 1, "voters": 2, "voters_not_listed": 1, "calls_scored": 1, "calls_right": 0}, "a wrong call counts as wrong, a stand-in is not a call")
ok(L.merge(out, {}, {}, votes, names, people)[0] == out, "a finished list never changes")
senate = L.row_of("HB1", "2027", "Senate HEALTH", "", mem)
o2, past, _m = L.merge(out, {"HB1": senate}, {}, votes, names, people)
ok(o2["HB1"] == senate and past == [out["HB1"]], "the other chamber's list takes its place, the finished one is kept")
o3, _p, m = L.merge({"HB1": listed}, {}, {"HB1": at("H", None, "H")}, {}, names, people)
ok(o3["HB1"] == listed and m["waiting_for_votes"] == 1, "reported but no votes yet: the list waits")
o4, _p, m = L.merge({"HB1": listed}, {}, {"HB1": at("H", None)}, {}, names, people)
ok(not o4 and m["dropped_no_longer_in_committee"] == 1, "left the room without a vote: no list, counted")

chairs = [{"chamber": "House", "role": "Chair", "party": "D"}] * 9 + [{"chamber": "House", "role": "", "party": "R"}] * 30
ok(L.in_charge(chairs, D, "2027_0")[("2027_0", "H")] == "D", "who runs a chamber is read from its chairs")
try:
    L.in_charge(chairs + [{"chamber": "House", "role": "Chair", "party": "R"}] * 9, D, "2027_0")
    ok(False, "chairs of two parties must stop the run")
except RuntimeError:
    ok(True, "chairs of two parties stop the run")
maj = {("2025_0", "H"): "D", ("2025_0", "S"): "R", ("2027_0", "H"): "D", ("2027_0", "S"): "D"}
vote = lambda k: [{"session": "2027_0", "chamber": "S", "room": "HEALTH"}] * k   # noqa: E731
ok(L.held(maj, vote(24), D, "2027_0") == {"S"} and L.held(maj, vote(25), D, "2027_0") == set(), "a chamber that changed hands waits for its first votes")
import types  # noqa: E402
te = types.SimpleNamespace(bill=["SB 1", "SB 1"], who=["S|A", "S|B"], p=[.99, .99], chamber=["S", "S"], same_party=[1, 0])
ch = {"SB1": {"chamber": "S", "room": "HEALTH", "members": [("1", "S|A", "D"), ("2", "S|B", "R")]}}
calls = lambda w: [m["call"] for m in json.loads(L.list_rows(te, {}, ch, names, {("S", "HEALTH"): "Senate HEALTH"}, "2027", w)["SB1"][10])]   # noqa: E731
ok([m["call"] for m in json.loads(L.list_rows(te, {}, ch, names, {("S", "HEALTH"): "Senate HEALTH"}, "2027", (), {"SB 1"})["SB1"][10])] == ["yes", "cant_call"],
   "the other party is never called on a spending bill")
ok(MM.spending_bills({"2027_0": {"bills": [{"body": "H", "number": 614, "subtype": "A"}, {"body": "H", "number": 1, "subtype": "B"}]}}) == {("2027_0", "HB 614")},
   "spending bills by the state's own code")
ok(calls({"S"}) == ["yes", "cant_call"] and calls(()) == ["yes", "yes"], "only calls across the aisle wait")
base = {"voters": 0, "voters_not_listed": 0, "calls_scored": 0, "calls_right": 0, "reasons": {}}
ok(L.alarms(base) == [] and len(L.alarms({"voters": 300, "voters_not_listed": 40, "calls_scored": 1000, "calls_right": 890, "reasons": {}})) == 2,
   "wrong rooms and wrong calls each stop the run")
ok(L.list_rows(types.SimpleNamespace(bill=["SB 1"], who=["S|A"], p=[.99], chamber=["S"], same_party=[1]), {}, ch, names, {("S", "HEALTH"): "Senate HEALTH"}, "2027") == {},
   "a member the model left out: no list, never a short one")
ok(L.reported_on([ref(1, "H", "HEALTH"), rep(5, "H", "HEALTH"), rep(9, "H", "RULES")], "H") == 5, "the wait for votes counts from the first committee's report")
ok(MM.call_of(.81) == "yes" and MM.call_of(.80) == "cant_call" and MM.call_of(.01) == "cant_call", "nothing is ever called no")
pack = pa_vote_pack.load()
ok(len(pack) == 19360 and sum(len(r["yes"]) + len(r["no"]) for r in pack) == 1566076, "the committed votes are whole")
t = L.tested()
ok(t["called"] > t["called_right"] > .9 * t["called"] and t["test_label"].startswith("20"), "the page quotes the last whole session's test")
print(f"pa_live_calls: {n} checks passed")
