#!/usr/bin/env python3
"""Goldens for bill_events_fill (audit #181). Offline: real LIS rows measured 2026-12-19, fake fetcher, no network.

HB1532 (prefiled 9/23/2026) had NO history rows because LIS's HISTORY.CSV froze on 2026-07-30; LIS's own bill page
shows two dated rows. HB9 (carried over) had its 2026 history but not "Continued from last session" (7/21) or
"Left in Committee Rules" (11/17), which BILLS.CSV dates 11/17/2026.
"""
import datetime
import json
import sys

import bill_events_fill as F

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        print(f"      got: {got!r}  want: {want!r}")
        FAILURES.append(label)


def _one(s, fmt):
    try:
        return datetime.datetime.strptime(s, fmt).date()
    except ValueError:
        return None   # this format does not fit; the caller tries the next, and None means "unparseable"


def parse(s):
    s = str(s).strip()
    return next((d for d in (_one(s, f) for f in ("%m/%d/%Y", "%Y-%m-%d")) if d is not None), None)


D = datetime.date
HIST = {   # HISTORY.CSV rows as bill_tracker ingests them (HB9's real 2026 rows, trimmed)
    "HB9": [{"action": "Prefiled and ordered printed; Offered 01-14-2026 26101668D", "date": "12/19/2025",
             "refid": "26101668D", "code": "H"},
            {"action": "Continued to next session in Rules (Voice Vote)", "date": "2/6/2026", "refid": "", "code": "H"}],
    "HB100": [{"action": "Reported from Courts", "date": "2/6/2026", "refid": "H08", "code": "H"}],
}
SOURCE = {   # BILLS.CSV: latest action date + signature (Last_actid|date)
    "HB1532": {"latest": D(2026, 9, 23), "sig": "H2201|2026-09-23"},
    "HB9": {"latest": D(2026, 11, 17), "sig": "H2094|2026-11-17"},
    "HB100": {"latest": D(2026, 2, 6), "sig": "H1|2026-02-06"},     # up to date: never fetched
}
IDS = {"HB1532": 102469, "HB9": 98631, "HB100": 5}
EVENTS = {   # LIS GetPublicLegislationEventHistoryListAsync, as states/va_lis.fetch_bill_events returns them
    102469: [{"action": "Prefiled and ordered printed; Offered 01-13-2027 27100087D", "date": "9/23/2026",
              "refid": "", "code": "H"},
             {"action": "Committee Referral Pending", "date": "9/23/2026", "refid": "", "code": "H"}],
    98631: [{"action": "Prefiled and ordered printed; Offered 01-14-2026 26101668D", "date": "12/19/2025",
             "refid": "", "code": "H"},
            {"action": "Continued to 2027 in Rules (Voice Vote)", "date": "2/6/2026", "refid": "", "code": "H"},
            {"action": "Continued from last session", "date": "7/21/2026", "refid": "H20", "code": "H"},
            {"action": "Left in Committee Rules", "date": "11/17/2026", "refid": "H20", "code": "H"}],
}

print("behind = BILLS.CSV newer than our newest history row")
check("no history + a dated BILLS row is behind", F.is_behind(D(2026, 9, 23), [], parse), True)
check("same date is not behind", F.is_behind(D(2026, 2, 6), HIST["HB100"], parse), False)
check("no BILLS date is never behind", F.is_behind(None, [], parse), False)

print("plan: only behind bills, no-history first, capped")
hist = {k: [dict(r) for r in v] for k, v in HIST.items()}
to_fetch, stats = F.plan(IDS, SOURCE, hist, {}, parse)
check("fetch order", to_fetch, ["HB1532", "HB9"])
check("plan stats", stats, {"events_due": 2, "events_backlog": 0, "events_no_id": 0})
capped, cstats = F.plan(IDS, SOURCE, hist, {}, parse, cap=1)
check("cap leaves a counted backlog", (capped, cstats["events_backlog"]), (["HB1532"], 1))
nid, nstats = F.plan({"HB9": 98631}, SOURCE, hist, {}, parse)
check("a bill with no LIS id is counted, not fetched", (nid, nstats["events_no_id"]), (["HB9"], 1))
same, _ = F.plan(IDS, SOURCE, hist, {"HB1532": {"sig": "H2201|2026-09-23", "events": []}}, parse)
check("matching cached signature is not fetched again", same, ["HB9"])

print("fetch: failures counted, never fatal")
cache = {}


def fake(lid):
    if lid == 98631:
        raise TimeoutError("read timed out")
    return EVENTS[lid]


