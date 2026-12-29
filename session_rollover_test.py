"""Unit tests for the A-2 session-rollover snapshot verification (confirm-before-advance).

Pure logic only — the grid-dimension check that decides whether an archived snapshot is trustworthy
BEFORE the worker advances the session marker (V1). If this is wrong, the worker could advance past a
partial/failed archive and lose a completed session's data — so it's worth measuring (Standard #7).

Also asserts the two DELIBERATELY-DUPLICATED copies (calendar_worker + tools/session_archive/archive.py,
which the docstrings promise to keep in sync) actually agree. Runnable with plain python3; matches
cadence_test.py / lis_authorization_test.py (standalone, local validation).
"""
import importlib.util
import os

import calendar_worker as cw

# load the standalone tool's module by path to compare its copy of the pure helper
_spec = importlib.util.spec_from_file_location(
    "session_archive_archive",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "session_archive", "archive.py"))
_arch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_arch)

_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


# Both copies: identical dims pass; any shrink flags; ints are coerced (Sheets metadata can arrive as str).
for name, fn in [("worker", cw._snapshot_dim_mismatch), ("archive.py", _arch._snapshot_dim_mismatch)]:
    ok(fn(1000, 10, 1000, 10) == "", f"{name}: identical dims -> no mismatch")
    ok(fn(1000, 10, 999, 10) != "", f"{name}: fewer archived ROWS -> mismatch flagged (partial snapshot)")
    ok(fn(1000, 10, 1000, 9) != "", f"{name}: fewer archived COLS -> mismatch flagged")
    ok(fn(1000, 10, 1001, 10) != "", f"{name}: MORE archived rows -> still a mismatch (unexpected)")
    ok(fn("1000", "10", 1000, 10) == "", f"{name}: string dims coerced to int, equal -> no mismatch")
    ok("999" in fn(1000, 10, 999, 10), f"{name}: the description names the archived row count")

# The two copies must AGREE on every case (they're kept in sync on purpose).
for args in [(5, 5, 5, 5), (5, 5, 4, 5), (5, 5, 5, 4), (0, 0, 0, 0), (10, 26, 10, 27), (232000, 11, 231999, 11)]:
    # Compare the EXACT strings, not just truthiness — so diagnostic-text drift between the two copies is
    # caught too, not only a verdict flip (CodeRabbit #202).
    worker_msg = cw._snapshot_dim_mismatch(*args)
    archive_msg = _arch._snapshot_dim_mismatch(*args)
    ok(worker_msg == archive_msg,
       f"worker vs archive.py disagree on dims {args} — worker={worker_msg!r}, archive.py={archive_msg!r}")

# Audit #163: the backwards-switch backstop must run BEFORE the archive in run_calendar_update, or a cycle that
# lands on an older session (failed early V1 read, offline fallback) archives Sheet1 under the wrong name first.
import inspect
_src = inspect.getsource(cw.run_calendar_update)
_guard = _src.find("is_backwards(ACTIVE_SESSION, _sheet_session, ")
_archive = _src.find("_archive_completed_session(sheet, worksheet, _sheet_session)")
ok(_guard != -1, "run_calendar_update has the backwards-switch backstop (is_backwards on Sheet1!V1)")
ok(_archive != -1, "run_calendar_update still archives on a rollover")
ok(_guard < _archive, "the backwards-switch backstop runs BEFORE the rollover archive")
_after_guard = _src[_guard:_archive]
ok("raise" in _after_guard, "the backstop fails the cycle (raise) instead of continuing to the archive")
# The session choice passes through lis_session (order-independent), not a first-flagged-row loop.
_gas = inspect.getsource(cw.get_active_session_info)
ok("follow_session(" in _gas and "choose_session(" in inspect.getsource(cw.follow_session),
   "get_active_session_info decides through lis_session.choose_session")
ok("for s in sessions:" not in _gas, "no first-match loop over the session list remains (order-dependent)")

# ── Archive quality gate (open_anti_patterns #19) ─────────────────────────────────────────────────────────────────
# Rows are built from cases test_classify_action.py locks: ("Some new action","","","") is unconfirmed,
# ("Scheduled hearing","","","MEETING_EVENT") is a meeting. A SYSTEM row and a blank padding row never count.
U = ("Some new action", "", "", "", "HISTORY")
M = ("Scheduled hearing", "", "", "MEETING_EVENT", "HISTORY")
S = ("System Status", "", "", "", "SYSTEM")
B = ("", "", "", "", "")


def cols_of(rows):
    return [list(c) for c in zip(*rows)] if rows else [[], [], [], [], []]


ok(cw._unconfirmed_from_columns(cols_of([U, M, M, S, B])) == (1, 3), "1 unconfirmed of 3 data rows (SYSTEM, blank skipped)")
ragged = cols_of([U, M, M])
ragged[4] = ragged[4][:1]   # Sheets drops trailing blanks: Source shorter than the rest
ok(cw._unconfirmed_from_columns(ragged) == (1, 3), "ragged columns are padded, not truncated by zip")
ok(cw._unconfirmed_from_columns([[], [], [], [], []]) == (0, 0), "an empty tab is (0, 0)")
ok(cw._unconfirmed_from_columns([[None], [None], [None], [None], [None]]) == (0, 0), "an all-None row is padding, not data (Gemini #295)")

