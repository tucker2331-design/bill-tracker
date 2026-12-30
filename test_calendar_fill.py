#!/usr/bin/env python3
"""The calendar's bill actions when LIS's HISTORY.CSV is frozen (open_anti_patterns #22). Offline; real rows of HB1016,
HB111 and SB102 (2026 and 2027 sessions), trimmed."""
import datetime
import glob
import json
import re
import sys

import pandas as pd

import bill_events_fill as F
import calendar_worker as cw

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        print(f"      got: {got!r}  want: {want!r}")
        FAILURES.append(label)


COLS = ["Bill_id", "History_date", "History_description", "History_refid"]
FILE = pd.DataFrame([["HB1016", "2/3/2026", "H Placed on Agriculture Agenda", "5400"],
                     ["SB102", "2/3/2026", "S Continued to next session in Finance and Appropriations (10-Y 5-N)", "S5V985"]],
                    columns=COLS)


def ev(action, date, code, refid="", event_code="", to=":"):
    return {"action": action, "date": date, "code": code, "refid": refid, "event_code": event_code, "to": to}


CACHE = {
    "HB1016": ("2|H0212|2026-02-04", [ev("Prefiled and ordered printed", "1/13/2026", "H", "26104949D", "H4020"),
                                      ev("Assigned HAPP sub: Higher Education", "2/4/2026", "H", "", "H0212")]),
    "SB102": ("2|S0594|2026-11-17", [ev("Continued from last session", "7/21/2026", "S", "S05", "S0544"),
                                     ev("Left in Finance and Appropriations", "11/17/2026", "S", "H10", "S0594"),
                                     ev("Governor's Action Deadline", "11/18/2026", " ")]),
    "HB1700": ("2|H2201|2026-12-21", [ev("Committee Referral Pending", "12/21/2026", "H", "", "H2201")])}


def grid(session="20271"):
    return [F.EVENTS_HEADER] + [[b, session, sig, "t", json.dumps(e)] for b, (sig, e) in CACHE.items()]


print("the missing actions join the file's rows, and nothing is repeated")
out, n, bad = cw.fill_history_from_bill_events(FILE.copy(), grid(), "20271")
rows = [tuple(r) for r in out[["Bill_id", "History_date", "History_description"]].values.tolist()]
check("only actions newer than the file, plus every action of a bill it lacks", (n, bad, rows[2:]), (5, 0, [
    ("HB1016", "2/4/2026", "H Assigned HAPP sub: Higher Education"), ("HB1700", "12/21/2026", "H Committee Referral Pending"),
    ("SB102", "7/21/2026", "S Continued from last session"), ("SB102", "11/17/2026", "S Left in Finance and Appropriations"),
    ("SB102", "11/18/2026", "Governor's Action Deadline")]))
check("the file's own rows are untouched", out[COLS].head(2).values.tolist(), FILE.values.tolist())
check("PLANTED: nothing rides on the table, or pandas copies it again for every row read and the run takes hours", (out.attrs, len(cw.FILLED_EVENTS)), ({}, n))
again, n2, _ = cw.fill_history_from_bill_events(out[COLS].copy(), grid(), "20271")
check("a file that has them already gains nothing", (n2, len(again)), (0, 7))
check("no job hangs data on a table that way", [f for f in glob.glob("*.py") + glob.glob("states/*.py") if re.search(r"\.attrs\b", open(f, encoding="utf-8").read())
                                                and not f.startswith("test_")], [])
check("an empty file still gives a calendar", cw.fill_history_from_bill_events(pd.DataFrame(), grid(), "20271")[1], 6)
check("another session's actions never enter", cw.fill_history_from_bill_events(FILE.copy(), grid("20261"), "20271")[1], 0)
check("an unreadable saved row is counted",
      cw.fill_history_from_bill_events(FILE.copy(), grid() + [["HB1", "20271", "", "", "{no"]], "20271")[2], 1)
try:
    cw.fill_history_from_bill_events(pd.DataFrame({"x": [1]}), grid(), "20271")
    check("columns we don't know are refused", "accepted", "refused")
except ValueError:
    check("columns we don't know are refused", "refused", "refused")

print("LIS's action code names the committee")
check("S0594 is Senate Finance", cw.committee_of_action_code("S0594"), "Senate Finance and Appropriations")
for odd in ("H4020", "S9994", "", None, float("nan"), "H02", "H02123"):
    check(f"{odd!r} names none", cw.committee_of_action_code(odd), None)