got = F.fetch(["HB1532", "HB9"], IDS, SOURCE, cache, fake)
check("one fetched, one failed", (got["events_fetched"], got["events_fetch_failed"]), (1, 1))
check("failure sampled", got["events_fetch_failed_sample"], ["HB9: TimeoutError: read timed out"])
try:
    F.fetch(["HB1532"], IDS, SOURCE, {}, lambda lid: {}["boom"])
    check("a coding error inside the fetcher propagates", "swallowed", "raised")
except KeyError:
    check("a coding error inside the fetcher propagates", "raised", "raised")
cache = {}
F.fetch(["HB1532", "HB9"], IDS, SOURCE, cache, lambda lid: EVENTS[lid])

print("merge: all events for no-history bills, only newer ones otherwise")
m = F.merge(hist, cache, set(IDS), parse)
check("HB1532 gets LIS's two dated rows",
      [(r["date"], r["action"]) for r in hist["HB1532"]],
      [("9/23/2026", "Prefiled and ordered printed; Offered 01-13-2027 27100087D"),
       ("9/23/2026", "Committee Referral Pending")])
check("HB9 keeps its history and gains only the two later actions",
      [r["date"] for r in hist["HB9"]], ["12/19/2025", "2/6/2026", "7/21/2026", "11/17/2026"])
check("refid carried for the structural position", hist["HB9"][-1]["refid"], "H20")
check("merge stats", m, {"events_filled_bills": 2, "events_rows_added": 4})
check("nothing behind after the fill", F.count_behind(SOURCE, hist, parse), (0, []))
again = F.merge(hist, cache, set(IDS), parse)
check("a second merge adds nothing (no duplicates)", again["events_rows_added"], 0)

print("cache tab round-trip")
grid, oversize = F.cache_rows(cache, "20271", set(IDS), "2026-12-19T20:00:00Z")
check("header + 2 rows", (len(grid), grid[0], oversize), (3, F.EVENTS_HEADER, 0))
loaded, bad = F.load_cache(grid, "20271")
check("reloads the same events", (loaded["HB9"]["events"], loaded["HB9"]["sig"], bad), (EVENTS[98631], "H2094|2026-11-17", 0))
check("fetch time kept for unchanged rows", F.cache_rows(loaded, "20271", set(IDS), "LATER")[0][1][3], "2026-12-19T20:00:00Z")
check("other session ignored", F.load_cache(grid, "20281")[0], {})
check("bad JSON counted", F.load_cache([F.EVENTS_HEADER, ["HB1", "20271", "", "", "{not json"]], "20271"), ({}, 1))
big = {"HB9": {"sig": "x", "events": [{"action": "x" * F.CELL_LIMIT, "date": "1/1/2026"}], "fresh": True}}
check("oversize bill not cached, counted", F.cache_rows(big, "20271", {"HB9"}, "t")[1], 1)
check("bills that left the universe are dropped", len(F.cache_rows(cache, "20271", {"HB9"}, "t")[0]), 2)


class Tab:
    def __init__(self): self.rows, self.row_count, self.col_count, self.cut = [], 5, 5, 0
    def get_all_values(self): return [r for r in self.rows if any(r)]
    def resize(self, rows, cols): self.row_count, self.col_count = rows, cols
    def batch_update(self, data, value_input_option=None): self.rows = [list(r) for r in data[0]["values"]][:self.cut or None]


class Book:
    def __init__(self): self.tabs = {}
    def add_worksheet(self, title, rows, cols):
        self.tabs[title] = Tab()
        return self.tabs[title]
    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]


import gspread   # noqa: E402

print("a finished session's actions are kept (open_anti_patterns #25)")
book = Book()
check("same session: nothing to keep, no tab made", (F.keep_finished(book, grid, "20271"), book.tabs), ({}, {}))
check("a new session: every bill kept", F.keep_finished(book, grid, "20281"), {"20271": 2})
check("... and reads back as it was", F.load_cache(book.tabs["Bill_Events_20271"].rows, "20271")[0], loaded)
check("a shorter tab later loses no kept bill", (F.keep_finished(book, grid[:2], "20281"), len(book.tabs["Bill_Events_20271"].get_all_values())), ({"20271": 2}, 3))
book.tabs["Bill_Events_20271"].cut = 2
try:
    F.keep_finished(book, grid, "20281")
    check("a copy that lost a row stops the overwrite", "no error", "ValueError")
except ValueError as err:
    check("a copy that lost a row stops the overwrite", "1 of 2 bills" in str(err), True)
json.dumps(grid)   # the grid must be plain JSON-able cells for the Sheets write

print("bill job wiring: BILLS.CSV down -> cache still merged, behind = unknown (Codex P2 #323)")
import bill_tracker as BT   # noqa: E402  (heavy import: the real pipeline function, no network used below)

calls = []


