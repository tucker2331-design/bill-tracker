#!/usr/bin/env python3
"""Pennsylvania member votes from Open States, checked against PA's own feed (legislators/pa_votes_feed.py)."""
import re

from legislators import pa_votes_feed as F

n = 0


def ok(c, what):
    global n
    assert c, what
    n += 1


FL = "https://www.palegis.us/house/roll-calls/summary?sessYr=2025&sessInd=0&rcNum=1625"
CO = "https://www.palegis.us/senate/committees/roll-call-votes/vote-list/vote-summary?committeecode=19&rollcallid=616&sessYr=2025&sessInd=0"
ok(F.key_of([FL]) == ("floor", "H", "1625") and F.key_of(["x", CO]) == ("committee", "S", "19", "616"), "PA's link says what the vote was")
ok(F.key_of(["https://example.org/house/x", ""]) is None, "no link, no guess")


def vote(url, yes, no, ballots):
    return {"sources": [{"url": url}], "counts": [{"option": "yes", "value": yes}, {"option": "no", "value": no}], "start_date": "2026-11-10",
            "motion_text": "m", "votes": [{"voter": {"id": i} if i else None, "voter_name": "A", "option": o} for i, o in ballots]}


bills = [{"id": "1", "identifier": "HR 654", "updated_at": "2026-11-11", "votes": [
    vote(FL, 2, 1, [("p1", "yes"), ("p2", "yes"), ("", "no")]), vote(CO, 2, 0, [("p1", "yes")]), vote("", 1, 0, [("p1", "yes")])]}]
rolls, c = F.roll_calls(bills)
ok(c["roll_calls"] == 3 and c["no_pa_link"] == 1 and c["floor"] == 1 and c["committee"] == 1, "every vote is counted, one has no link")
ok(c["ballots_do_not_add_up"] == 1 and c["voters_without_id"] == 1, "names that don't add up, and a voter with no id")
ok(not rolls[("committee", "S", "19", "616"), "HR654"]["whole"], "the short vote is marked")

rss = f"""<rss><channel><item><title>t - HR 654 PN 1</title><link>{FL.replace('&', '&amp;')}</link>
<description>2 YEAS *** 1 NAYS *** 1 LVE *** 0 N/V</description></item><item><title>t2</title><link>{FL.replace('&', '&amp;').replace('1625', '1626')}</link>
<description>soon</description></item></channel></rss>""".encode()
off = F.official_floor(rss)
ok(off["H", "1625"]["tally"] == (2, 1) and off["H", "1626"]["tally"] is None, "an unreadable tally is unknown, not zero")
r = F.check_floor(rolls, off, [("H", "1625"), ("H", "1626")])
ok(r["matched"] == 1 and r["different"] == [] and r["missing"] == [("H", "1626")], "a vote Open States lacks is named")
off["H", "1625"]["tally"] = (3, 0)
ok(F.check_floor(rolls, off, [])["different"] == [("H", "1625")], "a different tally is named")


class Api:
    """Open States as it behaves: oldest change first, `updated_since` includes that very moment, a page can shift."""

    def __init__(self, stamps, per=2, moved=None):
        self.rows, self.per, self.moved, self.calls = [{"id": i, "updated_at": t} for i, t in stamps], per, moved, 0

    def get(self, _path, **p):
        self.calls += 1
        if self.moved and self.calls == 2:         # a bill already read changes while we read: later pages shift by one
            row = next(r for r in self.rows if r["id"] == self.moved)
            row["updated_at"] = "9"
        got = sorted((r for r in self.rows if r["updated_at"] >= p["updated_since"]), key=lambda r: (r["updated_at"], r["id"]))
        a = (p["page"] - 1) * self.per
        return {"results": [dict(r) for r in got[a:a + self.per]], "pagination": {"max_page": max(1, -(-len(got) // self.per))}}


ids = lambda bills: sorted(b["id"] for b in bills)   # noqa: E731
five = [("a", "1"), ("b", "2"), ("c", "3"), ("d", "4"), ("e", "5")]
got, mark, stopped = F.changed_bills(Api(five), "s", "0")
ok(ids(got) == list("abcde") and mark == "5" and not stopped, "everything since the day is read, and where we stopped is known")
ok(ids(F.changed_bills(Api(five, moved="a"), "s", "0")[0]) == list("abcde"), "a bill that changes while we read hides no other bill")
same = [(x, "3") for x in "abcde"]
ok(ids(F.changed_bills(Api(same), "s", "0")[0]) == list("abcde"), "bills changed at the same moment are all read")
got, mark, stopped = F.changed_bills(Api(five), "s", "0", max_pages=2)
ok(stopped and ids(got) == ["a", "b", "c"] and mark == "3", "a run that is cut short says so and says from where to go on")
ok(ids(F.changed_bills(Api(five), "s", mark)[0]) == ["c", "d", "e"], "and the next run misses nothing")
ok(F.changed_bills(Api([]), "s", "7") == ([], "7", ""), "a quiet day keeps the mark")


class Drops(Api):
    def get(self, path, **p):
        if self.calls == self.moved:
            raise OSError("connection lost")
        return Api.get(self, path, **p)


got, mark, stopped = F.changed_bills(Drops(five, moved=1), "s", "0")
ok(ids(got) == ["a", "b"] and mark == "2" and "connection lost" in stopped, "a lost connection keeps what was read and says so")
try:
    F.changed_bills(Drops(five, moved=0), "s", "0")
    ok(False, "a first request that fails must raise")
except OSError:
    ok(True, "a first request that fails raises")
with open("tools/text_corpus/openstates.py", encoding="utf-8") as fh:
    ok(re.search(r'^BASE = "(.+?)"', fh.read(), re.M)[1] == F.API, "the register names the address the client really asks")
print(f"pa_votes_feed: {n} checks passed")