print("where an action sent the bill")
IDS = {"26": "S05", "7": "H07", "10": "H10", "1": "S01"}
SAID = [("SB102 reported and rereferred", "S04V475", "S0408", "Vote:26", "S05"), ("the same with the short vote number", "S4V475", "S0408", "Vote:26", "S05"),
        ("HB1238 referred on by voice vote", "", "H0114", "Vote:7", "H07"),
        ("SB228 failed motion points onward but moved nothing", "", "S1308", "Vote:26", ""),
        ("SB102 'Left in', LIS's slip", "H10", "S0594", "Vote:10", ""), ("HB49 'Left in', a slip in the same chamber", "S01", "S0594", "Vote:1", ""),
        ("continued: points at its own committee", "S5V985", "S0540", "Vote:26", ""),
        ("points at a vote, not a committee", "H01V2612696", "H0105", "Vote:297483", ""),
        ("a floor action", "SV768", "S5000", "Vote:26", ""), ("nothing at all", "", "", "", "")]
for label, refid, code, to, want in SAID:
    check(label, F.onward_code({"refid": refid, "event_code": code, "to": to}, lambda n: IDS.get(n, "")), want)
check("no live committee list: unknown, not guessed", F.onward_code({"refid": "S4V475", "event_code": "S0408", "to": "Vote:26"}, lambda n: ""), "")

print("the calendar engine puts the filled rows where LIS says (HB1238, 2026)")
import collections   # noqa: E402

cw.COMMITTEE_ID_TO_CODE.update({"7": "H07"})
hb1238 = [F.EVENTS_HEADER, ["HB1238", "20271", "2|H0707|2026-02-13", "t", json.dumps([
    ev("Referred to Committee on Agriculture, Chesapeake and Natural Resources", "1/14/2026", "H", "H01", "H0101", "Committee:1"),
    ev("Referred from Agriculture, Chesapeake and Natural Resources and referred to Counties, Cities and Towns (Voice Vote)",
       "2/11/2026", "H", "", "H0114", "Vote:7"),
    ev("House committee offered", "2/13/2026", "H", "26107144A_H8122", "H8122", "Vote:263656"),
    ev("Assigned HAPP sub: Higher Education", "2/14/2026", "H", "001", "H0212", "Subcommittee:35")])]]
df = cw.fill_history_from_bill_events(pd.DataFrame(), hb1238, "20271")[0]
df["CleanBill"], df["ParsedDate"] = df["Bill_id"], pd.to_datetime(df["History_date"])


class NoNetwork:
    def get(self, *a, **k):
        raise OSError("no network in this test")


got, key = [], ("HB1238", "20271")
cw.run_sequential_turing_machine(
    df, bill_locations={}, last_seen_date={}, api_schedule_map={}, docket_memory={}, convene_times={}, _append_event=got.append,
    push_system_alert=lambda *a, **k: None, source_miss_counts=collections.defaultdict(int), _admin_recovery_index={},
    _ministerial_codes=set(), _vote_id_set=set(), _refid_fanout={}, committee_modal_standing={}, adjourned_clock_by_date={},
    _floor_miss_dates=collections.Counter(), desc_col="History_description", refid_col="History_refid", _session_code_5d="20271",
    _legislation_event_cache={key: []}, _legislation_id_cache={key: ""}, _build_diagnostic_hint=lambda *a: "",
    _classify_refid=cw._classify_refid, _normalize_refid=cw._normalize_refid, http_session=NoNetwork(), _floor_hit=0, _floor_miss=0)
check("each action sits where it happened, and the bill moves on", [e["Committee"] for e in got],
      ["House Floor", "House Agriculture, Chesapeake and Natural Resources", "House Counties, Cities and Towns", "House Appropriations"])

print("a chamber met and the calendar has no action by it: one such day rings")
D = datetime.date
today, opens = D(2027, 1, 27), D(2027, 1, 13)
days = [D(2027, 1, d) for d in (18, 19, 20, 21, 22, 25, 26)]
met = {(d, c) for d in days for c in ("House", "Senate")}
frozen_mid_session = {(d, c) for d, c in met if d < D(2027, 1, 22)}   # the list stopped on the 21st, after good days
check("frozen after a good week: rings on the first missing days, not when the good week has aged out",
      cw.floor_days_without_actions(met, frozen_mid_session, today, opens, None),
      ([(D(2027, 1, 22), "House"), (D(2027, 1, 22), "Senate"), (D(2027, 1, 25), "House"), (D(2027, 1, 25), "Senate")], 12))