class _Adapter:   # the state adapter, with a fetcher that must NOT be called when BILLS.CSV is down
    @staticmethod
    def fetch_bill_events(_http, lid, _sess):
        calls.append(lid)
        return EVENTS[lid]


_real = BT._ADAPTER
BT._ADAPTER = _Adapter
try:
    universe = [{"LegislationNumber": "HB 1532", "LegislationID": 102469},
                {"LegislationNumber": "HB9", "LegislationID": 98631}]
    hist = {k: [dict(r) for r in v] for k, v in HIST.items()}
    ex = {"events_cache_grid": grid}          # the cache tab from the round-trip above
    st = BT._fill_history_from_events(None, "20271", universe, {}, hist, ex)   # {} = BILLS.CSV unavailable
    check("no LIS fetch without the change signal", calls, [])
    check("cached events still merged", [r["date"] for r in hist["HB1532"]], ["9/23/2026", "9/23/2026"])
    check("behind is UNKNOWN, not 0", (st["history_behind_lis"], st["history_behind_lis_of"]), (None, 0))
    meta = {"HB1532": {"latest_action_date": D(2026, 9, 23), "latest_action_sig": "H2201|2026-09-23"},
            "HB9": {"latest_action_date": D(2026, 11, 17), "latest_action_sig": "H2094|2026-11-17"}}
    hist = {k: [dict(r) for r in v] for k, v in HIST.items()}
    st = BT._fill_history_from_events(None, "20271", universe, meta, hist, {"events_cache_grid": []})
    check("cold start fetches both behind bills", sorted(calls), [98631, 102469])
    check("nothing behind after the fill", (st["history_behind_lis"], st["history_behind_lis_of"]), (0, 2))
    st = BT._fill_history_from_events(None, "20271", universe, meta, {k: [dict(r) for r in v] for k, v in HIST.items()}, None)
    check("no cache passed (tests/replay): nothing fetched, gap still counted", (st["events_fill_ran"], st["history_behind_lis"]), (False, 2))
finally:
    BT._ADAPTER = _real

print("VA adapter: a null event is skipped and counted, never a crash (Gemini high #323)")
import states.va_lis as VL   # noqa: E402


class _R:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {"LegislationEvents": [None, {"EventDate": "2026-09-23T09:46:00", "ChamberCode": None,
                                             "Description": "Committee Referral Pending", "ReferenceNumber": None}]}


class _S:
    def get(self, *a, **k):
        return _R()


rows = VL.fetch_bill_events(_S(), 102469, "20271")
check("null event skipped, real one kept", ([dict(r) for r in rows], rows.skipped_no_date),
      ([{"action": "Committee Referral Pending", "date": "9/23/2026", "refid": "", "event_code": "", "to": ":", "code": " "}], 1))

print("Withdrawn events stay out and roll calls keep their number (audit #219, real HB111 events)")


def _link(kind, tail):
    return {"ActionReferenceType": kind, "BillHistoryLink": f"https://lis.virginia.gov/{tail}"}


_vote = _link("VoteItem", "vote-details/HB111/20261/SV699")
_hb111 = [   # trimmed from LIS's answer of 2026-12-28; HISTORY.CSV has the three kept rows, with refid SV699 on the vote
    {"EventDate": "2026-02-26T00:00:00", "ChamberCode": "S", "Description": "Rules suspended"},
    {"EventDate": "2026-02-26T13:36:40", "ChamberCode": "S", "VoteTally": "(40-Y 0-N 0-A)",
     "Description": "Constitutional reading dispensed  Block Vote (on 2nd reading) (40-Y 0-N 0-A)",
     "BillHistoryReferences": [_vote, _link("Committee", "20261/committee-information/S08/committee-details")]},
    {"EventDate": "2026-02-26T00:00:00", "ChamberCode": "S", "Description": "Rules suspended",
     "DeletionDate": "2026-02-27T00:29:18.24"},
    {"EventDate": "2026-02-27T11:30:00", "ChamberCode": "S", "Description": "Read third time"}]


def _read(events):
    _R.json = lambda self: {"LegislationEvents": events}
    return VL.fetch_bill_events(_S(), 98749, "20261")


rows = _read(_hb111)
check("the withdrawn copy is left out and counted",
      ([r["action"][:15] for r in rows], rows.skipped_withdrawn), (["Rules suspended", "Constitutional ", "Read third time"], 1))
check("the roll call carries the number HISTORY.CSV gives it", [r["refid"] for r in rows], ["", "SV699", ""])
rows = _read([{**_hb111[1], "BillHistoryReferences": [_vote, _link("VoteItem", "vote-details/HB111/20261/SV700")]}])
check("two numbers on one event: blank and counted, not guessed", (rows[0]["refid"], rows.vote_number_unclear), ("", 1))
check("LIS's action code is kept with the action", _read([{**_hb111[1], "EventCode": "S4145"}])[0]["event_code"], "S4145")
check("and so is what the action points at (26 is LIS's own number for Senate Finance)",
      _read([{**_hb111[1], "ReferenceType": "Vote", "ReferenceID": "26"}])[0]["to"], "Vote:26")
