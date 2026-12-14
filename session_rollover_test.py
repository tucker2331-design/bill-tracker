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
_guard = _src.find("is_backwards(ACTIVE_SESSION, _sheet_session)")
_archive = _src.find("_archive_completed_session(sheet, worksheet, _sheet_session)")
ok(_guard != -1, "run_calendar_update has the backwards-switch backstop (is_backwards on Sheet1!V1)")
ok(_archive != -1, "run_calendar_update still archives on a rollover")
ok(_guard < _archive, "the backwards-switch backstop runs BEFORE the rollover archive")
_after_guard = _src[_guard:_archive]
ok("raise" in _after_guard, "the backstop fails the cycle (raise) instead of continuing to the archive")
# The session choice passes through lis_session (order-independent), not a first-flagged-row loop.
_gas = inspect.getsource(cw.get_active_session_info)
ok("choose_session(" in _gas, "get_active_session_info decides through lis_session.choose_session")
ok("for s in sessions:" not in _gas, "no first-match loop over the session list remains (order-dependent)")

print(f"ALL {_checks} session-rollover tests passed")
