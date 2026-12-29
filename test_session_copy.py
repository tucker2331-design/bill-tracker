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
    def __init__(self, book, title, grid, ident):
        self.spreadsheet, self.title, self.grid, self.id = book, title, grid, ident
        self.row_count, self.col_count, self.locked = len(grid) + 50, 27, False

    def get_values(self, value_render_option=None):
        return copy.deepcopy(self.grid)

    get_all_values = get_values

    def col_values(self, _n):
        return [r[0] if r else "" for r in self.grid]

    def update(self, values, range_name):
        self.grid = copy.deepcopy(values)

    def append_row(self, row, value_input_option=None):
        self.grid.append(list(row))

    def copy_to(self, key):
        dest = self.spreadsheet.world[key]
        new = dest.add(f"Copy of {self.title}", dest.damage(copy.deepcopy(self.grid)))
        self.spreadsheet.after_copy()
        return {"sheetId": new.id}


class Book:
    def __init__(self, world, key):
        self.world, self.id, self.tabs, self.client = world, key, [], self
        self.damage, self.after_copy = (lambda g: g), (lambda: None)
        world[key] = self

    def open_by_key(self, key):
        return self.world[key]

    def add(self, title, grid):
        t = Tab(self, title, grid, next(IDS))
        self.tabs.append(t)
        return t

    def add_worksheet(self, title, rows, cols):
        return self.add(title, [])

    def worksheets(self):
        return list(self.tabs)

    def worksheet(self, title):
        for t in self.tabs:
            if t.title == title:
                return t
        raise gspread.exceptions.WorksheetNotFound(title)

    def get_worksheet_by_id(self, ident):
        return next(t for t in self.tabs if t.id == ident)

    def batch_update(self, body):
        for r in body["requests"]:
            if "deleteSheet" in r:
                self.tabs = [t for t in self.tabs if t.id != r["deleteSheet"]["sheetId"]]
            elif "updateSheetProperties" in r:
                p = r["updateSheetProperties"]["properties"]
                self.get_worksheet_by_id(p["sheetId"]).title = p["title"]
            else:
                self.get_worksheet_by_id(r["addProtectedRange"]["protectedRange"]["range"]["sheetId"]).locked = True


def world():
    w = {}
    live, archive, ops = Book(w, "live"), Book(w, C.ARCHIVE_ID), Book(w, C.OPS_ID)
    live.add("Bill_Tracker", [["Bill", "Title"]] + [[f"HB{i}", f"title {i}", "", i] for i in range(1, 400)])
    live.add("Sheet1", [["Date", "Bill"], ["2026-11-10", "HB1"], [], ["2026-11-12", "HB2", ""]])
    live.add("A_New_Tab", [["x"], [True], [1.5]])
    live.add("Committee_Roster", [["Chamber", "Member"]])
    live.add("Metrics_History", [["log"], ["row"]])
    archive.add("Session_20261", [["Virginia"]])
    return live, archive, ops


PRIOR = {"session_code": "2025_0", "records_written": 399}


def ring(live, prior=PRIOR, session="2027_0", today=TODAY, verdict=OK):
    return C.gate(verdict, live.tabs[0], "PA", prior, session, 12, today)


live, archive, ops = world()
lines = C.save(live, "PA", "2025_0", NOW)
names = [t.title for t in archive.tabs]
ok(names == ["Session_20261", "PA 2025_0 Bill_Tracker 20270105", "PA 2025_0 Sheet1 20270105", "PA 2025_0 A_New_Tab 20270105",
             "PA 2025_0 Committee_Roster 20270105"], f"every tab but the logs, a tab nobody listed included: {names}")
