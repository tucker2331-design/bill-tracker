#!/usr/bin/env python3
"""Evidence-aware ratio goldens (audit #172) — pins tools/verification/evidence.py and forbids the raw form.

WHY THIS FILE EXISTS
On 2026-12-15 Virginia rolled over to the 2027 session. The calendar held 0 history rows (the new HISTORY.CSV
carried only the 2026 history of carried-over bills, all dated before the session window), so the accuracy
sentinel's router check computed `routed / routable if routable else 0.0`, printed "0.0% — CRITICAL: possible
LIS schema break", and held the days-clean incident open with every published value correct. The weekly vote
reconciliation had the mirror image: 0 checkable reports read as 0% drift, a PASS that closes a real incident.

Both are one flaw: a missing denominator collapsed into a number that is also a legitimate answer. These tests
pin the three-state verdict, the derived sample size, the history-window proof the sentinel uses to accept
"too few to judge", and a lint that fails CI if any Python file adds a new `x / y if y else 0` site.

    python3 test_evidence.py
"""
import ast
import os
import pathlib
import sys
import warnings

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools" / "verification"))
sys.path.insert(0, str(ROOT))

from evidence import BREACH, INSUFFICIENT, PASS, judge, min_sample  # noqa: E402
import accuracy_sentinel as sentinel  # noqa: E402

FAILURES = []
_checks = 0


def ok(cond, label):
    global _checks
    _checks += 1
    print(f"  {'✅' if cond else '❌'} {label}")
    if not cond:
        FAILURES.append(label)


print("1. Three states, never a fake number")
r = judge(0, 0, limit=0.70, healthy_rate=0.896)
ok(r.verdict == INSUFFICIENT and r.value is None, "0 of 0 is INSUFFICIENT with no value (was: 0.0% FAIL)")
ok("not enough to judge" in r.describe(), f"describe() says so in words: {r.describe()!r}")
ok(judge(3, 3, limit=0.70, healthy_rate=0.896).verdict == INSUFFICIENT,
   "3 of 3 is still too few — a perfect tiny sample is not evidence of health")
ok(judge(0, 20, limit=0.70, healthy_rate=0.896).verdict == BREACH,
   "0 of 20 is a BREACH below the sample size: a healthy 89.6% router does that with p≈1e-20")
ok(judge(90, 100, limit=0.70, healthy_rate=0.896).verdict == PASS, "90 of 100 passes")
ok(judge(60, 100, limit=0.70, healthy_rate=0.896).verdict == BREACH, "60 of 100 breaches")

print("2. Lower-is-better (vote drift)")
d = judge(0, 0, limit=0.01, healthy_rate=0.0033, higher_is_better=False)
ok(d.verdict == INSUFFICIENT, "0 checkable reports is NOT JUDGED (was: 0.00% drift PASS that closed incidents)")
ok(judge(11, 3320, limit=0.01, healthy_rate=0.0033, higher_is_better=False).verdict == PASS,
   "the measured healthy run (11 of 3,320) passes")
ok(judge(60, 3320, limit=0.01, healthy_rate=0.0033, higher_is_better=False).verdict == BREACH,
   "60 of 3,320 (1.8%) breaches")
ok(judge(40, 100, limit=0.01, healthy_rate=0.0033, higher_is_better=False).verdict == BREACH,
   "40 of 100 is a breach even below the sample size (extreme result)")

print("3. The sample size is derived, not typed in")
n = min_sample(0.896, 0.70)
ok(20 <= n <= 60, f"router: {n} rows needed at 89.6% healthy vs a 70% floor")
ok(min_sample(0.0033, 0.01, higher_is_better=False) <= 3320,
   "drift: the measured healthy run is big enough to judge")
try:
    min_sample(0.60, 0.70)
    ok(False, "a healthy rate already below the limit must raise (the limit is wrong, pre-push #14)")
except ValueError:
    ok(True, "a healthy rate already below the limit raises (the limit is wrong, pre-push #14)")
for bad in ((-1, 5), (6, 5), (1.5, 3)):
    try:
        judge(*bad, limit=0.7, healthy_rate=0.9)
        ok(False, f"judge{bad} must reject impossible counts")
    except (ValueError, TypeError):
        ok(True, f"judge{bad} rejects impossible counts")

print("4. The sentinel accepts 'too few to judge' only with proof the source is that small")
good = {"history_window_counted": True, "history_rows_file": 3812, "history_rows_before_window": 3812,
        "history_rows_after_window": 0, "history_rows_undated": 0, "history_rows_in_window": 0, "total_processed": 0,
        "history_newest_date": "2026-03-14"}
acc, why, in_win = sentinel.history_accounted(good)
ok(acc and in_win == 0, f"every row dated before the window, counted: accepted, 0 in window ({why})")
ok(not sentinel.history_accounted(None)[0], "no worker metrics: rejected")
ok(not sentinel.history_accounted({**good, "history_window_counted": False})[0],
   "a cycle that never reached the window filter: rejected (0/0/0 is not an empty file)")
ok(not sentinel.history_accounted({k: v for k, v in good.items() if k != "history_rows_in_window"})[0],
   "a missing counter: rejected")
