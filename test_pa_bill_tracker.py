#!/usr/bin/env python3
"""PA scheduled job smoke test — the real 2025_0 sample through pa_bill_tracker.build + write into a fake sheet.

Proves the PA site can read PA exactly the way the VA site reads VA: the SAME Bill_Tracker header (bill_rows.py), every
row the header's width, the completeness payload at AA1 carrying the keys the site's header/Health read
(universe_count == records_written), and one Metrics_History heartbeat under the bill worker's origin. No network.

Run: python3 test_pa_bill_tracker.py
"""
import datetime
import json
import sys

import urllib.error

import gspread

import bill_rows
import pa_bill_tracker as J
import test_pa_intake as S
from tools import unread_counts

FAILS = 0


def check(name, ok, detail=""):
    global FAILS
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    FAILS += 0 if ok else 1


class WS:
    def __init__(self):
        self.row_count, self.col_count, self.cells, self.appended = 10, 5, {}, []

    def resize(self, rows, cols): self.row_count, self.col_count = rows, cols
    def col_values(self, n):   # ...and the bill numbers on the tab
        return [r[n - 1] for r in self.cells.get("A1") or []]
    def get_values(self, value_render_option=None): return [list(r) for r in self.cells.get("A1") or []]
    def acell(self, a1):   # the publish breaker reads the prior payload (publish_breaker.read_prior)
        v = self.cells.get(a1)
        return type("Cell", (), {"value": v[0][0] if v else None})()
    def batch_clear(self, ranges): self.cells.clear()
    def update(self, values, range_name, value_input_option=None): self.cells[range_name] = values
    def batch_update(self, data, value_input_option=None):
        # sheet_replace writes ONE block "A1:<col><last row>" padded with blanks (audit #179); file it under "A1" with the
        # padding trimmed (the header never ends blank, so its width is the table's) so every check reads the table.
        for d in data:
            v = d["values"]
            if ":" in d["range"]:
                width = len(v[0]) - next(i for i, c in enumerate(reversed(v[0])) if c != "")
                v = [r[:width] for r in v]
                while v and not any(c != "" for c in v[-1]):
                    v.pop()
            self.cells[d["range"].split(":")[0]] = v
    def append_rows(self, rows): self.appended += rows


class Sheet:
    def __init__(self): self.tabs = {"Bill_Tracker": WS(), "Metrics_History": WS()}
    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]
    def add_worksheet(self, title, rows, cols):
        ws = self.tabs[title] = WS()
        ws.row_count, ws.col_count = rows, cols
        return ws


NOW = datetime.datetime(2026, 10, 31, 23, 36, tzinfo=datetime.timezone.utc)
records, comp, roster, calendar, where_grid = J.build(S.SampleFetcher(), now=NOW)
sheet = Sheet()
J.write(records, comp, sheet, roster, calendar, where_grid)
problems = unread_counts.unread("PA", "pa_bill_tracker.py", comp)
check("every problem the job counts is seen by somebody (tools/unread_counts.py)", problems == [], str(problems))
# A side tab lost to the shared Sheets limit is tried once more at the end; lost again, the run says so (audit #212)
class FlakyWS(WS):
    def __init__(self, fails): super().__init__(); self.fails, self.written = fails, False
    def update(self, values, range_name, value_input_option=None):
        if self.fails:
            self.fails -= 1
            raise gspread.exceptions.GSpreadException("429 quota")
        super().update(values, range_name, value_input_option)
        self.written = True
J.sheets_retry.SETTLE_WAIT_S = 0
def flaky_run(fails):
    sh, c = Sheet(), dict(comp)
    sh.tabs[J.action_where.ACTION_WHERE_TAB] = ws = FlakyWS(fails)
    out = J.write(records, c, sh, roster, calendar, where_grid)
    return out, c["action_where_status"], ws.written, sh.tabs["Metrics_History"].appended[-1][1]
check("a lost Action_Where write is made good on the last try", flaky_run(1) == ([], "ok", True, "OK"))
check("lost twice: the run reports the tab, and its heartbeat is not OK",
      flaky_run(2) == ([J.action_where.ACTION_WHERE_TAB], "write failed: GSpreadException", False, "WARN"))