rows = _read([{**_hb111[1], "ReferenceNumber": "S08"}])
check("LIS's own reference number still comes first", rows[0]["refid"], "S08")
for odd in (None, "x", [None, 3, {"ActionReferenceType": "VoteItem"}],
            [_link("VoteItem", "vote-details/")], [_link("VoteItem", "vote-details/HB111/20261")]):
    check(f"odd link list {odd!r} is just no number", _read([{**_hb111[1], "BillHistoryReferences": odd}])[0]["refid"], "")
# A day like SB102's 1/22/2026: LIS lists the actions in one order and its clock times say another.
_day = [{"EventDate": f"2026-01-22T{t}:00", "ChamberCode": "S", "Description": d} for t, d in (
    ("10:00", "Reported from Education and Health"), ("00:00", "Assigned sub"), ("09:00", "Senate committee offered"))]
check("same-day actions keep LIS's order, whatever their clock times", [r["action"] for r in _read(_day)],
      ["Reported from Education and Health", "Assigned sub", "Senate committee offered"])
check("days still run oldest first", [r["date"] for r in _read([_hb111[3], _hb111[0]])], ["2/26/2026", "2/27/2026"])
got = F.fetch(["HB9"], IDS, SOURCE, {}, lambda lid: _read(_hb111))
check("the count reaches the job's report", got["events_skipped_withdrawn"], 1)

print("where an action sent the bill")
NUMBERS = {"26": "S05", "7": "H07", "10": "H10", "1": "S01"}
SAID = [("SB102 reported and rereferred", "S04V475", "S0408", "Vote:26", "S05"), ("the same with the short vote number", "S4V475", "S0408", "Vote:26", "S05"),
        ("HB1238 referred on by voice vote", "", "H0114", "Vote:7", "H07"),
        ("SB228 failed motion points onward but moved nothing", "", "S1308", "Vote:26", ""),
        ("SB102 'Left in', LIS's slip", "H10", "S0594", "Vote:10", ""), ("HB49 'Left in', a slip in the same chamber", "S01", "S0594", "Vote:1", ""),
        ("continued: points at its own committee", "S5V985", "S0540", "Vote:26", ""),
        ("points at a vote, not a committee", "H01V2612696", "H0105", "Vote:297483", ""),
        ("a floor action", "SV768", "S5000", "Vote:26", ""), ("nothing at all", "", "", "", "")]
for label, refid, code, to, want in SAID:
    check(label, F.onward_code({"refid": refid, "event_code": code, "to": to}, lambda n: NUMBERS.get(n, "")), want)
check("no live committee list: unknown, not guessed", F.onward_code({"refid": "S4V475", "event_code": "S0408", "to": "Vote:26"}, lambda n: ""), "")

print("A refid that contradicts its own row's chamber places nothing (audit #182, real SB102 rows)")
# LIS's event list, 2026-12-19: SB102 "Left in Finance and Appropriations", chamber code S, ReferenceNumber H10
# (House Finance). Trusting the refid drew SB102 as crossed over into House Finance.
sb102 = [{"action": "S Continued to next session in Finance and Appropriations (10-Y 5-N)", "date": "2/3/2026",
          "refid": "S05", "code": "S"},
         {"action": "Continued from last session", "date": "7/21/2026", "refid": "S05", "code": "S"},
         {"action": "Left in Finance and Appropriations", "date": "11/17/2026", "refid": "H10", "code": "S"}]
pos = BT._derive_position(sb102, "SB102")
check("SB102 stays in the Senate, not crossed", (pos["current_chamber"], pos["crossed_over"], pos["last_committee"]),
      ("Senate", False, "Senate Finance and Appropriations"))
aw = {}
check("the row's own code is shown", BT._action_where(sb102, "SB102", aw), "SSS")
check("counted once, with the bill named", (aw.get("action_where_disagree"), aw.get("action_where_disagree_sample")),
      (1, ["SB102:H10"]))
# A real crossover is untouched: a House refid on a House-coded row of a Senate bill.
pos = BT._derive_position(sb102[:1] + [{"action": "H Referred to Committee on Finance", "date": "2/20/2026",
                                         "refid": "H10", "code": "H"}], "SB102")
check("a genuine crossover still counts", (pos["current_chamber"], pos["crossed_over"]), ("House", True))

if FAILURES:
    print(f"\n{len(FAILURES)} FAILED: {FAILURES}")
    sys.exit(1)
print("\nall bill_events_fill checks passed")