ok(not sentinel.history_accounted({**good, "history_rows_before_window": 3000})[0],
   "812 rows that left for no counted reason: rejected")
ok(not sentinel.history_accounted({**good, "history_rows_file": 3815, "history_rows_undated": 3})[0],
   "rows with an unreadable date: rejected even when they add up")
incr = {**good, "history_rows_before_window": 812, "history_rows_in_window": 3000, "total_processed": 40}
acc, why, in_win = sentinel.history_accounted(incr)
ok(acc and in_win == 3000, "incremental cycle (40 processed, 3,000 in window reused from cache): the sum still "
   "holds, because it counts the filter's output, not the STM's workload (Codex #304)")
ok(in_win >= min_sample(0.896, 0.70), "…and 3,000 in-window rows are NOT 'a small source': a tiny router "
   "denominator beside them would fail")

print("4b. No overflow at any limit a workflow input can pass (Codex + Gemini #304)")
for pct in (0.5, 1.0, 2.0, 5.0):
    try:
        n = min_sample(0.0033, pct / 100, higher_is_better=False)
        ok(True, f"drift limit {pct}% -> needs {n:,} checkable reports")
    except (OverflowError, ValueError) as e:
        ok(False, f"drift limit {pct}% -> {type(e).__name__}: {e}")
r = judge(11, 3320, limit=0.005, healthy_rate=0.0033, higher_is_better=False)
ok(r.verdict == INSUFFICIENT and r.needed > 3320,
   f"at 0.5% the season's 3,320 reports cannot separate healthy 0.33% from a breach: {r.describe()}")
ok(judge(2000, 5000, limit=0.70, healthy_rate=0.896).verdict == BREACH, "large samples judge without overflow")

print("5. Lint: no new raw guarded ratio anywhere in the Python tree")
# Every site below was reviewed on 2026-12-17: each is a DISPLAYED or published telemetry value, or a ratio
# already gated by a volume floor — none decides pass/fail on its own. The count is pinned so a NEW site fails
# here and has to be written with evidence.judge (or added to this list with a reason, in review).
ALLOWED = {
    "bill_tracker.py": (5, "published Health telemetry rates; none gates (outcome mismatch is deliberately not an alarm)"),
    "calendar_worker.py": (2, "_vote_ratio only fires with >=5,000 history rows; derived% is a log line"),
    "pages/ray2.py": (5, "X-Ray display percentages"),
    "calendar_xray.py": (5, "diff-identical backup of pages/ray2.py"),
    "tools/c7_1a_audit/trust_math.py": (1, "offline audit report value"),
    "tools/cell_count_audit/audit.py": (5, "printed cell-usage percentages"),
    "tools/legevent_sizing/sizing_audit.py": (1, "printed sizing estimate"),
    "tools/session_archive/restore_revision.py": (1, "printed probe line"),
}
SKIP_DIRS = {"node_modules", ".git", "dist", "dist-pa", "dist-ca", "__pycache__", ".venv", "venv"}
# tools/calibration: one-off analysis scripts, run by hand, never by a workflow or the workers.
SKIP_PREFIXES = ("tools/calibration/",)


def raw_ratio_sites(src, filename):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)   # other files' escape-sequence warnings are not ours
            tree = ast.parse(src, filename=filename)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.IfExp) and isinstance(node.orelse, ast.Constant)
                and isinstance(node.orelse.value, (int, float)) and not isinstance(node.orelse.value, bool)
                and any(isinstance(m, ast.BinOp) and isinstance(m.op, ast.Div) for m in ast.walk(node.body))):
            out.append(node.lineno)
    return out


found = {}
for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    for fn in filenames:
        if not fn.endswith(".py"):
            continue
        rel = os.path.relpath(os.path.join(dirpath, fn), ROOT).replace(os.sep, "/")
        if rel.startswith(SKIP_PREFIXES) or rel == "test_evidence.py":
            continue
        sites = raw_ratio_sites(pathlib.Path(dirpath, fn).read_text(encoding="utf-8", errors="replace"), rel)
        if sites:
            found[rel] = sites
ok(len(found) > 0, "the tree walk reached the repo (it finds the reviewed sites)")
for rel, sites in sorted(found.items()):
    allowed, reason = ALLOWED.get(rel, (0, ""))
    ok(len(sites) <= allowed,
       f"{rel}: {len(sites)} raw ratio site(s) (allowed {allowed}{': ' + reason if reason else ''}) at lines "
       f"{sites}{'' if len(sites) <= allowed else ' — write it with evidence.judge so nothing-to-judge cannot read as 0'}")
probe = "rate = (bad / total) if total else 0.0\n"
ok(raw_ratio_sites(probe, "probe.py") == [1], "the lint catches the exact form that caused #172")
ok(raw_ratio_sites("x = a / b\n", "probe.py") == [], "a plain division is not flagged")
stale = sorted(set(ALLOWED) - set(found))
ok(not stale, f"no stale allowlist entries {stale} (remove them so the allowance cannot be reused)")

print()
if FAILURES:
    print(f"❌ {len(FAILURES)} failure(s):")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
print(f"ALL {_checks} evidence tests passed")
