#!/usr/bin/env python3
"""session_copy.py: a finished session is saved and proved saved before the next one replaces it."""
import copy
import datetime
import itertools
import json
import os
import sys

import gspread

import session_copy as C

n = 0
IDS = itertools.count(100)
NOW = datetime.datetime(2027, 1, 5, 15, 0, tzinfo=datetime.timezone.utc)
TODAY = NOW.date()
OK = (True, "new session (2025_0 -> 2027_0)", None)


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        raise AssertionError(msg)


class Tab:
    def __init__(self, book, title, rows=1, cols=1, grid=(), ident=0):
        self.spreadsheet, self.title, self.grid, self.id = book, title, [list(r) for r in grid], ident
        self.row_count, self.col_count, self.locked = rows, cols, False

    def get_values(self, value_render_option=None):
        return copy.deepcopy(self.grid)

    def col_values(self, _n):
        return [r[0] if r else "" for r in self.grid]

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols

    def batch_update(self, data, value_input_option):
        assert value_input_option == "RAW" and len(data) == 1 and data[0]["range"].startswith("A1:")
        assert len(data[0]["values"]) <= self.row_count
        self.grid = self.spreadsheet.damage(copy.deepcopy(data[0]["values"]))


class Book:
    def __init__(self, world, key):
        self.world, self.id, self.tabs, self.client = world, key, [], self
        self.damage = lambda g: g
        world[key] = self

    def open_by_key(self, key):
        return self.world[key]

    def add(self, title, grid):
        self.tabs.append(Tab(self, title, len(grid) + 50, 27, grid, next(IDS)))
        return self.tabs[-1]

    def worksheets(self):
        return list(self.tabs)

    def worksheet(self, title):
        for t in self.tabs:
            if t.title == title:
                return t
        raise gspread.exceptions.WorksheetNotFound(title)

    def batch_update(self, body):                                        # all or nothing, as Google does it
        make, lock = body["requests"]
        p, g = make["addSheet"]["properties"], make["addSheet"]["properties"]["gridProperties"]
        assert p["title"] not in [t.title for t in self.tabs] and p["sheetId"] not in [t.id for t in self.tabs] and len(p["title"]) <= 100
        assert lock["addProtectedRange"]["protectedRange"]["range"] == {"sheetId": p["sheetId"]}
        t = Tab(self, p["title"], g["rowCount"], g["columnCount"], [], p["sheetId"])
        t.locked = True
        self.tabs.append(t)


def world():
    w = {}
    live, archive = Book(w, "live"), Book(w, C.ARCHIVE_ID)
    live.add("Bill_Tracker", [["Bill", "Title"]] + [[f"HB{i}", f"title {i}", "", i] for i in range(1, 400)])
    live.add("Sheet1", [["Date", "Bill"], ["2026-11-10", "HB1"], [], ["2026-11-12", "HB2", ""]])
    live.add("A_New_Tab", [["x"], [True], [1.5]])
    live.add("Committee_Roster", [["Chamber", "Member"]])
    live.add("Empty_1", [])
    live.add("Empty_2", [])
    live.add("Metrics_History", [["log"], ["row"]])
    archive.add("Session_20261", [["Virginia"]])
    return live, archive


def copies(archive, tab):
    return [t for t in archive.tabs if t.title.startswith(f"PA 2025_0 {tab} ")]


PRIOR = {"session_code": "2025_0", "records_written": 399}


def ring(live, prior=PRIOR, session="2027_0", today=TODAY, verdict=OK):
    return C.gate(verdict, live.tabs[0], "PA", prior, session, 12, today)


live, archive = world()
lines = C.save(live, "PA", "2025_0", NOW)
ok(len(archive.tabs) == 7 and all(len(copies(archive, t.title)) == 1 for t in live.tabs[:6]) and len(live.tabs) == 8 and not copies(archive, "Metrics_History"),
   f"every tab but the logs, a tab nobody listed included: {[t.title for t in archive.tabs]}")