bt = sheet.tabs["Bill_Tracker"]
rows = bt.cells["A1"]
check("same columns as Virginia's Bill_Tracker; column C names PA's source, not LIS",
      rows[0][:2] + rows[0][3:21] == bill_rows.BILL_TRACKER_HEADER[:2] + bill_rows.BILL_TRACKER_HEADER[3:]
      and rows[0][21:] == ["Pipeline (JSON)", "Links (JSON)"]
      and rows[0][2] == "Status (PA General Assembly)" and bill_rows.BILL_TRACKER_HEADER[2] == "Status (LIS)")
check("every row is the header's width", all(len(r) == len(rows[0]) for r in rows))
check("one row per PA record (5,269)", len(rows) - 1 == len(records) == 5269)
payload = json.loads(bt.cells["AA1"][0][0])
check("completeness at AA1: universe_count == records_written", payload["universe_count"] == payload["records_written"] == 5269)
check("session label from the export, not guessed", payload["session_display"] == "2025-2026 Regular Session"
      and payload["session_code"] == "2025_0")
check("grid grown to reach AA (col 27)", bt.col_count >= 27 and bt.row_count >= len(rows))
beat = sheet.tabs["Metrics_History"].appended
check("one heartbeat under the bill worker's origin", len(beat) == 1 and beat[0][1:3] == ["OK", "bill_system_metrics"])
hb17 = next(r for r in rows if r[0] == "HB17")
check("HB17's Links cell (column W) carries its text, memo and fiscal notes",
      [x["kind"] for x in json.loads(hb17[22])] == ["text", "memo", "document", "document"])
check("the grid clear reaches column W (A..W), so a stale Links cell can never survive a shorter run",
      bt.col_count >= 23)
check("HB17 row: signed, LDPC source, both floors passed", hb17[3] == "signed" and hb17[15] == J.PA.source_name
      and hb17[16] == hb17[17] == "passed")
check("the first publish has no baseline and says so", payload["publish_breaker"] == "no prior payload"
      and payload["publish_held_runs"] == 0)
# Publish breaker: a SMALLER list within the same session is held; the rows on screen and their payload stay.
held_sheet = Sheet()
held_sheet.tabs["Bill_Tracker"].cells["AA1"] = [[json.dumps(dict(payload, records_written=9999, universe_count=9999))]]
held_sheet.tabs["Bill_Tracker"].cells["A1"] = [["old rows"]]
comp_h = dict(comp)
J.write(records, comp_h, held_sheet, roster, calendar, where_grid)
hb = held_sheet.tabs["Bill_Tracker"]
held_payload = json.loads(hb.cells["AA1"][0][0])
check("publish breaker: a shrink within the session is NOT published; the old rows and their count stay",
      hb.cells["A1"] == [["old rows"]] and held_payload["records_written"] == 9999 and held_payload["publish_held_runs"] == 1
      and held_payload["publish_held"]["count"] == 5269, json.dumps(held_payload.get("publish_held")))
check("... nothing else built from the held run publishes (calendar, What's new places, roster) (Codex #317)",
      not ({J.CALENDAR_TAB, J.ROSTER_TAB, J.action_where.ACTION_WHERE_TAB} & set(held_sheet.tabs)), sorted(held_sheet.tabs))
check("... and the heartbeat still carries the hold",
      json.loads(held_sheet.tabs["Metrics_History"].appended[0][3]).get("publish_held_runs") == 1)
check("the same run, not held, does publish those tabs",
      {J.CALENDAR_TAB, J.ROSTER_TAB, J.action_where.ACTION_WHERE_TAB} <= set(sheet.tabs), sorted(sheet.tabs))
# PLANTED, on the real list: the state's file stops listing 40 bills. They stay on the site, Health's count climbs, and it ends when they are back.
gone_sheet, seen = Sheet(), []
full_n = len(records)
for run, recs in enumerate([records] + [records[40:]] * 5 + [records]):
    c = dict(comp, records_written=len(recs), universe_count=len(recs))
    J.write(recs, c, gone_sheet, roster, calendar, where_grid)
    tab = gone_sheet.tabs["Bill_Tracker"].cells
    seen.append((len(tab["A1"]) - 1, json.loads(tab["AA1"][0][0])["publish_held_runs"]))