check("only the Senate's list stopped", cw.floor_days_without_actions(met, {x for x in met if x[1] == "House" or x[0] < D(2027, 1, 25)}, today, opens, None)[0],
      [(D(2027, 1, 25), "Senate")])
check("every day recorded: quiet, and it says how many it judged", cw.floor_days_without_actions(met, met, today, opens, None), ([], 12))
check("two days of grace for the nightly file", cw.floor_days_without_actions({(D(2027, 1, 26), "House")}, set(), today, opens, None), ([], 0))
check("a special session's day after the last sitting day is not this session's",
      cw.floor_days_without_actions({(D(2026, 4, 23), "Senate")}, set(), D(2026, 4, 27), D(2026, 1, 14), D(2026, 4, 22)), ([], 0))

print("the calendar against our own bill page")
PAGE = ["Bill", "Title", "", "", "", "", "", "", "", "", "Last Action"]


def head(session="20271", **k):
    return PAGE + ["", json.dumps(dict({"universe_count": 3, "session_code": session}, **k))]


def behind(df, dates, header=None):
    try:
        return cw.bills_behind_the_bill_page(df, header or head(), list(dates), list(dates.values()), "20271")
    except ValueError as err:
        return str(err)


NOW = {"HB1016": "2/4/2026", "HB1700": "12/21/2026", "SB102": "11/18/2026"}
check("level after the fill", behind(out, NOW), ([], 3))
check("PLANTED: the actions never arrived", behind(FILE, NOW), (["HB1016", "HB1700", "SB102"], 3))
check("PLANTED: a bill too long to save in Bill_Events is named", behind(out, dict(NOW, HB2="1/20/2027")), (["HB2"], 4))
check("another session's page is not compared", behind(out, NOW, head("20261")), "the bill page holds session 20261, the calendar 20271")
check("a page whose columns moved is refused", behind(out, NOW, ["Bill", "x"] + head()[11:]).startswith("the bill page's columns moved"), True)
check("an unreadable date is never a pass", behind(out, dict(NOW, HB2="soon")), "1 date(s) on the bill page can't be read (e.g. ['HB2'])")
check("an empty page is never a pass", behind(out, {}), "the bill page has no dated bill")


class Tab:
    def __init__(self, *reads):
        self.reads = list(reads)

    def get_all_values(self):
        return self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]


class Page:
    def __init__(self, rows):
        self.rows = rows

    def batch_get(self, ranges):
        assert ranges == ["A1:AZ1", "A2:A", "K2:K"]
        return [self.rows[:1], [r[:1] for r in self.rows[1:]], [r[10:11] for r in self.rows[1:]]]


class Book:
    def __init__(self, page, *events):
        self.tabs = {"Bill_Tracker": Page(page), F.EVENTS_TAB: Tab(*events)}

    def worksheet(self, name):
        return self.tabs[name]


page = [head()] + [[b] + [""] * 9 + [d] for b, d in NOW.items()]
waits = []
got = cw.read_missing_actions(Book(page, [F.EVENTS_HEADER], grid()), FILE.copy(), "20271", wait=waits.append)
check("read between the bill job's two writes: read once more, then level", (got[1], got[3], waits), (5, [], [60]))
got = cw.read_missing_actions(Book(page, [F.EVENTS_HEADER]), FILE.copy(), "20271", wait=waits.append)
check("PLANTED: the tab stays empty: every missing bill is named", got[3], ["HB1016", "HB1700", "SB102"])

print("the day the file stopped")
NOWU = datetime.datetime(2027, 2, 10, 12, 0, tzinfo=datetime.timezone.utc)
stopped = (NOWU - datetime.datetime(2027, 2, 4, 1, 0, tzinfo=datetime.timezone.utc)).total_seconds() / 60   # 8 PM on February 3 in Virginia
late = pd.DataFrame([["HB1", "2/2/2027", "H x", ""], ["HB2", "2/3/2027", "H x", ""]], columns=COLS)
check("a bill that acted that day is unproven", cw.bills_on_the_files_last_day(late, stopped, NOWU), ["HB2"])
check("a living file completes the day itself", cw.bills_on_the_files_last_day(late, 600, NOWU), [])

