#!/usr/bin/env python3
"""The vote reconciliation follows Sheet1's own session (open_anti_patterns #20). Offline: pure functions only.

The header is the live VA Sheet1 header read 2026-12-20 (gviz CSV): the calendar worker's session marker sits in V1
and reads 20271 after the rollover. Before this fix the check defaulted to --session 20261, so once 2027 committees
voted every report would have been compared with 2026 minutes and read as mis-attributed."""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "reconciliation"))
import reconcile_votes as R  # noqa: E402

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  {'✓' if ok else '✗'} {label}")
    if not ok:
        print(f"      got: {got!r}  want: {want!r}")
        FAILURES.append(label)


LIVE = ['Date', 'Time', 'SortTime', 'Status', 'Committee', 'Bill', 'Outcome', '', 'Source', 'Origin', 'DiagnosticHint',
        'LegEventRoute', 'RefidClass', 'ScheduleClass', 'TimeClass', 'AgendaURL', 'MeetingURL', '', 'ACTIVE', '0', '',
        '20271', '', '', '', '', '2026-12-19T19:17:32Z']

print("the session marker")
check("V1 is column index 21", R._col_index("V1"), 21)
check("the live header reads 20271", R.sheet_session(LIVE), "20271")
check("a blank marker is None, not a guess", R.sheet_session(LIVE[:21] + [""]), None)
check("a short header is None", R.sheet_session(LIVE[:10]), None)
check("a non-code is None", R.sheet_session(LIVE[:21] + ["2027"]), None)
src = open(os.path.join(ROOT, "calendar_worker.py")).read()
cw = next(n.value.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Assign)
          and any(getattr(t, "id", "") == "SHEET_SESSION_CELL" for t in n.targets))
check("the cell is the one the calendar worker writes", R.SESSION_CELL, cw)

print("choosing the session")
check("the sheet's own session", R.choose_session("20271", ""), ("20271", ""))
check("an explicit matching --session", R.choose_session("20271", "20271"), ("20271", ""))
s, why = R.choose_session("20271", "20261")
check("a mismatched --session is not judged (the old pin)", s, None)
check("and says why", "Sheet1 holds 20271" in why, True)
check("no marker -> None", R.choose_session(None, "")[0], None)

print("the minutes-index floor")
check("zero books while we report meetings is broken", R.books_floor_broken(0, 3), True)
check("a thin index early in session is not", R.books_floor_broken(12, 40), False)
check("under 50 books for 100+ meetings is broken", R.books_floor_broken(30, 120), True)
check("hundreds of books is fine", R.books_floor_broken(600, 900), False)

print("a mismatch still open when its session ends (open_anti_patterns #24)")
from tools.incident_log import log as L  # noqa: E402


class Tab:
    def __init__(self):
        self.rows = [L.HEADER]

    def get_all_values(self):
        return [list(r) for r in self.rows]

    def update_cell(self, row, col, value):
        self.rows[row - 1][col - 1] = value

    def append_row(self, row, **_kw):
        self.rows.append([str(c) for c in row] + [""] * (len(L.HEADER) - len(row)))


tab = Tab()
L._open_tab = lambda create=True: tab
still_open = lambda: [d for _c, d, _s, _i in L.open_incidents(tab.rows[1:])]  # noqa: E731
R._judge_as("20271")
R._ledger("accuracy", "session 20271: drift")
R._judge_as("20281")
R._ledger_close("accuracy")                       # the next session's first good week
check("PLANTED: an unrepaired mismatch outlives its session, and the next session's pass does not close it", still_open(), ["reconcile_votes 20271"])
R._ledger("accuracy", "session 20281: drift")
check("the next session's own mismatch is its own incident", sorted(still_open()), ["reconcile_votes 20271", "reconcile_votes 20281"])
R._ledger_close("accuracy")
R._judge_as("20271")
R._ledger_close("accuracy")
check("each ends when its own session is judged right again", still_open(), [])
check("no ledger error was counted", R._LEDGER_ERRORS, [])

if FAILURES:
    print(f"\nFAILED {len(FAILURES)}: {FAILURES}")
    sys.exit(1)
print("\nALL PASS")
