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
OPEN = "session 20271: vote mis-attribution drift 2.00% exceeds 1.00% vs the MinutesBook oracle (60 row(s))"
check("the same session: still open, still judged every week", R.ended_unrepaired(OPEN, "20271"), "")
check("nothing open, or an older row that names no session: untouched",
      (R.ended_unrepaired(None, "20281"), R.ended_unrepaired("vote mis-attribution drift", "20281")), ("", ""))
from tools.incident_log import log as L  # noqa: E402


class Tab:
    def __init__(self):
        self.rows = [L.HEADER, ["2027-02-01T00:00:00Z", "", "accuracy", OPEN, "reconcile_votes"]]

    def get_all_values(self):
        return [list(r) for r in self.rows]

    def update_cell(self, row, col, value):
        self.rows[row - 1][col - 1] = value


tab = Tab()
L._open_tab = lambda create=True: tab
R._end_last_session("20271")
check("the ledger row stays open in its own session", tab.rows[1][1], "")
R._end_last_session("20281")
check("the next session ends it", bool(tab.rows[1][1]), True)
check("...as not repaired, with its first words kept", tab.rows[1][3].startswith(OPEN) and "NOT repaired: session 20271" in tab.rows[1][3], True)
check("...and nothing is left open", L.open_summary("accuracy", "reconcile_votes"), None)
check("no ledger error was counted", R._LEDGER_ERRORS, [])

if FAILURES:
    print(f"\nFAILED {len(FAILURES)}: {FAILURES}")
    sys.exit(1)
print("\nALL PASS")