ok(all(C.read(archive.worksheet(f"PA 2025_0 {t.title} 20270105")) == C.read(t) for t in live.tabs[:4]), "row for row")
ok(all(t.locked for t in archive.tabs[1:]) and not archive.tabs[0].locked, "the copies are locked, nothing else is touched")
ok("HOLDS NO ROWS" in lines[3] and "HOLDS NO ROWS" not in lines[0], "an empty list is saved and said to be empty")
ok([r["Tab"] for r in C.listed(ops.tabs[0].grid)] == ["Bill_Tracker", "Sheet1", "A_New_Tab", "Committee_Roster"], "each is listed")
ok(all("already saved" in x for x in C.save(live, "PA", "2025_0", NOW)) and len(archive.tabs) == 5, "a second run copies nothing")
ok(C.check(live) == [], "every listed copy reads back")

live.tabs[1].grid = [["Date", "Bill"]]                                   # emptied before the rollover (open_anti_patterns #19)
C.save(live, "PA", "2025_0", NOW)
ok(len(archive.worksheet("PA 2025_0 Sheet1 20270105").grid) == 4 and archive.worksheet("PA 2025_0 Sheet1 20270105 2").grid == [["Date", "Bill"]],
   "an emptied tab is saved beside the good copy, never over it")

archive.worksheet("PA 2025_0 Bill_Tracker 20270105").grid[7][1] = "changed"
ok(len(C.check(live)) == 1, "a copy changed afterwards is named")
out = C.save(live, "PA", "2025_0", NOW)
ok("missing or changed" in out[0] and C.read(archive.worksheet("PA 2025_0 Bill_Tracker 20270105 2")) == C.read(live.tabs[0])
   and C.check(live) == [], "and made again")
archive.tabs = [t for t in archive.tabs if "Bill_Tracker" not in t.title]
ok(C.check(live) != [] and "missing or changed" in C.save(live, "PA", "2025_0", NOW)[0], "so is a missing one")