check("40 real bills vanish at the source: none leaves the site, the alarm lasts exactly as long",
      seen == [(full_n, n) for n in (0, 1, 2, 3, 4, 5, 0)], str(seen))
# Committee roster (the PA War Room's member list)
rt = sheet.tabs.get("Committee_Roster")
check("Committee_Roster tab created with its header", rt is not None and rt.cells["A1"][0] == J.pa_roster.ROSTER_HEADER)
check("roster: 1,026 seats, 250 members, every bill's committee found",
      len(rt.cells["A1"]) - 1 == 1026 and payload["roster_members"] == 250 and payload["roster_status"] == "ok"
      and payload["bills_committee_without_roster"] == 0, json.dumps({k: payload.get(k) for k in ("roster_rows", "roster_status")}))
check("heartbeat carries the roster check", json.loads(beat[0][3]).get("bills_committee_without_roster") == 0)


class RosterDown(S.SampleFetcher):
    def get(self, url):
        if "assignments" in url:
            raise urllib.error.URLError("unreachable")
        return super().get(url)


class RosterEmpty(S.SampleFetcher):
    """The feed as it answered on 2026-12-02 and since: the NEXT session's channel, no members (audit #178)."""
    def get(self, url):
        if "assignments" in url:
            return (b'<?xml version="1.0"?><rss version="2.0"><channel><title>PA House Committee Assignments 2027-2028'
                    b'</title></channel></rss>')
        return super().get(url)


re_, ce, roe, _cale, _wge = J.build(RosterEmpty(), now=NOW)
check("an empty roster feed is NOT a roster: status says so, no coverage number is invented",
      len(re_) == 5269 and roe is None and ce["roster_status"] == "feed_empty: the previous tab stays"
      and "bills_committee_without_roster" not in ce, ce.get("roster_status"))
se = Sheet()
J.write(re_, ce, se, roe)
check("... and the previous roster tab is left alone (never replaced by an empty list)", "Committee_Roster" not in se.tabs)


# A new session without a list yet: last session's members must not stand on its bills (assumptions_audit #223)
def held_list(sh): return len(sh.tabs["Committee_Roster"].cells["A1"]) - 1
def payload_of(sh): return json.loads(sh.tabs["Bill_Tracker"].cells[J.COMPLETENESS_CELL][0][0])
def _lost(sh, tab, *a, **k):
    if tab == "Committee_Roster":
        raise OSError("lost")
    return _replace(sh, tab, *a, **k)


sn, new_session = Sheet(), {**ce, "session_code": "2027_0"}
J.write(records, dict(comp), sn, roster, calendar, where_grid)
J.write(re_, dict(ce), sn, None)
check("an empty feed within the session keeps the list", held_list(sn) == 1026)
sv = Sheet()   # a new session arrives and the finished one can't be saved
J.write(records, dict(comp), sv, roster, calendar, where_grid)
before = dict(sv.tabs["Bill_Tracker"].cells), dict(sv.tabs[J.CALENDAR_TAB].cells)
def _fails(*a):
    raise J.session_copy.NotSaved("half the rows arrived")
WS.spreadsheet, _save, J.session_copy.save = None, J.session_copy.save, _fails
J.write(records, {**comp, "session_code": "2027_0"}, sv, roster, calendar, where_grid)
J.session_copy.save = _save
check("the finished session is not replaced until it is saved: every bill and meeting stays, and Health counts it",
      sv.tabs["Bill_Tracker"].cells["A1"] == before[0]["A1"] and sv.tabs[J.CALENDAR_TAB].cells == before[1]
      and payload_of(sv)["session_code"] == "2025_0" and payload_of(sv)["publish_held_runs"] == 1
      and payload_of(sv)["publish_held"]["kind"] == J.session_copy.HELD, payload_of(sv).get("publish_breaker"))
