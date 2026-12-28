#!/usr/bin/env python3
"""Pennsylvania's Member_Votes tab: who a voter is, whether a committee vote has an official trace, what a run writes."""
import collections
import datetime
import json

import pa_member_votes as JOB
from legislators import pa_member_votes as V
from legislators import pa_votes_feed as F
from states import members as M
from states import pa_adapter as A

n = 0


def ok(c, what):
    global n
    assert c, what
    n += 1


def person(i, name, mid, chamber="lower", start="2023-01-03", end="", pages=None):
    return M.person({"id": f"ocd-person/{i}", "name": name, "family_name": name.split()[-1], "party": [{"name": "Republican"}],
                     "links": [{"url": f"https://www.palegis.us/{c}/members/bio/{mid}/x"} for c in pages or [{"lower": "house", "upper": "senate"}[chamber]]] if mid else [],
                     "roles": [{"type": chamber, "district": str(mid or 1), "start_date": start, "end_date": end}]}, M.pa_keys)


PEOPLE = [person("a", "Ann Example", "1"), person("b", "Bob Sample", "2"), person("c", "Cy Same", "3"), person("d", "Cy Same", "4"),
          person("e", "Dee Gone", "5", end="2025-06-01"), person("f", "Eve New", "6"), person("g", "Flo Senator", "7", "upper")]
FEED = {"1": ("H", "ANN EXAMPLE"), "2": ("H", "ROBERT SAMPLE"), "5": ("H", "DEE GONE"), "6": ("H", "SOMEBODY ELSE"), "7": ("S", "FLO SENATOR")}
who = V.Voters(PEOPLE, FEED)
DAY = "2027-02-01"
ok(who.find("ocd-person/a", "anything", "H", DAY) == ("1", "id"), "the id decides, whatever name is printed")
ok(who.find("", "Bob Sample", "H", DAY) == ("2", "name"), "no id: the directory's name, confirmed by PA's feed")
ok(who.find("", "Cy Same", "H", DAY) == ("", "two_people"), "two people of one name are never guessed between")
ok(who.find("", "Dee Gone", "H", DAY) == ("", "not_in_directory"), "nobody is matched to a seat they had left")
ok(who.find("", "Eve New", "H", DAY) == ("", "not_confirmed_by_pa"), "PA's feed names somebody else for that id")
ok(V.Voters(PEOPLE, {**FEED, "2": ("S", "BOB SAMPLE")}).find("", "Bob Sample", "H", DAY) == ("2", "name"), "a member who has since moved to the Senate keeps their House votes")
ok(V.Voters(PEOPLE, {}).find("", "Bob Sample", "H", DAY) == ("2", "name"), "so does one who has left")
ok(who.find("", "Flo Senator", "H", DAY) == ("", "not_in_directory"), "a senator does not vote in the House")
# A representative sworn in as a senator: Open States dropped the old seat and kept the old page (Dec 2026).
moved = person("h", "Gus Moved", "8", "upper", "2026-12-01", pages=["house", "senate"])
ok(V.Voters([moved], {"8": ("S", "MOVED")}).find("", "Gus Moved", "H", "2026-05-01") == ("8", "former_page"), "a lost seat is read from PA's own page for that chamber")
ok(V.Voters([moved, person("i", "Gus Moved", "9", "upper")], {}).find("", "Gus Moved", "H", "2026-05-01")[0] == "", "never when two people have the name")
left = person("j", "Hal Left", "10", end="2025-06-01", pages=["house"])
ok(V.Voters([left], {}).find("", "Hal Left", "H", DAY) == ("", "not_in_directory"), "never past the end of a seat on record")
ok(who.find("ocd-person/zzz", "Nobody", "H", DAY)[0] == "", "an id we don't know is not a match")

off = V.official_moves(
    {"HB1": [{"where": "H", "verb": "Referred to", "committee": "Health"}, {"where": "H", "verb": "Reported as committed,", "committee": "HEALTH"}],
     "HB2": [{"where": "H", "verb": "Referred to", "committee": "Aging & Older Adult Services"}]},
    {"HB1": [{"date": "2027-01-20"}, {"date": DAY}], "HB2": [{"date": "2027-01-20"}]}, A.VERB_CLASS)
ok(off["HB1"][1][2] == "reported", "the export's own verb says the bill was reported")
MOT = "Committee vote (Health): Report Bill As Committed"
ok(V.committee_check("HB1", DAY, "H", MOT, off) == "same_day", "PA moved the bill the same day")
ok(V.committee_check("HB1", "2027-01-28", "H", MOT, off) == "other_day", "the committee moved it, another day")
ok(V.committee_check("HB2", DAY, "H", "Committee vote (Aging And Older Adult Services): x", off) == "had_bill", "it has the bill, no move yet")
ok(V.committee_check("HB2", DAY, "H", MOT, off) == "no_trace" and V.committee_check("HB1", DAY, "S", MOT, off) == "no_trace", "not that room, not that chamber")

URL = "https://www.palegis.us/house/{}"
CO = URL.format("committees/roll-call-votes/vote-list/vote-summary?committeecode=9&rollcallid=5&sessYr=2027&sessInd=0")
FLOOR = URL.format("roll-calls/summary?sessYr=2027&sessInd=0&rcNum=8")


def vote(url, motion, ballots, day=DAY):
    side = collections.Counter(o for _i, _n, o in ballots)
    return {"sources": [{"url": url}], "counts": [{"option": o, "value": side[o]} for o in ("yes", "no")], "start_date": day,
            "motion_text": motion, "votes": [{"voter": {"id": f"ocd-person/{i}"} if i else None, "voter_name": nm, "option": o} for i, nm, o in ballots]}