ok(all(C.read(copies(archive, t.title)[0]) == C.read(t) for t in live.tabs[:6]), "row for row")
ok(all(t.locked for t in archive.tabs[1:]) and not archive.tabs[0].locked, "the copies are locked, nothing else is touched")
ok("HOLDS NO ROWS" in lines[4] and "HOLDS NO ROWS" not in lines[0], "an empty list is saved and said to be empty")
ok(all("already" in x for x in C.save(live, "PA", "2025_0", NOW + datetime.timedelta(9))) and len(archive.tabs) == 7,
   "a later run copies nothing")
ok(C.check(live) == [], "every copy reads back")

live.tabs[1].grid = [["Date", "Bill"]]                                   # emptied before the rollover (open_anti_patterns #19)
out = C.save(live, "PA", "2025_0", NOW)
ok([len(t.grid) for t in copies(archive, "Sheet1")] == [4, 1] and "changed since" in out[2], "an emptied tab is saved beside the good copy, never over it")

copies(archive, "Bill_Tracker")[0].grid[7][1] = "changed"
ok(len(C.check(live)) == 1, "a copy changed afterwards is named")
ok("every cell matches" in C.save(live, "PA", "2025_0", NOW)[0] and C.check(live) == [] and len(copies(archive, "Bill_Tracker")) == 1, "and put right")

