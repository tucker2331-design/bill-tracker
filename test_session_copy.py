#!/usr/bin/env python3
"""session_copy.py: a finished session is saved and proved saved before the next one replaces it."""
import copy
import datetime
import itertools
import json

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
ok(len(archive.tabs) == 7 and all(len(copies(archive, t.title)) == 1 for t in live.tabs[:6]) and not copies(archive, "Metrics_History"),
   f"every tab but the logs, a tab nobody listed included: {[t.title for t in archive.tabs]}")
ok(all(C.read(copies(archive, t.title)[0]) == C.read(t) for t in live.tabs[:6]), "row for row")
ok(all(t.locked for t in archive.tabs[1:]) and not archive.tabs[0].locked, "the copies are locked, nothing else is touched")
ok("HOLDS NO ROWS" in lines[3] and "HOLDS NO ROWS" not in lines[0], "an empty list is saved and said to be empty")
ok(all("already saved" in x for x in C.save(live, "PA", "2025_0", NOW + datetime.timedelta(9))) and len(archive.tabs) == 7,
   "a later run copies nothing")
ok(C.check(live) == [], "every copy reads back")

live.tabs[1].grid = [["Date", "Bill"]]                                   # emptied before the rollover (open_anti_patterns #19)
out = C.save(live, "PA", "2025_0", NOW)
ok([len(t.grid) for t in copies(archive, "Sheet1")] == [4, 1] and "changed since" in out[1], "an emptied tab is saved beside the good copy, never over it")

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
            ok(len(archive.tabs) == 7 and all(t.locked for t in archive.tabs[1:]), f"call {at}, {down} lost, after={after}: one locked copy of each tab")
            if not reached:
                break
ok(points > 60, f"the outage was tried at every call ({points})")
live.tabs[0].grid[3][1] = "a new title"
ok("changed since" in C.save(live, "PA", "2025_0", NOW)[0], "a real change is still copied")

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
ok(all(isinstance(C._where(s)[0], str) for s in ("VA", "PA", "CA")), "each site's sheet id is found")
print(f"session_copy: {n} checks passed")