BALLOTS = [("a", "Ann Example", "yes"), ("", "Bob Sample", "no"), ("", "Cy Same", "yes"), ("", "Ann Example", "excused")]
rolls, _c = F.roll_calls([{"identifier": "HB 1", "votes": [vote(CO, MOT, BALLOTS)]}])
c = collections.Counter()
row = V.row_of("2027_0", *next(iter(rolls)), next(iter(rolls.values())), who, off, c)
ok(json.loads(row[8]) == {"1": "Y", "2": "N"} and [x[2] for x in json.loads(row[9])] == ["two_people", "voted_twice"], "every vote is kept, matched or not")
ok(row[1:5] == ["C-H-9-5", "HB1", DAY, "H HEALTH"] and row[10] == "same_day" and len(row) == len(V.HEADER), "the row says what it was")

old = [["2025_0", "C-H-9-5", "HB1"] + [""] * 8, row]
new = [row[:6] + [3, 0] + row[8:], ["2027_0", "F-H-8", "HB1", DAY] + [""] * 7]
after = V.merge(old, new)
ok(after[0] == old[0] and after[1][6] == 3 and len(after) == 3, "last session's roll call of the same number is another row")
w = V.changes(old, after)
ok([x["range"] for x in w] == ["A3:K3", "A4:K4"] and V.changes(old, [list(r) for r in old]) == [], "only what changed is written")

total, miss = V.reports_without_vote([row], off, "2027-02-10")
ok((total, miss) == (1, []) and V.reports_without_vote([], off, "2027-02-10")[1] == [("HB1", DAY)], "a report with no vote is named")
ok(JOB.bill_of("Tuesday, February 2, 2027  - HB 12 PN 40, FP") == "HB12" and JOB.bill_of("MASTER ROLL CALL") is None, "attendance is not a bill")
ok(JOB.os_session("2027_0") == "2027-2028", "the session's name comes from PA's own code")


# ── a whole run, with every outside source faked ─────────────────────────────────────────────────────────────────
class Client:
    def __init__(self, bills):
        self.bills, self.since, self.single = bills, [], []

    def get(self, _p, **p):
        self.since.append(p["updated_since"])
        return {"results": self.bills, "pagination": {"max_page": 1}}

    def bill(self, _state, _session, number, include=()):
        self.single.append(number)
        return {"identifier": number, "updated_at": "z", "votes": [vote(FLOOR, "FP", BALLOTS[:1] + [("b", "Bob Sample", "no")])]}

    def budget_snapshot(self):
        return {"used": 1}


class Pa:
    requests_made = 0

    def get(self, url, **_k):
        rss = url.endswith("/rss/session/votes") and "/house/" in url
        item = f"<item><title>d - HB 1 PN 3, FP</title><link>{FLOOR.replace('&', '&amp;')}</link><description>1 YEAS *** 1 NAYS *** 0</description><pubDate>Mon, 01 Feb 2027 17:00:00 GMT</pubDate></item>"
        stale = item.replace("sessYr=2027", "sessYr=2025").replace("rcNum=8", "rcNum=99")
        return f"<rss><channel>{item + stale if rss else ''}</channel></rss>".encode()


def intake(_f, _s, _t, _n, extras):
    extras["action_parts"] = {"HB1": [{"where": "H", "verb": "Reported as committed,", "committee": "HEALTH"}]}
    return [{"bill": "HB1", "history": [{"date": DAY}]}], {"session_code": "2027_0"}, None, []


saved = A.run_intake_full, JOB.pa_roster.member_seats
A.run_intake_full, JOB.pa_roster.member_seats = intake, lambda _x, name: {(name, i): (i, nm) for i, (ch, nm) in FEED.items() if ch == name[0]}
try:
    now = datetime.datetime(2027, 2, 10, 12, tzinfo=datetime.timezone.utc)
    api = Client([{"id": "x", "identifier": "HB 1", "updated_at": "2027-02-02T00:00:00+00:00", "votes": [vote(CO, MOT, BALLOTS[:2])]}])
    code, rows, s = JOB.collect(api, Pa(), PEOPLE, [], {}, now)
    ok(api.since == ["2027-01-01T00:00:00+00:00"] and api.single == ["HB 1"], "the first run starts with the session, and asks again for the vote PA lists and we lack")
    ok(len(rows) == 2 and s["floor_matched"] == 1 and s["floor_official"] == 1 and s["floor_different"] == 0, "it is found and agrees; last session's feed items don't count")
    ok(V.alarms(s) == [], "nothing to report")
    api2 = Client([])
    _c, rows2, s2 = JOB.collect(api2, Pa(), PEOPLE, rows, s, now)
    ok(rows2 == rows and api2.since == ["2027-01-31T00:00:00+00:00"] and api2.single == [], "the next run looks back two days and changes nothing")
finally:
    A.run_intake_full, JOB.pa_roster.member_seats = saved

bad = {**s, "ballots_unmatched": 3, "unmatched_names": {"X": 3}, "floor_different": 1, "floor_missing_late": 1, "names_do_not_add_up": 1, "no_pa_link": 1,
       "committee_votes": 200, "committee_no_trace": 9, "reports": 200, "reports_without_vote": 50}
ok(len(V.alarms(bad)) == 7, "each thing that can go wrong has its own alarm")
print(f"pa_member_votes: {n} checks passed")
