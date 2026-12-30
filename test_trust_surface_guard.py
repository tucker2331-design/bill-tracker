"""Goldens for tools/verification/trust_surface_guard.py — the pure verdict logic, network-free.
Run: python3 test_trust_surface_guard.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools", "verification"))
import trust_surface_guard as T  # noqa: E402

_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


NOW = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
run = lambda h, concl, status="completed": {"created_at": iso(NOW - timedelta(hours=h)), "conclusion": concl,  # noqa: E731
                                             "status": status, "html_url": f"u{h}"}

# cron periods, read from structure
ok(T.cron_period("*/15 * * * *")[1] == "every 15 min", "15-minute cron")
ok(T.cron_period("0 12 * * *")[1] == "daily", "daily cron")
ok(T.cron_period("0 13 * * 1")[1] == "weekly", "weekly cron")
ok(T.cron_period("17 6 1 * *")[1] == "monthly", "monthly cron")
ok(T.cron_period("40 */6 * * *")[1] == "every 6 h", "6-hourly cron")
ok(T.cron_period("bad")[0] is None, "unreadable cron -> None")

day = T.cron_period("0 12 * * *")[0]
# 1. the 2026-10-26 case: a monthly job whose every run failed is NEVER_SUCCEEDED, not "scheduled"
v = T.judge_runs([run(26 * 24, "failure"), run(56 * 24, "failure"), run(87 * 24, "failure")], timedelta(days=31), NOW)
ok(v["state"] == "never_succeeded", f"all-failed history -> never_succeeded ({v['state']})")
# 2. healthy daily job
v = T.judge_runs([run(2, "success"), run(26, "success")], day, NOW)
ok(v["state"] == "ok" and v["fails"] == 0, f"healthy -> ok ({v})")
# 3. two failures after a success -> failing, since = the FIRST failure of the streak
v = T.judge_runs([run(2, "failure"), run(26, "failure"), run(50, "success")], day, NOW)
ok(v["state"] == "failing" and v["fails"] == 2, f"streak of 2 -> failing ({v})")
ok(v["since"] == NOW - timedelta(hours=26), f"since = first failure of the streak ({v['since']})")
# 4. cancelled / skipped runs are not evidence either way
v = T.judge_runs([run(1, "cancelled"), run(2, "success")], day, NOW)
ok(v["state"] == "ok", f"cancelled run ignored ({v['state']})")
# 5. overdue: a daily job whose last run is 5 days old
v = T.judge_runs([run(120, "success"), run(144, "success")], day, NOW)
ok(v["state"] == "overdue", f"5 days without a daily run -> overdue ({v['state']})")
# 6. the GitHub-throttling case: a */15 job that really fires every ~3-4 h is NOT overdue 2.5 h after its run
q = T.cron_period("*/15 * * * *")[0]
v = T.judge_runs([run(2.5, "success"), run(6, "success"), run(9.5, "success"), run(13, "success")], q, NOW)
ok(v["state"] == "ok", f"observed 3.5 h rhythm calibrates the grace ({v['state']})")
# 7. in-progress runs are skipped for the verdict
v = T.judge_runs([run(0.1, None, status="in_progress"), run(3, "success")], day, NOW)
ok(v["state"] == "ok", f"in-progress run skipped ({v['state']})")
# 8. no runs at all
ok(T.judge_runs([], day, NOW)["state"] == "never_run", "no runs -> never_run")

# payload detection by content
ok(T.payload_in_header(["Bill", "Title", '{"universe_count": 3633, "records_written": 3633}']), "payload found")
ok(not T.payload_in_header(["Bill", "Title", "2026-10-27T02:13:15Z"]), "timestamp in U1 -> payload missing (the #238 bug)")
ok(not T.payload_in_header(["Bill", '{"not json']), "brace-shaped non-JSON ignored")

# a failure's start date carries across runs instead of resetting
prior = {"bill_backend_checks": {"State": "failing", "SinceUTC": "2026-10-20T00:00:00Z"}}
rows = T._carry_since([{"check": "bill_backend_checks", "state": "failing", "since": None}], prior)
ok(T._iso(rows[0]["since"]) == "2026-10-20T00:00:00Z", f"since carried ({rows[0]['since']})")
rows = T._carry_since([{"check": "bill_backend_checks", "state": "ok", "since": NOW}], prior)
ok(rows[0]["since"] is None, "an OK check has no since")


# --- bot fold-ins on #247 ---
# Codex: a cancelled/skipped run must not refresh liveness. Daily job, last success 121 h ago, cancelled every 24 h since.
v = T.judge_runs([run(1, "cancelled"), run(25, "cancelled"), run(49, "cancelled"), run(73, "cancelled"),
                  run(97, "cancelled"), run(121, "success")], day, NOW)
ok(v["state"] == "overdue", f"cancellations do not keep a stalled job ok: {v['state']}")
# Codex: a diagnostic dispatch must not close a production failure.
ev = lambda r, e: {**r, "event": e}  # noqa: E731
hist = [ev(run(1, "success"), "workflow_dispatch"), ev(run(3, "failure"), "schedule"), ev(run(27, "success"), "schedule")]
ok(T.judge_runs(T.production_runs(hist, "ny_bill_tracker.yml"), day, NOW)["state"] == "failing",
   "a successful check-config dispatch does not erase a failed scheduled write")
ok(T.judge_runs(T.production_runs(hist, "incident_ledger.yml"), day, NOW)["state"] == "ok",
   "a workflow whose dispatch IS production work may recover by dispatch")
# 2026-12-26 (#209): a fixed job stayed red until its next scheduled run.
main = lambda r, title="": {**r, "head_branch": "main", "display_title": title}  # noqa: E731
fixed = [main(hist[0], "PA · Bills · Update · live write"), hist[1], hist[2]]
tested = [main(hist[0], "PA · Bills · Update · test run"), hist[1], hist[2]]
branch = [{**fixed[0], "head_branch": "claude/x"}, hist[1], hist[2]]
judge = lambda h, **k: T.judge_runs(T.production_runs(h, "pa_bill_tracker.yml", **k), day, NOW)["state"]  # noqa: E731
ok(judge(fixed) == "ok", "a manual live write that worked ends the failure")
ok(judge(tested) == "failing", "a test run does not")
ok(judge(branch) == "failing", "a live write from another branch does not")
ok(judge([main(hist[0]), hist[1], hist[2]], no_inputs=True) == "ok", "a job with no inputs does the same work whoever starts it")
bad = [main(ev(run(1, "failure"), "workflow_run")), ev(run(3, "success"), "schedule")]
ok(judge(bad, no_inputs=True) == "failing", "and its unscheduled failures count too")
ok(T.takes_no_inputs("accuracy_sentinel.yml") and T.takes_no_inputs("completeness_tripwire.yml"), "read from the file: no inputs")
ok(not T.takes_no_inputs("pa_bill_tracker.yml") and not T.takes_no_inputs("ny_bill_tracker.yml"), "read from the file: has a mode")
# 2026-12-28 (#216): the rule above was checked only for jobs that spelled their choices one way, so four others never got
# the name and a good re-run of theirs could not clear a failure. Now every watched job with a choice has to be decided.
OFTEN = {"bill_tracker.yml", "calendar_worker.yml"}   # scheduled runs several times a day clear a failure themselves; and
#                                                      counting the extra ticks would tighten their overdue clock
watched = {fn for s in (None, *T.STATE_SURFACES) for fn, _n, _c, _w in T.scheduled_workflows(state=s)}
for fn in sorted(watched):
    if T.takes_no_inputs(fn) or fn in T.DISPATCH_IS_PRODUCTION or fn in OFTEN:
        continue
    with open(os.path.join(T.ROOT, ".github", "workflows", fn), encoding="utf-8") as fh:
        title = next((ln for ln in fh if ln.startswith("run-name:")), "")
    ok(f"'{T.LIVE_WRITE}'" in title and "'· test run'" in title and "github.event_name == 'schedule'" in title,
       f"{fn} names its live writes, so a good re-run can clear a failure")
rerun = [main(hist[0], "ALL · Bills · Check — outside checks per state · live write"), hist[1], hist[2]]
ok(T.judge_runs(T.production_runs(T.state_job_runs(rerun, "PA", lambda _id: []), "state_checks.yml"), day, NOW)["state"] == "ok",
   "a good re-run of the shared outside check clears its failure")
ok(T.cron_period("23 * * * 1-5") == (T.timedelta(days=3), "weekdays"), "hourly on weekdays is not weekly")
ok(T.cron_period("23 * * * 1-5 | 23 12 * * 0,6")[1] == "daily", "weekdays plus weekends is daily")
ok(T.cron_period("0 1 * * 1 | bad")[0] is None, "one unreadable cron of two is reported")
# Gemini: malformed inputs are reported, never a crash.
ok(T.cron_period(15)[0] is None and T.cron_period(None)[0] is None, "non-string cron -> unreadable, not a crash")
real = {fn for fn, _n, _c, _w in T.scheduled_workflows()}
ok("pa_bill_tracker.yml" not in real, "another state's job is not on Virginia's trust surface")
ok("ny_bill_tracker.yml" not in real, "New York's job is not on Virginia's trust surface (audit #153)")
ok(os.path.exists(os.path.join(T.ROOT, ".github", "workflows", "ny_bill_tracker.yml")), "New York's job itself still exists and runs")
ok("bill_tracker.yml" in real and "calendar_worker.yml" in real, "Virginia's own jobs are still watched")
import types  # noqa: E402
_closed = []
_fake = types.ModuleType("tools.incident_log.log")
_fake.close_incident = lambda cls, det: _closed.append((cls, det))
_fake.record_incident = lambda *a: None
_saved = sys.modules.get("tools.incident_log.log")
sys.modules["tools.incident_log.log"] = _fake
try:
    T.ledger([])
finally:
    if _saved is not None:
        sys.modules["tools.incident_log.log"] = _saved
    else:
        del sys.modules["tools.incident_log.log"]
ok(("unverified", "trust_surface:workflow:ny_bill_tracker.yml") in _closed,
   "an excluded job's stranded incident is retired every run (Codex #256)")
import tempfile  # noqa: E402
d = tempfile.mkdtemp()
open(os.path.join(d, "list.yml"), "w").write("- just\n- a list\n")
open(os.path.join(d, "ok.yml"), "w").write("name: x\non:\n  schedule:\n    - cron: '0 1 * * *'\n")
rows = {fn: (cron, why) for fn, _n, cron, why in T.scheduled_workflows(d)}
ok(rows["list.yml"][0] is None and "not a mapping" in rows["list.yml"][1], f"top-level list reported: {rows}")
ok(rows["ok.yml"] == ("0 1 * * *", ""), f"a normal workflow still parses: {rows}")

ok(T.judge_runs([run(0.05, None, status="in_progress")], timedelta(hours=6), NOW)["state"] == "running",
   "the guard's own first run (in progress, nothing completed) is not a failure")
ok("running" in T.STATES_OK, "running opens no incident")
# 2026-10-29 live false alarm: a brand-new workflow, dispatched once (filtered out), no scheduled run yet.
six = timedelta(hours=6)
ok(T.judge_runs([], six, NOW, born=NOW - timedelta(hours=1))["state"] == "not_yet_due", "new workflow, not yet due")
ok("not_yet_due" in T.STATES_OK, "not_yet_due opens no incident")
ok(T.judge_runs([], six, NOW, born=NOW - timedelta(days=3))["state"] == "never_run", "old workflow that never ran is still never_run")
ok(T.judge_runs([], six, NOW)["state"] == "never_run", "unknown birth -> no allowance (fail-closed)")
# 2026-11-20 (going private, A2): the Health page reads the run strip and the last run from Guard_Status, not from
# GitHub in the browser. Newest first; only completed runs; any trigger; cancelled/skipped are "n", never a pass.
strip = [run(0.2, None, status="in_progress"), run(1, "success"), run(2, "failure"), run(3, "cancelled"),
         run(4, "timed_out"), run(5, "skipped"), run(6, "success")]
ok(T.recent_marks(strip) == "pfnfnp", f"run strip: {T.recent_marks(strip)}")
ok(T.recent_marks([run(h, "success") for h in range(1, 15)]) == "p" * 10, "strip capped at 10")
ok(T.recent_marks([]) == "", "no runs -> empty strip")
ok(T.last_run(strip) == NOW - timedelta(hours=1), "last run = newest completed run that ran")
ok(T.last_run([run(1, "cancelled"), run(2, "skipped")]) is None, "cancelled/skipped runs are not a last run")
ok(T.STATUS_HEADER[:10] == ["CheckedUTC", "Check", "Label", "State", "SinceUTC", "LastSuccessUTC", "FailuresInARow",
                            "ExpectedEvery", "Detail", "URL"], "the first 10 columns never move (older pages read a prefix)")
ok(T.STATUS_HEADER[10:] == ["LastRunUTC", "Recent"], "new columns are appended")

# 2026-12-15 (owner: full Health for every state). Each other state's surface = its own jobs + the shared machinery;
# Virginia's list is unchanged (every scheduled job minus OTHER_STATE_JOBS, which now also holds state_checks.yml).
va = {fn for fn, *_ in T.scheduled_workflows()}
ok("state_checks.yml" not in va, "the other states' outside checks are not on Virginia's surface")
ok({"bill_tracker.yml", "calendar_worker.yml", "trust_surface_guard.yml", "incident_ledger.yml"} <= va,
   "Virginia keeps its own jobs and the shared guard + ledger")
ok(not (va & {"pa_bill_tracker.yml", "ca_bill_tracker.yml", "ny_bill_tracker.yml"}), "no other state's bill job on VA")
ok("forecast_log.yml" not in va, "Pennsylvania's forecast record is not on VA's surface")
for st, own in (("PA", {"pa_bill_tracker.yml", "pa_legislators.yml", "pa_elections.yml"}), ("CA", {"ca_bill_tracker.yml"}), ("NY", {"ny_bill_tracker.yml"})):
    got = {fn for fn, *_ in T.scheduled_workflows(state=st)}
    ok(got == own | {"state_checks.yml", "state_guard.yml", "state_incident_ledger.yml"}, f"{st} surface: {sorted(got)}")
ok("page_check.yml" not in va, "the page check tells Slack itself, and page_watch.yml watches it")
# 2026-12-29: Pennsylvania's member and election jobs sat on Virginia's list, the mistake of audit #153 again. A job's title starts with the state it
# belongs to (tools/workflow_names.py), so the title decides: on that state's list and no other. Watched another way = said here, by name.
WATCHED_ELSEWHERE = {"forecast_log.yml": "forecast_watch.yml tells Slack"}
surfaces = {"VA": va, **{st: {fn for fn, *_ in T.scheduled_workflows(state=st)} for st in T.STATE_SURFACES}}
_wf = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".github", "workflows")
for fn in sorted(os.listdir(_wf)):
    with open(os.path.join(_wf, fn), encoding="utf-8") as fh:
        text = fh.read()
    home = text.split('name: "', 1)[-1].split(" ")[0]
    if home in surfaces and "\n  schedule:\n" in text and fn not in WATCHED_ELSEWHERE:
        on = sorted(st for st, jobs in surfaces.items() if fn in jobs)
        ok(on == [home], f"{fn} is {home}'s job, so it is on {home}'s Health and no other (found on {on})")
# Codex #285: another state's machinery is never on Virginia's surface, and Virginia's own guard/ledger workflows hold
# no other state's step — so no other state's failure can fail a workflow Virginia watches.
ok(not (va & {"state_guard.yml", "state_incident_ledger.yml"}), "the other states' guard + ledger are off VA's surface")
for wf in ("trust_surface_guard.yml", "incident_ledger.yml"):
    txt = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".github", "workflows", wf)).read()
    ok("--state" not in txt, f"{wf} (watched by Virginia) runs no other state's step")
# ...and inside the shared matrix workflows each state judges ONLY its own job.
def _run(i, concl):
    return {"id": i, "status": "completed", "conclusion": concl, "event": "schedule",
            "created_at": iso(NOW - timedelta(hours=6 * i))}
_jobs = {1: [{"name": "guard (PA)", "conclusion": "failure"}, {"name": "guard (CA)", "conclusion": "success"}],
         2: [{"name": "guard (PA)", "conclusion": "success"}, {"name": "guard (CA)", "conclusion": "failure"}]}
_calls = []
def _jobs_of(i):
    _calls.append(i)
    return _jobs.get(i, [])
runs = [_run(1, "failure"), _run(2, "failure"), _run(3, "success")]
ca = T.state_job_runs(runs, "CA", _jobs_of)
pa = T.state_job_runs(runs, "PA", _jobs_of)
ok([r["conclusion"] for r in ca] == ["success", "failure", "success"], f"CA sees its own job -> {ca}")
ok([r["conclusion"] for r in pa] == ["failure", "success", "success"], f"PA sees its own job -> {pa}")
ok(3 not in _calls, "a workflow success needs no lookup (every matrix job succeeded)")
ok(T.state_job_runs([_run(4, "failure")], "NY", _jobs_of)[0]["conclusion"] == "skipped",
   "a run with no job for this state is no evidence either way")
ok(T.judge_runs(ca, timedelta(hours=6), NOW)["state"] == "ok", "PA's failure does not redden CA")
_calls.clear()
many = [_run(i, "failure") for i in range(10, 30)]
T.state_job_runs(many, "CA", _jobs_of)
ok(len(_calls) == T.STATE_JOB_LOOKUPS, f"lookups are capped -> {len(_calls)}")
# Check_Results -> Guard_Status rows: never a silent pass
H = ["CheckedUTC", "Check", "State", "Value", "Limit", "Detail"]
good = [H, [iso(NOW - timedelta(hours=3)), "accuracy", "pass", "0", "0", "fine"],
        [iso(NOW - timedelta(hours=3)), "completeness", "fail", "2", "0", "2 bill missing (e.g. HB1)"],
        [iso(NOW - timedelta(days=3)), "stability", "pass", "0", "0", "fine"]]
cr = {r["check"]: r for r in T.check_rows(good, NOW)}
ok(cr["check:accuracy"]["state"] == "ok", "a fresh pass is ok")
ok(cr["check:completeness"]["state"] == "failing" and "HB1" in cr["check:completeness"]["detail"], "a fail is failing")
ok(cr["check:stability"]["state"] == "overdue", "a pass older than 2 days is overdue (the checker stopped)")
ok(all(r["state"] == "never_run" for r in T.check_rows([], NOW)), "no tab yet -> never_run, not ok")
ok(all(r["state"] == "unknown" for r in T.check_rows([["Wrong", "Header"]], NOW)), "wrong header -> unknown")
ok({r["state"] for r in T.check_rows([H, [iso(NOW), "accuracy", "maybe", "", "", ""]], NOW)} == {"unknown", "never_run"},
   "an unrecognised verdict is unknown; a missing check is never_run")
ok(T.check_rows([H, ["yesterday", "accuracy", "pass", "", "", ""]], NOW)[0]["state"] == "unknown", "unreadable time")
ok(all(r["state"] not in T.STATES_OK for r in T.check_rows([], NOW)), "every no-result state opens an incident")
four = ("accuracy", "completeness", "stability", "liveness")
ok([r["check"] for r in T.check_rows(good, NOW, four)][-1] == "check:liveness", "a state's own check list is judged")
ok(T.check_rows(good, NOW, four)[-1]["state"] == "never_run", "an expected liveness row that is missing -> never_run")
ok(len(T.check_rows(good, NOW)) == 3, "the default list stays the three (NY)")
ok(T.payload_in_header(['{"records_written": 25557}'], "records_written"), "NY's payload key")
ok(not T.payload_in_header(['{"records_written": 25557}']), "VA/PA/CA still need universe_count")
# Every state with a site watches the tabs its legislator pages read (VA through VA_WATCH_TABS, run without --state)
ok("Legislators" in T.VA_WATCH_TABS, "VA watches its Legislators tab")
ok("Committee_Roster" in T.VA_WATCH_TABS, "VA watches its committee roster (2026-12-19), as PA and CA do")
ok(all("Legislators" in c.get("watch_tabs", ()) for c in T.STATE_SURFACES.values() if c.get("site", True)),
   "PA and CA watch their Legislators tabs")
# The live-site probe (site_probe.py, 2026-12-19) runs for every state with a site and never for New York, whose
# rows sit beside the workflow rows; main runs it without sheet credentials (it reads the site as a visitor does).
_saved = (T.check_workflows, T.check_bill_payload, T.check_bill_payload_api, T.check_live_site)
_probed = []
T.check_workflows = lambda now, state=None: []
T.check_bill_payload = lambda now, *a: {"check": "payload", "state": "ok", "detail": ""}
T.check_bill_payload_api = lambda now, *a: {"check": "payload", "state": "ok", "detail": ""}
T.check_live_site = lambda now, st, tab: _probed.append((st, tab)) or []
_env = {k: os.environ.pop(k, None) for k in ("GCP_CREDENTIALS", "NY_SPREADSHEET_ID")}
os.environ["NY_SPREADSHEET_ID"] = "test-ny-sheet"
try:
    for argv in (["--dry"], ["--dry", "--state", "PA"], ["--dry", "--state", "CA"], ["--dry", "--state", "NY"]):
        T.main(argv)
finally:
    T.check_workflows, T.check_bill_payload, T.check_bill_payload_api, T.check_live_site = _saved
    os.environ.pop("NY_SPREADSHEET_ID", None)
    for k, v in _env.items():
        if v is not None:
            os.environ[k] = v
ok(_probed == [("VA", "Bill_Tracker"), ("PA", "Bill_Tracker"), ("CA", "Bill_Tracker")],
   f"the site probe runs for VA, PA and CA, never NY: {_probed}")
# A check that runs inside the guard says when it last passed; Health showed "never" beside a pass (assumptions_audit #214)
_was = {"LastSuccessUTC": "2026-12-01T00:00:00Z"}
_got = T._carry_success([{"check": c, "state": s, "last_success": None} for c, s in (
    ("check:site", "ok"), ("check:shape", "failing"), ("check:new", "failing"), ("workflow:x.yml", "ok"))],
    {"check:shape": _was, "workflow:x.yml": _was}, NOW)
ok([r["last_success"] for r in _got] == [NOW, T._parse_ts(_was["LastSuccessUTC"]), None, None],
   "ok = now; failing keeps its last pass; a first failure has none; a job's own run history is never overwritten")
print(f"ALL {_checks} trust-surface guard tests passed")