live, archive, ops = world()
ok(ring(live) == OK and len(archive.tabs) == 5, "the new session goes ahead once the old one is saved")
ok(ring(live, session="2025_0") == OK and ring(live, prior=None, verdict=(False, "x", {}))[0] is False, "same session, or already refused: untouched")
for what, harm in (("half the rows", lambda g: g[:len(g) // 2]), ("one wrong cell", lambda g: g[:-1] + [["HB0"]]), ("nothing", lambda g: [])):
    live, archive, ops = world()
    archive.damage = harm
    good, why, held = ring(live)
    ok(not good and "could not be saved first" in why and held["kind"] == C.HELD and held["runs"] == 1, f"{what} arrived: refused, {why}")
    ok(len(archive.tabs) == 1 and len(ops.tabs[0].grid) == 1, f"{what}: no failed copy is left or listed as good")
    ok(ring(live, prior=dict(PRIOR, publish_held=held))[2]["runs"] == 2, "each refused run is counted")
live, archive, ops = world()
archive.worksheets = lambda: (_ for _ in ()).throw(gspread.exceptions.GSpreadException("no such workbook"))
ok(ring(live)[0] is False, "no archive to reach: refused")
live, archive, ops = world()
archive.worksheets = lambda: 1 / 0
try:
    stopped = ring(live) and False
except ZeroDivisionError:
    stopped = True
ok(stopped, "a fault of our own is never called a Google failure: the job stops, before it replaces anything")
live, archive, ops = world()
archive.tabs[0].row_count = 370_000
ok("no room" in ring(live)[1], "a full archive: refused before anything is copied")
live, archive, ops = world()
ops.add(C.LIST_TAB, [["State", "Session", "Something else"], ["PA", "2025_0", "x"]])
ok("lost its column" in ring(live)[1], "a list that lost a column is never guessed at")
live, archive, ops = world()
ops.add(C.LIST_TAB, [])
ok("no header" in ring(live)[1] and len(archive.tabs) == 1, "a wiped list: refused before anything is copied")

# Google fails at every single call in turn, then comes back: one good copy of each tab, all listed, nothing left lying about
class Outage(OSError):
    pass


CALLS = {Tab: ("get_values", "copy_to", "append_row"), Book: ("batch_update", "get_worksheet_by_id", "worksheets")}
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
    for down in (1, 2, 5):                        # one lost call, or a stretch of them (the clean-up fails as well)
        at = 0
        while True:
            at += 1
            live, archive, ops = world()
            live.tabs[0].grid[0].append(json.dumps(PRIOR))
            count.update(left=at, down=down)
            for (cls, name), fn in real.items():
                setattr(cls, name, failing(fn, after))
            Tab.get_all_values = Tab.get_values
            good, why, held = ring(live)
            for (cls, name), fn in real.items():
                setattr(cls, name, fn)
            Tab.get_all_values = Tab.get_values
            prior = PRIOR if good else dict(PRIOR, publish_held=held)
            live.tabs[0].grid[0] = ["Bill", "Title", json.dumps(prior)]     # the job stamps its refusal on the bill tab between runs
            reached = count["left"] <= 0
            points += reached
            ok(ring(live, prior=prior) == OK and C.check(live) == [], f"call {at}, {down} lost: the next run saves everything")
            extra = [t.title for t in archive.tabs[1:] if t.title not in {r["CopyTab"] for r in C.listed(ops.tabs[0].grid)}]
            ok(len(archive.tabs) == 5 and not extra, f"call {at}, {down} lost, after={after}: {extra}")
            if not reached:
                break
# The copy was made and the list could not be written; the archive now has no room for a second one
live, archive, ops = world()
Tab.append_row = failing(real[(Tab, "append_row")], False)
count.update(left=1, down=1)
ok(ring(live)[0] is False and len(archive.tabs) == 2, "the first tab is copied but not listed")
Tab.append_row = real[(Tab, "append_row")]
live.tabs = live.tabs[:1]
used = sum(t.row_count * t.col_count for t in archive.tabs[1:])
archive.tabs[0].row_count = (10_000_000 - 250_000 - used) // 27
ok(ring(live) == OK and len(archive.tabs) == 2 and C.check(live) == [], "the copy that is there is used; no room is asked for")
ok(points > 100, f"the outage was tried at every call ({points})")

# As the job runs it: each refusal is stamped on the bill tab's summary, and the next run must still know that tab is saved
live, archive, ops = world()
prior, tab = dict(PRIOR), live.tabs[0]
tab.grid[0] += [""] * 24 + [json.dumps(prior)]
archive.damage = lambda g: g[:-1] if g[0][0] == "Date" else g            # the second tab never arrives whole
for run in range(1, 6):
    good, why, held = ring(live, prior=prior)
    ok(not good and held["runs"] == run and len(archive.tabs) == 2, f"run {run}: refused, and the bill tab is copied once, not again")
    prior = dict(prior, publish_held=held, publish_held_runs=run)
    tab.grid[0][-1] = json.dumps(prior)
archive.damage = lambda g: g
ok(ring(live, prior=prior) == OK and len(archive.tabs) == 5, "once the cause is gone the next run finishes the rest")
tab.grid[3][1] = "a new title"
ok("changed since" in C.save(live, "PA", "2025_0", NOW)[0], "a real change is still copied")

live, archive, ops = world()
moved = [*C.LIST_HEADER[::-1], "Note"]
ops.add(C.LIST_TAB, [moved])
ok(ring(live) == OK and C.check(live) == [] and C.listed(ops.tabs[0].grid)[0]["Tab"] == "Bill_Tracker" and "already saved" in C.save(live, "PA", "2025_0", NOW)[0],
   "columns someone moved are followed when writing too")

live, archive, ops = world()
live.after_copy = lambda: live.tabs[0].grid.append(["HB900", "filed while copying"])
ok(ring(live) == OK, "a bill filed while the copy is made does not fail it: the copy equals the tab just before")
live, archive, ops = world()
ok(ring(live, prior={"session_code": "2031_0", "records_written": 3}) == OK and len(archive.tabs) == 1, "a session wrongly read has nothing to save")
ok(ring(live, prior=None) == OK and archive.tabs[1].title.startswith("PA unknown Bill_Tracker"), "an unreadable summary: what is there is saved, named unknown")
live, archive, ops = world()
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