live, archive = world()
ok(ring(live) == OK and len(archive.tabs) == 7, "the new session goes ahead once the old one is saved")
ok(ring(live, session="2025_0") == OK and ring(live, prior=None, verdict=(False, "x", {}))[0] is False, "same session, or already refused: untouched")
for what, harm in (("half the rows", lambda g: g[:len(g) // 2]), ("one wrong cell", lambda g: g[:-1] + [["HB0"]]), ("nothing", lambda g: [])):
    live, archive = world()
    archive.damage = harm
    good, why, held = ring(live)
    ok(not good and "could not be saved first" in why and held["kind"] == C.HELD and held["runs"] == 1, f"{what} arrived: refused, {why}")
    ok(len(C.check(live)) == 1, f"{what}: the bad copy is never taken for a good one")
    ok(ring(live, prior=dict(PRIOR, publish_held=held))[2]["runs"] == 2 and len(archive.tabs) == 2, "each refused run is counted, and leaves nothing more")
    archive.damage = lambda g: g
    ok(ring(live) == OK and C.check(live) == [] and len(archive.tabs) == 7, f"{what}: the next good run finishes that same tab")
live, archive = world()
archive.worksheets = lambda: (_ for _ in ()).throw(gspread.exceptions.GSpreadException("no such workbook"))
ok(ring(live)[0] is False, "no archive to reach: refused")
live, archive = world()
archive.worksheets = lambda: 1 / 0
try:
    stopped = ring(live) and False
except ZeroDivisionError:
    stopped = True
ok(stopped, "a fault of our own is never called a Google failure: the job stops, before it replaces anything")
live, archive = world()
archive.tabs[0].row_count = 370_000
ok("no room" in ring(live)[1] and len(archive.tabs) == 1, "a full archive: refused before anything is copied")


# Google fails at every single call in turn, for one call or a stretch, before or after doing the work; then it comes back.
class Outage(OSError):
    pass


CALLS = {Tab: ("get_values", "batch_update"), Book: ("batch_update", "worksheet", "worksheets")}
real = {(cls, name): getattr(cls, name) for cls, names in CALLS.items() for name in names}
count = {"left": 0, "down": 1}


def failing(fn, after):
    def call(self, *a, **k):
        count["left"] -= 1
        down = -count["down"] < count["left"] <= 0
        if down and not after:
            raise Outage("Google is down")
        out = fn(self, *a, **k)
        if down:
            raise Outage("Google did it, and the answer was lost")
        return out
    return call


points = 0
for after in (False, True):
    for down in (1, 5):
        at = 0
        while True:
            at += 1
            live, archive = world()
            live.tabs[0].grid[0].append(json.dumps(PRIOR))
            prior, reached = PRIOR, False
            for run in range(3):                                         # three bad runs in a row, each stamped on the bill tab
                count.update(left=at, down=down)
                for (cls, name), fn in real.items():
                    setattr(cls, name, failing(fn, after))
                good, why, held = ring(live, prior=prior)
                for (cls, name), fn in real.items():
                    setattr(cls, name, fn)
                reached = reached or count["left"] <= 0
                ok(good or held["runs"] == run + 1, "refused and counted")
                prior = PRIOR if good else dict(PRIOR, publish_held=held)
                live.tabs[0].grid[0] = ["Bill", "Title", json.dumps(prior)]
            points += reached
            ok(ring(live, prior=prior) == OK and C.check(live) == [], f"call {at}, {down} lost: the next good run saves everything")
            ok(C.fingerprint(C.read(live.worksheet("Bill_Tracker 2025_0"))) == C.fingerprint(C.read(live.tabs[0])), "and the pages' copy is whole")
            ok(len(live.tabs) == 8, "one pages' copy")
            ok(len(archive.tabs) == 7 and all(t.locked for t in archive.tabs[1:]), f"call {at}, {down} lost, after={after}: one locked copy of each tab")
            if not reached:
                break
ok(points > 60, f"the outage was tried at every call ({points})")
live.tabs[0].grid[3][1] = "a new title"
ok("changed since" in C.save(live, "PA", "2025_0", NOW)[0], "a real change is still copied")

# The pages' copy: the finished bill list in the state's own sheet, where an old star or link finds its bill
live, archive = world()
live.tabs[0].grid[0].append(json.dumps(PRIOR))
C.save(live, "PA", "2025_0", NOW)
page = live.worksheet("Bill_Tracker 2025_0")
ok(C.read(page) == C.read(live.tabs[0]) and page.locked and C.session_in(page.grid, "session_code") == "2025_0", "whole, locked, and it names its session")
ok(not [t for t in archive.tabs if "Bill_Tracker 2025_0 " in t.title], "a pages' copy is not archived as a tab of its own")
whole = copy.deepcopy(live.tabs[0].grid)
live.tabs[0].grid = whole[:200]                                          # the list lost half its bills before the rollover
ok(ring(live) == OK and len(C.read(page)) == 400 and any("kept as it is, it has 200 bill(s)" in x for x in C.save(live, "PA", "2025_0", NOW)),
   "never replaced by a list that lacks one of its bills")
live.tabs[0].grid = whole + [["HB400", "one more"]]
ok(ring(live) == OK and len(C.read(page)) == 401, "a fuller list does replace it")
page.grid[5] = ["HB_BAD", "x"]                                           # damaged: it matches nothing the archive holds
ok(ring(live) == OK and C.read(page) == C.read(live.tabs[0]), "a damaged one is written again, whatever bills it seems to have")
live, archive = world()
live.damage = lambda g: g[:-1]
ok(ring(live)[0] is False, "it can't be made whole: the new session waits")
live.damage = lambda g: g
ok(ring(live) == OK and len(live.tabs) == 8 and len(live.worksheet("Bill_Tracker 2025_0").grid) == 400, "and is finished by the next run")
live, archive = world()
live.tabs[0].title = "NY_Bill_Tracker"
C.save(live, "NY", "2025", NOW)
ok(len(live.tabs) == 7, "New York has no site, so it gets no pages' copy")
ok(not C._is_pages_copy("PA", "Bill_Tracker old") and C._is_pages_copy("PA", "Bill_Tracker 2025_0"), "only a real session's name is left out of the archive")

# A finished session taken from an older version of the sheet
live, archive = world()
old = {"Bill_Tracker": [["Bill", "", json.dumps(PRIOR)], ["HB1", None, 3.0], ["HB2", True, 1.5]], "Metrics_History": [["log"]]}
now_on_tab = copy.deepcopy(live.tabs[0].grid)
got = C.save(live, "PA", "2025_0", NOW, (), {t: C.exact(g) for t, g in old.items()})
ok(len(archive.tabs) == 2 and C.read(archive.tabs[1])[1:] == [["HB1", "", 3], ["HB2", True, 1.5]] and C.check(live) == [], f"saved from the old version: {got}")
ok(live.tabs[0].grid == now_on_tab and len(live.worksheet("Bill_Tracker 2025_0").grid) == 3, "the live list is untouched, the pages get the old one")
for bad in (datetime.datetime(2026, 1, 1), "x" * C.XLSX_CELL):
    try:
        C.exact([["a"], [bad]])
        refused = False
    except C.NotSaved:
        refused = True
    ok(refused, "a cell the old version can't give back exactly is refused, never guessed")


class Web:
    """Drive: the list leaves version 126 out this time; asked for by id, it is there."""
    def get(self, url, timeout=None, params=None):
        answer = type("R", (), {"status_code": 200, "text": "File not found"})()
        if url.endswith("/revisions/126"):
            answer.json = lambda: {"exportLinks": {C.XLSX: "https://export"}}
        elif url == "https://export":
            answer.content = b"the file"
        else:
            answer.status_code = 404
        return answer


class OldBook(dict):     # openpyxl's workbook, which only the copy job installs
    sheetnames = ["Bill_Tracker"]

    def __getitem__(self, name):
        return type("Tab", (), {"iter_rows": lambda self, values_only: iter([("Bill", None, "x"), (None, None, None)])})()


sys.modules["openpyxl"] = type("openpyxl", (), {"load_workbook": staticmethod(lambda f, **k: OldBook() if f.read() == b"the file" else None)})
ok(C._version(Web(), "sheet", "126") == {"Bill_Tracker": [["Bill", None, "x"]]}, "a version missing from Google's list still opens by its id")
try:
    C._version(Web(), "sheet", "7")
    refused = ""
except SystemExit as e:
    refused = str(e)
ok("can't be opened (HTTP 404: File not found)" in refused, "one that is gone is refused in Google's own words")
ok(C.session_in([["Bill", "{not json}"]], "session_code") == "" and C.session_in([], "session_code") == "", "no session is named")

live, archive = world()
ok(ring(live, prior={"session_code": "2031_0", "records_written": 3}) == OK and len(archive.tabs) == 1, "a session wrongly read has nothing to save")
ok(ring(live, prior=None) == OK and archive.tabs[1].title.startswith("PA unknown Bill_Tracker"), "an unreadable summary: what is there is saved, named unknown")
live, archive = world()
archive.damage = lambda g: []
try:
    ring(live, prior=None)
    stopped = False
except C.NotSaved:
    stopped = True
ok(stopped, "...or the job stops")
live.tabs[0].grid = [["Bill"]]
ok(ring(live, prior=None) == OK and C.gate(OK, None, "PA", None, "2027_0", 1, TODAY) == OK, "a first run has nothing to save")
# A committee list is saved before a new one can leave one of its committees with nobody
HEAD = ["Chamber", "CommitteeKey", "Committee", "MemberId", "Member"]
FULL = [HEAD, ["House", "k1", "Rules", "1", "A"], ["House", "k1", "Rules", "2", "B"], ["Senate", "k2", "Rules", "3", "C"], ["House", "k3", "Education", "4", "D"]]


def listed(book):
    return [t.title for t in book.tabs if "Committee_Roster" in t.title]


live, archive = world()
members = live.worksheet("Committee_Roster")
members.grid = copy.deepcopy(FULL)
ok(C.keep_members(live, "PA", "Committee_Roster", FULL[:2] + FULL[3:], "2025_0") == "" and not listed(archive), "a member leaves, no committee does: no copy needed")
ok(C.keep_members(live, "PA", "Committee_Roster", FULL[:3] + FULL[4:], "2025_0") == "" and len(listed(archive)) == 1, "one chamber's Rules is gone, the other's is not: saved")
ok(C.read(copies(archive, "Committee_Roster")[0]) == FULL and members.grid == FULL, "whole, and the list itself is left to its job")
ok(C.keep_members(live, "PA", "Committee_Roster", [HEAD], "2025_0") == "" and len(listed(archive)) == 1, "an emptied list, already saved: no second copy")
members.grid = members.grid[:3]
ok(C.keep_members(live, "PA", "Committee_Roster", [HEAD], None) == "" and listed(archive)[-1].startswith("PA unknown Committee_Roster"), "no session known: saved as unknown")
live, archive = world()
live.worksheet("Committee_Roster").grid = copy.deepcopy(FULL)
archive.damage = lambda g: g[:-1]
ok("does not match" in C.keep_members(live, "PA", "Committee_Roster", [HEAD], "2025_0"), "a copy that fails says so, and the caller fails its run")
live.tabs = [t for t in live.tabs if t.title != "Committee_Roster"]
ok(C.keep_members(live, "PA", "Committee_Roster", FULL, "2025_0") == "", "a state's first list has nothing to save")

# A finished Virginia session built again from the state's data (tools/session_archive/rebuild_va.py)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "session_archive"))
import rebuild_va as RV  # noqa: E402
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "goldens", "va_bill_records_20261.json"), encoding="utf-8") as f:
    golden = json.load(f)
laid = RV.grid(golden["sample"] if isinstance(golden["sample"], list) else list(golden["sample"].values()), {"session_code": "20261"})
ok(laid[0].index(json.dumps({"session_code": "20261"})) == 26 and C.session_in(laid, "session_code") == "20261", "laid out as the live tab: the summary at AA1")
good = {"session_code": "20261", "universe_count": 5, "records_written": 5, "history_behind_lis": 0}
ok(RV.problems("20261", "20271", good) == [], "a whole list of a finished session may be saved")
for change, why in (({"records_written": 4}, "a bill is missing"),
                    ({"records_written": 0, "universe_count": 0}, "no bills at all"),
                    ({"session_code": "20271"}, "LIS answered for another session"), ({"history_behind_lis": 3}, "bills lack their latest action"),
                    ({"history_behind_lis": None}, "nobody knows how many do")):
    ok(len(RV.problems("20261", "20271", dict(good, **change))) == 1, f"refused: {why}")
def _classed(n, blank=()): return [{"bill": f"HB{i}", "legislation_class": "" if f"HB{i}" in blank else "Legislation"} for i in range(n)]
ok(RV.class_problems(_classed(1000), set(), "") == [], "every bill has its class")
ok(RV.class_problems(_classed(1000, {"HB7"}), {"HB7"}, "") == [], "one LIS was asked for and does not list: saved as unknown")
ok(RV.class_problems(_classed(1000, {"HB7", "HB8"}), {"HB7"}, "")[0].startswith("1 of 1000 bills lack their class, such as ['HB8']"), "one LIS lists without a class is refused, and named")
ok(len(RV.class_problems(_classed(1000), set(), "group 2: HTTP 503")) == 1 and len(RV.class_problems(_classed(9), None, "")) == 1, "a list not read whole is refused")
gone = {f"HB{i}" for i in range(11)}
ok(len(RV.class_problems(_classed(1000, gone), gone, "")) == 1, "LIS leaving out more than 1% is a broken list, refused")
ok(RV.problems("20271", "20271", dict(good, session_code="20271")) and RV.problems("20261", "", good), "the live session, or an unknown one, is refused")

# A carried bill's closing action is only in the next session's list (LIS, HB9, read 2026-12-30: 5 actions under 20261, 7 under 20271)
import datetime as _dt  # noqa: E402
def _day(text): return _dt.datetime.strptime(text, "%m/%d/%Y").date() if text else None
def _act(day, what): return {"action": what, "date": day, "refid": "", "code": "H"}
OWN = [_act("2/2/2026", "Subcommittee recommends continuing to 2027 (Voice Vote)"), _act("2/6/2026", "Continued to 2027 in Rules (Voice Vote)")]
NEXT = [_act("2/2/2026", "Subcommittee recommends continuing to 2028 (Voice Vote)"), _act("2/6/2026", "Continued to 2027 in Rules (Voice Vote)"),
        _act("7/21/2026", "Continued from last session"), _act("11/17/2026", "Left in Committee Rules")]
LAST, IDS = {"HB9": _dt.date(2026, 11, 17), "HB1": _dt.date(2026, 2, 6), "HB2": _dt.date(2026, 11, 17)}, {"HB9": 98631, "HB1": 1, "HB2": 2}
def _cache(): return {b: {"sig": "s", "events": list(OWN)} for b in LAST}
held = _cache()
told = RV.later_actions(held, LAST, IDS, lambda i: NEXT + [_act("1/20/2027", "Reported from Rules")], _day, 150)
ok([e["action"] for e in held["HB9"]["events"]] == [e["action"] for e in OWN + NEXT[2:]], "the closing action is added once, and nothing from 2027's own work")
ok(held["HB1"]["events"] == OWN and (told["asked"], told["bills_completed"], told["left_to_ask"]) == (2, 2, 0), "a bill already whole is not asked for")
held = _cache()
told = RV.later_actions(held, LAST, IDS, lambda i: NEXT, _day, 1)
ok((told["asked"], told["left_to_ask"]) == (1, 1) and held["HB9"]["events"] == OWN, "the limit holds, and the rest are counted")
def _down(i): raise OSError("LIS is down")
held = _cache()
told = RV.later_actions(held, LAST, IDS, _down, _day, 150)
ok(len(told["failed"]) == 2 and told["bills_completed"] == 0 and held == _cache(), "a failed look-up is counted and changes nothing")
told = RV.later_actions(held, LAST, IDS, lambda i: OWN, _day, 150)
ok(told["bills_completed"] == 0 and held["HB9"]["events"] == OWN, "a next session without the action either leaves the bill behind, so it is refused")

# One run: one build, and no more look-ups than the limit, failures counted too
import tempfile  # noqa: E402
import types  # noqa: E402
def _run(fetched, failed, backlog, breaks=""):
    calls = {"builds": 0, "spare": None}
    def build(http, session, extras):
        calls["builds"] += 1
        if breaks == "at once":
            raise OSError("LIS is down")
        extras["events_cache"] = _cache()
        if breaks == "in the build":
            raise RuntimeError("an empty file")
        return [], {"session_code": session, "universe_count": 3, "records_written": 3, "history_behind_lis": 2, "events_fetched": fetched,
                    "events_fetch_failed": failed, "events_backlog": backlog, "checked_at_utc": ""}
    def ask(bt, http, session, live, cache, cap):
        calls["spare"] = cap
        if breaks == "asking":
            raise OSError("LIS is down")
        return {"bills_completed": 1}
    real, before = (sys.modules.get("bill_tracker"), RV.ask_next_session), dict(os.environ)
    sys.modules["bill_tracker"] = types.SimpleNamespace(get_armored_session=lambda: None, build_bill_records=build,
                                                        get_active_session_info=lambda h: ({"code": "20271"}, True, None))
    RV.ask_next_session = ask
    try:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "e.json")
            with open(path, "w", encoding="utf-8") as kept:
                json.dump([["Bill"], ["HB77"]], kept)
            os.environ.update(SESSION="20261", EVENTS_FILE=path)
            try:
                calls["exit"] = RV.main([])
            except (OSError, RuntimeError):
                calls["exit"] = "failed"
            with open(path, encoding="utf-8") as kept:
                calls["kept"] = [r[0] for r in json.load(kept)[1:]]
    finally:
        RV.ask_next_session = real[1]
        os.environ.clear()
        os.environ.update(before)
        sys.modules.pop("bill_tracker")
        if real[0]:
            sys.modules["bill_tracker"] = real[0]
    return calls
ok(_run(0, 149, 0) == {"builds": 1, "spare": 1, "exit": 1, "kept": ["HB1", "HB2", "HB9"]}, "failed look-ups use up the limit, the list is built once, and is refused while bills are behind")
ok(_run(150, 0, 0)["spare"] is None and _run(10, 0, 5)["spare"] is None, "no look-ups left, or bills still waiting: the next session isn't asked")
for breaks, kept in (("in the build", ["HB1", "HB2", "HB9"]), ("asking", ["HB1", "HB2", "HB9"]), ("at once", ["HB77"])):
    got = _run(10, 0, 0, breaks)
    ok(got["exit"] == "failed" and got["kept"] == kept, f"a run that breaks {breaks} fails, and what was read is kept")

ok(all(isinstance(C._where(s)[0], str) for s in ("VA", "PA", "CA")), "each site's sheet id is found")
print(f"session_copy: {n} checks passed")