_gate = J.session_copy.gate
J.session_copy.gate = lambda verdict, *a, **k: verdict   # what it saves is test_session_copy.py's job
_judge, _replace = J.publish_breaker.judge, J.sheet_replace.replace_or_create
J.publish_breaker.judge = lambda *a, **k: (True, "ok", None)   # which session may publish is the breaker's own test
for what, bills, payload, fresh in (("the new list", records, {**comp, "session_code": "2027_0"}, roster), ("clearing", re_, dict(new_session), None)):
    J.sheet_replace.replace_or_create = _lost
    try:
        J.write(bills, payload, sn, fresh)
        lost = False
    except OSError:
        lost = True
    check(f"{what}: a lost write is not swallowed", lost)
    J.sheet_replace.replace_or_create = _replace
    check(f"{what} not saved: the payload still says whose list is there",
          payload_of(sn)["roster_session"] == comp["session_code"] and held_list(sn) == 1026)
J.write(re_, dict(new_session), sn, None)
check("... and the next run clears it, and says so",
      held_list(sn) == 0 and "not shown for 2027_0" in payload_of(sn)["roster_status"], payload_of(sn)["roster_status"])
J.write(records, {**comp, "session_code": "2027_0"}, sn, roster)
check("the new session's own list is shown and noted", held_list(sn) == 1026 and payload_of(sn)["roster_session"] == "2027_0")
J.publish_breaker.judge, J.session_copy.gate = _judge, _gate


r2, c2, ro2, cal2, _wg2 = J.build(RosterDown(), now=NOW)
check("a broken roster feed never holds back the bills (published as roster_status)",
      len(r2) == 5269 and ro2 is None and c2["roster_status"] == "unavailable: URLError")
s2 = Sheet()
J.write(r2, c2, s2, ro2)
check("... and the previous roster tab is left alone (not cleared)", "Committee_Roster" not in s2.tabs)


class Refused(S.SampleFetcher):
    def get(self, url):
        if "members" in url:
            raise J.pa_fetch.FeedRefused("403")
        return super().get(url)


try:
    J.build(Refused(), now=NOW)
    check("a 403 on a roster feed still stops the whole run (owner rule)", False)
except J.pa_fetch.FeedRefused:
    check("a 403 on a roster feed still stops the whole run (owner rule)", True)
# Calendar (Sheet1 in the layout the Calendar screen reads)
ct = sheet.tabs.get("Sheet1")
check("Sheet1 calendar tab written in the calendar subsystem's header",
      ct is not None and ct.cells["A1"][0] == J.pa_calendar.SHEET1_HEADER and ct.cells["AA1"] == [[payload["checked_at_utc"]]])
check("calendar: 5 meetings (7 listed, 2 duplicates), none with bills, 214 past session days",
      (payload["calendar_meetings"], payload["calendar_meetings_duplicate"], payload["calendar_meetings_without_bills"],
       payload["calendar_session_days"]) == (5, 2, 5, 214))
check("a roster outage keeps the calendar (source names instead of display names)",
      cal2 is not None and any(r[4] == "HOUSE APPROPRIATIONS" for r in cal2[1:]))
pipe = [json.loads(r[21]) for r in rows[1:] if r[0][1] == "B"]
check("pipeline column: every bill has a stage; 388 parked (359 floor 1st, 29 floor 2nd)",
      all(p.get("stage") for p in pipe) and sum(p["parked"] for p in pipe) == 388
      and sum(p["parked"] and p["stage"] == "floor1" for p in pipe) == 359)
check("nothing written for Virginia (no VA sheet id read)", "SPREADSHEET_ID" not in J.__dict__)
_now = __import__("datetime").datetime(2026, 11, 16, 18, 0, tzinfo=__import__("datetime").timezone.utc)
check("speed switch (slow): skip when published under 6 h ago; run when older, unreadable, or in the future",
      (J.slow_skip(_now, "2026-11-16T15:00:00Z", 6), J.slow_skip(_now, "2026-11-16T11:00:00Z", 6), J.slow_skip(_now, "garbage", 6),
       J.slow_skip(_now, "2026-11-17T09:00:00Z", 6)) == (True, False, False, False))
sys.exit(1 if FAILS else 0)