D = cw._archive_replace_decision
ok(D((5419, 37000), (5, 37000))[0] is False, "Dec 15 case: mid-refill sheet (5,419) never replaces the Dec 9 copy (5)")
ok(D((5, 37000), (5419, 37000))[0] is True, "the reverse (a repaired sheet) does replace")
ok(D((5, 37000), (5, 37000))[0] is True, "equal quality replaces (an idempotent retry)")
ok(D((12, 50000), (10, 37000))[0] is True, "a RATE, not a count: 12 of 50,000 (0.024%) beats 10 of 37,000 (0.027%)")
ok(D((12, 40000), (10, 37000))[0] is False, "...while 12 of 40,000 (0.030%) is worse — the rate decides, not the size")
ok(D((11, 37000), (10, 37000))[0] is False, "a worse rate at the same size keeps the old copy")
ok(D((0, 36000), (5, 37000))[0] is False, "fewer rows never replaces, even with a better rate")
ok(D((5, 37000), None)[0] is True, "no measurable existing copy: replace (the normal first archive)")
ok(D(None, (5, 37000))[0] is False, "an unmeasurable live sheet never replaces a measurable copy")
ok(D((0, 0), (0, 0))[0] is True and D((3, 10), (0, 0))[0] is True, "zero rows: no division, no crash")
ok("5,419 of 37,000" in D((5419, 37000), (5, 37000))[1], "the reason names both counts")


class _WS:
    """A fake gspread Worksheet: one header row + data rows, row/col counts, an id."""
    def __init__(self, title, rows, wid):
        self.title, self.id = title, wid
        self.header = ["Date", "Committee", "Outcome", "LegEventRoute", "RefidClass", "ScheduleClass", "Source"]
        self.rows = [("2026-01-14", "H Rules") + r for r in rows]
        self.row_count, self.col_count = len(self.rows) + 1, len(self.header)

    def row_values(self, i):
        return list(self.header) if i == 1 else list(self.rows[i - 2])

    def batch_get(self, ranges):
        out = []
        for rng in ranges:
            j = ord(rng[0]) - ord("A")
            out.append([[r[j]] if r[j] != "" else [] for r in self.rows])
        return out

    def copy_to(self, _book_id):
        return {"sheetId": 999}


class _Book:
    def __init__(self, tabs, source):
        self.tabs, self.source, self.requests = {t.title: t for t in tabs}, source, []

    def worksheet(self, name):
        if name not in self.tabs:
            raise cw.gspread.exceptions.WorksheetNotFound(name)
        return self.tabs[name]

    def worksheets(self):
        return list(self.tabs.values())

    def batch_update(self, body):   # apply delete-then-rename like Sheets does
        self.requests.append(body["requests"])
        for req in body["requests"]:
            if "deleteSheet" in req:
                self.tabs = {k: v for k, v in self.tabs.items() if v.id != req["deleteSheet"]["sheetId"]}
            else:
                new = _WS(req["updateSheetProperties"]["properties"]["title"], [], 999)
                new.rows, new.row_count, new.col_count = self.source.rows, self.source.row_count, self.source.col_count
                self.tabs[new.title] = new


class _Sheet:
    def __init__(self, book):
        self.client = type("C", (), {"open_by_key": staticmethod(lambda key: book)})()


good_rows = [M] * 37 + [U] * 1      # Dec 9 shape: almost everything confirmed
worse_rows = [M] * 20 + [U] * 18    # Dec 14 shape: same size, mid-refill
live = _WS("Sheet1", worse_rows, 1)
book = _Book([_WS("Session_20261", good_rows, 7)], live)
target, rows, _cap, kept = cw._archive_completed_session(_Sheet(book), live, "20261")
ok(target.startswith("Session_20261_") and len(target) == len("Session_20261_") + 8,
   f"a worse live sheet goes BESIDE as Session_20261_<YYYYMMDD> (got {target!r})")
ok("Session_20261" in book.tabs and book.tabs["Session_20261"].id == 7, "the better existing copy is untouched")
ok(kept and "18 of 38" in kept and "1 of 38" in kept, f"kept_note names both rates for the alert: {kept!r}")
ok(all("deleteSheet" not in r for reqs in book.requests for r in reqs), "nothing was deleted")

live2 = _WS("Sheet1", good_rows, 1)
book2 = _Book([_WS("Session_20261", worse_rows, 7)], live2)
target2, _r2, _c2, kept2 = cw._archive_completed_session(_Sheet(book2), live2, "20261")
ok(target2 == "Session_20261" and kept2 == "", "a better live sheet replaces the canonical copy, no alert")
ok(any("deleteSheet" in r and r["deleteSheet"]["sheetId"] == 7 for reqs in book2.requests for r in reqs),
   "...by deleting the old tab and renaming the copy (the original mechanism)")

class _Unreadable(_WS):
    def batch_get(self, ranges):
        raise cw.gspread.exceptions.GSpreadException("quota")   # a Sheets I/O failure


book4 = _Book([_Unreadable("Session_20261", good_rows, 7)], live2)
target4, _r4, _c4, kept4 = cw._archive_completed_session(_Sheet(book4), live2, "20261")
ok(target4.startswith("Session_20261_") and "could not be read" in kept4 and book4.tabs["Session_20261"].id == 7,
   "a copy the gate cannot read is never destroyed: the live sheet goes beside it, with the reason")

book3 = _Book([], live)
target3, _r3, _c3, kept3 = cw._archive_completed_session(_Sheet(book3), live, "20271")
ok(target3 == "Session_20271" and kept3 == "", "first archive of a session: no gate, canonical name")

print(f"ALL {_checks} session-rollover tests passed")