print("bills LIS's fields don't place")
NAMES = {"H01": "House Agriculture", "H02": "House Appropriations", "S04": "Senate Education and Health"}.get
name, by_id = (lambda c: NAMES(c, "")), (lambda n: {"2": "H02"}.get(n, ""))
lost_vote = ev("Reported from Agriculture and referred to Appropriations (21-Y 1-N)", "2/11/2026", "H", "H01V2612696", "H0105", "Vote:297483")
check("HB1465: LIS pointed at the vote, so where it went is unknown, and said", F.places_unknown([("HB1465", lost_vote)], name, by_id),
      ["HB1465 (sent on, committee not given)"])
check("the next committee action settles it", F.places_unknown(
    [("HB1465", lost_vote), ("HB1465", ev("Left in Appropriations", "2/18/2026", "H", "H02", "H0294"))], name, by_id), [])
check("a referral with its target given is placed", F.places_unknown([("HB1", dict(lost_vote, to="Vote:2"))], name, by_id), [])
check("a subcommittee's advice moves nothing", F.places_unknown(
    [("HB1", ev("Subcommittee recommends reporting and referring to Appropriations (9-Y 1-N)", "1/28/2026", "H", "H01001V2610790", "H0116", "Vote:292896"))], name, by_id), [])
check("PLANTED: a committee number we don't know", F.places_unknown([("HB1", ev("Referred to X", "1/14/2027", "H", "H25", "H2501", "Committee:300"))], name, by_id),
      ["HB1 (unknown committee number H25)"])
check("waiting for its first referral is not unknown", F.places_unknown([("HB1", ev("Committee Referral Pending", "1/14/2027", "H", "", "H2201", "Committee:"))], name, by_id), [])

print("were a committee's bills listed before it voted on them")
voted = {("2027-01-20", "House Education"): {f"HB{i}" for i in range(24)}, ("2027-01-21", "Senate Finance"): {f"SB{i}" for i in range(25)},
         ("2027-01-22", "Senate Rules"): {"SB99"}, ("2026-12-01", "House Rules"): {"HB500"}}
docket = {"2027-01-21": {f"SB{i}": ["Senate Finance"] for i in range(25)}}
check("PLANTED, as in 2026: House agendas read as empty", cw.meetings_we_did_not_list(voted, docket, today),
      ([("2027-01-20", "House Education", 24), ("2027-01-22", "Senate Rules", 1)], {"House": (0, 24), "Senate": (25, 26)}))

print("a new way to place rows recomputes every bill")
sig = lambda: cw._compute_stm_shared_sig("20271", pd.DataFrame(), set(), {}, {})  # noqa: E731
before = sig()
cw.COMMITTEE_ID_TO_CODE["999"] = "H01"
check("the committee list is part of what saved rows depend on", sig() != before, True)

_key = cw._place_key("H18V1", "H0805", "sub")
check("PLANTED: LIS corrects the number, the code or the destination alone: each counts as a change",
      [cw._place_key(*k) != _key for k in (("H18V2", "H0805", "sub"), ("H18V1", "H0806", "sub"), ("H18V1", "H0805", "H14"), ("H18V1", "H0805", "sub", "Vote"))],
      [True] * 4)
check("a new bill's paperwork has a class before LIS's full record is fetched",
      [cw._route_from_own_fields(*x) for x in (("H4020", "LegislationText"), ("S0201", "Committee"), ("S5660", "LegislationFile"))], ["admin"] * 3)
check("PLANTED: anything that could be a vote or a meeting stays unclassed and counted",
      [cw._route_from_own_fields("H0143", k) for k in ("Subcommittee", "Vote", "", None, float("nan"), "Something new")], [""] * 6)
check("a governor's action is never called paperwork", cw._route_from_own_fields("G7900", "LegislationText"), "executive")
check("a row of LIS's own file keeps its old fingerprint", [cw._place_key("H18V1", c, float("nan")) for c in ("", None, float("nan"))], ["H18V1"] * 3)
check("dates read in both of LIS's shapes; an unreadable one is None, which the fill counts",
      [str(cw._event_date(d)) for d in ("1/30/2026", " 2026-01-30 ", "2/30/2026", "soon", "", None)], ["2026-01-30"] * 2 + ["None"] * 4)

if FAILURES:
    print(f"\n{len(FAILURES)} FAILED: {FAILURES}")
    sys.exit(1)
print("\nall calendar fill checks passed")
