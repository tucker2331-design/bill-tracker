#!/usr/bin/env python3
"""Trust-surface guard — the watcher of the watchers (2026-10-26, owner: "clear to add all").

WHY THIS EXISTS. On 2026-10-26 the Health tab showed the days-clean counter as unknown and five checks as
"unconfirmed", and neither had been visible as a problem for months:
  * the incident-ledger workflow had FAILED on every run since it was created (Aug, Sep, Oct) — but the Health
    tab only listed four guards, so a guard that never once succeeded was invisible (assumptions_audit #141);
  * the bill backend had stopped delivering its check results to the live sheet on 2026-07-30 (PR #238) — the
    page said "unconfirmed" five times for one cause, and the LEDGER recorded nothing, because only three guards
    could write to it. The page and the ledger disagreed (docs/architecture/incident_counter.md: "one truth
    pipeline: checks -> verdicts -> (display AND ledger)").

WHAT IT DOES. One pass, two outputs that come from the SAME verdicts:
  1. For EVERY scheduled workflow in .github/workflows (found structurally from each file's own `schedule:`
     cron, so a new scheduled job is covered without editing this file — Standard #8): latest run, last
     success, failures in a row, and whether it is OVERDUE against the gap its own cron implies. A job that has
     NEVER succeeded is a failure, not "scheduled".
  2. The bill backend's check results (the completeness payload) are present in the live Bill_Tracker header.
  -> writes the verdicts to the `Guard_Status` tab (a snapshot, rewritten each run; the Health tab reads it)
  -> opens an `unverified` incident in the days-clean ledger for each non-OK check (detected_by
     `trust_surface:<check>`), and closes it when the check is OK again (the ledger dedupes open incidents).

FAIL-OPEN on bookkeeping, FAIL-LOUD on its own blindness: if it cannot reach GitHub or the sheet it says so
(state `unknown`, which also opens `unverified` — "we never bank a day we couldn't check").
Run: python3 tools/verification/trust_surface_guard.py          (CI: GH_TOKEN + GCP_CREDENTIALS)
     python3 tools/verification/trust_surface_guard.py --dry    (print verdicts, write nothing)
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPO = os.environ.get("GITHUB_REPOSITORY", "tucker2331-design/bill-tracker")
SHEET = os.environ.get("INCIDENT_LOG_SPREADSHEET_ID", "1PQDtaTTUeYv781bx4_ZiehcvbEmUt8t7jFmZYJoJGKM")
STATUS_TAB = "Guard_Status"
STATUS_HEADER = ["CheckedUTC", "Check", "Label", "State", "SinceUTC", "LastSuccessUTC", "FailuresInARow",
                 "ExpectedEvery", "Detail", "URL",
                 # Appended 2026-11-20 (the repo is going private: docs/ideas/going_private.md A2). The Health page
                 # used to read these straight from the public GitHub API in the browser; a private repo needs a
                 # token there. This job already holds one (actions: read), so it publishes them instead.
                 # APPENDED, never inserted: the page checks the header as a prefix, so an older page still reads.
                 "LastRunUTC", "Recent"]
RECENT_N = 10       # the Health page's run strip shows the last 10 completed runs
DETECTOR = "trust_surface"
STATES_OK = {"ok", "disabled", "running", "not_yet_due"}
# disabled = switched off on purpose; running = first run in progress; not_yet_due = a NEW workflow whose first
# scheduled fire has not come round yet (its own file is younger than the grace its cron allows).
# Liveness and recovery are judged on SCHEDULED runs only: a manual dispatch can be a diagnostic that skips the
# production write (ny_bill_tracker.yml's check-config / dry-run), and its success must not close a production
# failure (Codex #247). The exception is a workflow whose EVERY dispatch runs the same production path as its
# schedule -- listed here explicitly, with the reason, so it is a decision on record and never a default.
DISPATCH_IS_PRODUCTION = {
    "incident_ledger.yml",   # both modes (drill, status) read/write the REAL ledger with the same code as the cron
    "state_incident_ledger.yml",   # the same, for PA/CA/NY's own ledgers
    "state_guard.yml",       # no dry mode: every dispatch writes each state's real Guard_Status and ledger
}
# Two more proofs, read rather than listed (2026-12-26, audit #209: a fixed job stayed red until its next scheduled run,
# a whole weekend for Pennsylvania's bills and up to a week for a weekly check):
#   * a workflow whose manual run takes NO inputs can only do what its schedule does, whoever starts it;
#   * a workflow with a mode names each run by what it did ("run-name: ... · live write" / "· test run").
# Either way only runs of `main` count: a branch may hold other code.
LIVE_WRITE = "· live write"
SAME_AS_SCHEDULE = {"workflow_dispatch", "workflow_run"}
NOT_EVIDENCE = ("skipped", "cancelled")

# What each job PROVES, in plain words for the client-facing tab. OPTIONAL: a job missing here is still
# checked and shown under its workflow name — this dict only improves wording, it never gates coverage.
PROVES = {
    "accuracy_sentinel.yml": "every meeting action on the calendar has a time; no unclassified rows",
    "bill_tracker.yml": "the bill list is refreshed from LIS",
    "calendar_worker.yml": "the calendar is refreshed from LIS",
    "compact_archive.yml": "old session data is compacted so the sheet stays within limits",
    "completeness_tripwire.yml": "no hidden meeting: everything on LIS's own calendar appears here",
    "endpoint_parity_audit.yml": "the LIS sources we read still return what we expect",
    "incident_ledger.yml": "the days-clean record can still be written (monthly fire drill)",
    "legevent_reconcile.yml": "our committee votes match the official minutes",
    "metrics_history_retention.yml": "the trend history stays within its size limit",
    "stm_order_invariance.yml": "results do not depend on the order data arrives in",
    "sustainability_audit.yml": "capacity, schema drift, retention and duplicate checks",
    "witness_retention.yml": "the change record stays within its size limit",
}


def _now():
    return datetime.now(timezone.utc)


def _iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else ""


def _parse_ts(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


# ── 1. scheduled workflows, found from their own files ──────────────────────────────────────────────────────
def _dow_days(dow):
    """The days a cron's day-of-week field names, as {0..6} (Sunday 0), or None when it is not plain digits, lists and
    ranges ("1-5", "0,6"); "*" is every day."""
    if dow == "*":
        return set(range(7))
    out = set()
    for part in dow.split(","):
        m = re.fullmatch(r"([0-7])(?:-([0-7]))?", part)
        if not m or (m.group(2) and int(m.group(2)) < int(m.group(1))):
            return None
        out |= {d % 7 for d in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)}
    return out


def cron_period(expr):
    """Nominal period of a schedule, from its structure. Several crons of one job are joined with " | ". Returns
    (timedelta, label) or (None, why). "Hourly on weekdays" read as weekly until 2026-12-26, so a silent stop of the
    Pennsylvania bill job would have taken two weeks to show."""
    if not isinstance(expr, str):                   # YAML can hand back an int/bool for a malformed cron (Gemini #247)
        return None, f"unreadable cron {expr!r}"
    if " | " in expr:
        parts = expr.split(" | ")
        each = [cron_period(p) for p in parts]
        if any(p is None for p, _ in each):
            return next(e for e in each if e[0] is None)
        if any(p.split()[2] != "*" for p in parts):
            return min(each)
        days = [_dow_days(p.split()[4]) for p in parts]
        if None in days or len(set().union(*days)) < 7:
            return min(each)
        return timedelta(days=1), "daily"           # every day is covered, by at least one run
    f = expr.split()
    if len(f) != 5:
        return None, f"unreadable cron {expr!r}"
    minute, hour, dom, _mon, dow = f
    if dom != "*":
        return timedelta(days=31), "monthly"
    if dow != "*":
        days = sorted(_dow_days(dow) or ())
        if len(days) < 2:
            return timedelta(days=7), "weekly"
        if len(days) < 7:                           # the longest wait between two of its days
            gap = max((b - a) for a, b in zip(days, days[1:] + [days[0] + 7]))
            return timedelta(days=gap), ("weekdays" if days == [1, 2, 3, 4, 5] else f"{len(days)} days a week")
    m = re.fullmatch(r"\*/(\d+)", hour)
    if m:
        return timedelta(hours=int(m.group(1))), f"every {m.group(1)} h"
    if hour != "*":
        return timedelta(days=1), "daily"
    m = re.fullmatch(r"\*/(\d+)", minute)
    if m:
        return timedelta(minutes=int(m.group(1))), f"every {m.group(1)} min"
    return timedelta(hours=1), "hourly"


# Jobs that belong to ANOTHER state's product. Virginia's trust surface (Guard_Status + the days-clean ledger) is
# about Virginia: another state's job failing is that state's incident, never Virginia's. Listed by name with the
# reason, so the exclusion is a decision on record (and test_trust_surface_guard.py pins it). Their own CI keeps
# running; each state's site shows its own checks.
OTHER_STATE_JOBS = {
    "pa_bill_tracker.yml": "Pennsylvania's site (own spreadsheet, own Health) — owner 2026-11-01",
    # New York's bill job ran on Virginia's Health tab and counted toward Virginia's days clean (owner 2026-11-01:
    # take it off; assumptions_audit #153). Its workflow and its own CI keep running unchanged.
    "ny_bill_tracker.yml": "New York's pipeline — not Virginia's trust surface (owner 2026-11-01)",
    "ca_bill_tracker.yml": "California's site (own spreadsheet, own Health) — owner 2026-11-18",
    "forecast_log.yml": "Pennsylvania's internal forecast record: no site reads it, and a failed run tells Slack — owner 2026-12-29",
}


# The outside checks of the OTHER states (tools/verification/state_checks.py). Not Virginia's trust surface: it reads
# Pennsylvania's, California's and New York's sources and sheets (owner 2026-12-15).
OTHER_STATE_JOBS["state_checks.yml"] = "the outside checks of PA, CA and NY — each state's own Guard_Status shows them"

# Every OTHER state's trust surface (owner 2026-12-15: "full health checks for all states … at least up to VA
# standards"). The same guard, run once per state with `--state XX`, writes THAT state's Guard_Status and its own
# Incident_Log in its own spreadsheet. A state watches its own jobs plus the shared machinery that serves it. Virginia
# keeps the exact behaviour above (no `--state`): its list is every scheduled job minus OTHER_STATE_JOBS.
# Virginia's other watched tabs (it runs without --state, so it is not in STATE_SURFACES): the legislator directory,
# and the committee roster (2026-12-19), both written daily by va_legislators.yml.
VA_WATCH_TABS = ("Committee_Roster", "Legislators")

STATE_SURFACES = {
    # watch_tabs: other tabs the site reads, watched by shape_watch beside the bill tab (PA's roster went empty
    # unnoticed for 17 days, 2026-12-02 → 12-19, audit #178). Legislators (2026-12-19): the legislator page's header
    # and the directory read it. These tabs carry no session column, so shape watch's never-shrink rule does not apply
    # (a directory legitimately loses departed members); columns, fill and the empty-tab check do.
    "PA": {"sheet_env": "PA_SPREADSHEET_ID", "jobs": ("pa_bill_tracker.yml", "pa_legislators.yml", "pa_elections.yml"), "bill_tab": "Bill_Tracker",
           "watch_tabs": ("Committee_Roster", "Legislators")},
    "CA": {"sheet_env": "CA_SPREADSHEET_ID", "jobs": ("ca_bill_tracker.yml",), "bill_tab": "Bill_Tracker",
           "watch_tabs": ("Committee_Roster", "Legislators")},
    # New York has no site: nothing reads its sheet through gviz, and its sheet is already Restricted (gviz answered
    # the service account HTTP 401 on 2026-12-15). Its payload is read through the Sheets API instead. The sites keep
    # the gviz read ON PURPOSE: it is the path their pages use, so it fails exactly when they would.
    "NY": {"sheet_env": "NY_SPREADSHEET_ID", "jobs": ("ny_bill_tracker.yml",), "bill_tab": "NY_Bill_Tracker",
           "payload_via": "api", "site": False},   # site: shape_watch's site-vocabulary rules are notes, not failures
}
# The machinery every other state shares. Each is a MATRIX workflow with one job per state, named "<job> (XX)", and
# a state judges only ITS OWN job's conclusion (`state_job_runs`): Pennsylvania's outage must not redden California's
# rows, and none of them may touch Virginia's (Codex #285 — they used to be steps inside Virginia's own guard and
# ledger workflows, so any other state's failure failed a workflow Virginia watches).
SHARED_JOBS = ("state_checks.yml", "state_guard.yml", "state_incident_ledger.yml")
OTHER_STATE_JOBS["state_guard.yml"] = "the trust-surface guard of PA, CA and NY — each state's own Guard_Status"
OTHER_STATE_JOBS["state_incident_ledger.yml"] = "the incident-ledger drill of PA, CA and NY — each state's own ledger"
# On no state's Health page: a new line there is new words on the site, which wait for the owner's yes. Nothing goes
# unwatched meanwhile: the page check tells Slack itself, and page_watch.yml says so when it does not run.
OTHER_STATE_JOBS["page_check.yml"] = "every site's page check — it tells Slack itself, and page_watch.yml watches it"
# Pennsylvania's own jobs (they sat on Virginia's list until 2026-12-29).
OTHER_STATE_JOBS["pa_legislators.yml"] = "Pennsylvania's members — watched on Pennsylvania's surface"
OTHER_STATE_JOBS["pa_elections.yml"] = "Pennsylvania's elections — watched on Pennsylvania's surface"
PROVES.update({
    "state_checks.yml": "the published bills are re-checked against the source by a job that is not the bill job",
    "pa_bill_tracker.yml": "the bill list is refreshed from the General Assembly's export",
    "ca_bill_tracker.yml": "the bill list is refreshed from Legislative Counsel's daily export",
    "ny_bill_tracker.yml": "the bill list is refreshed from OpenLegislation",
    "trust_surface_guard.yml": "every job above is watched; this page is rewritten from what it finds",
    "state_guard.yml": "every job above is watched; this page is rewritten from what it finds",
    "state_incident_ledger.yml": "the incident ledger's write path is proven by a monthly fire drill",
})
# The outside checks, as Guard_Status rows (state_checks.py writes Check_Results; this guard judges them). Daily
# checks: older than 2 days (twice the period, the same grace judge_runs gives a daily job) is overdue.
CHECK_LABELS = {
    "accuracy": "Accuracy check — every published title, sponsor and action is in the source",
    "completeness": "Completeness check — every source bill and action is published",
    "stability": "Stability check — header, no duplicate bills, payload readable, room under the cell limit",
    # Only for states whose source stamps itself (state_checks.LIVENESS_STATES): our copy matching a frozen source
    # passes the three checks above, so this one asks whether the source is still publishing (feed_liveness.py).
    "liveness": "Liveness check — the source itself is still publishing (its own stamp is under 2 days old)",
}
CHECK_GRACE = timedelta(days=2)


def check_rows(values, now, checks=("accuracy", "completeness", "stability")):
    """Check_Results values (header + rows) -> Guard_Status rows, one per name in `checks` (the state's own list,
    state_checks.check_names). Pure; unit-tested. A missing, malformed or stale result is never a pass: absent ->
    never_run, unreadable -> unknown, older than the grace -> overdue."""
    head = [c.strip() for c in (values[0] if values else [])]
    want = ["CheckedUTC", "Check", "State", "Value", "Limit", "Detail"]
    found = {}
    if head[:len(want)] == want:
        for r in values[1:]:
            r = list(r) + [""] * (len(want) - len(r))
            if r[1] in CHECK_LABELS:
                found[r[1]] = r
    out = []
    for key in checks:
        label = CHECK_LABELS[key]
        base = {"check": f"check:{key}", "label": label, "every": "daily", "last_success": None, "fails": 0,
                "url": "", "last_run": None, "recent": ""}
        r = found.get(key)
        if not values:
            out.append({**base, "state": "never_run", "since": None, "detail": "no Check_Results tab yet"})
            continue
        if head[:len(want)] != want:
            out.append({**base, "state": "unknown", "since": None, "detail": "Check_Results header is not the contract"})
            continue
        if r is None:
            out.append({**base, "state": "never_run", "since": None, "detail": "no result for this check yet"})
            continue
        when = _parse_ts(r[0])
        verdict = {"pass": "ok", "fail": "failing"}.get(r[2], "unknown")
        if when is None:
            out.append({**base, "state": "unknown", "since": None, "detail": f"unreadable time {r[0]!r}"})
        elif verdict == "ok" and now - when > CHECK_GRACE:
            out.append({**base, "state": "overdue", "since": when + CHECK_GRACE, "last_run": when,
                        "detail": f"no result since {_iso(when)}"})
        else:
            out.append({**base, "state": verdict, "since": when if verdict != "ok" else None, "last_run": when,
                        "last_success": when if verdict == "ok" else None, "detail": r[5][:300]})
    return out


def scheduled_workflows(wf_dir=None, state=None):
    """[(file, name, cron)] for every workflow whose `on:` has an active `schedule:` (comments ignored).
    A file that does not parse is returned with cron=None: GitHub cannot run it either, so it is reported.
    `state` None = Virginia (every job minus OTHER_STATE_JOBS); a code = that state's jobs + SHARED_JOBS."""
    import yaml
    wf_dir = wf_dir or os.path.join(ROOT, ".github", "workflows")
    out = []
    for fn in sorted(os.listdir(wf_dir)):
        if not fn.endswith((".yml", ".yaml")):
            continue                                   # not a workflow file (README etc.) -- nothing to check
        try:
            with open(os.path.join(wf_dir, fn)) as fh:
                doc = yaml.safe_load(fh) or {}
        except (yaml.YAMLError, OSError) as e:
            out.append((fn, fn, None, f"workflow file does not parse or read ({type(e).__name__}); GitHub cannot run it"))
            continue                                   # reported as an `unknown` row, never dropped
        if not isinstance(doc, dict):                  # a list/string at top level is not a workflow (Gemini #247)
            out.append((fn, fn, None, f"workflow file is a {type(doc).__name__}, not a mapping; GitHub cannot run it"))
            continue                                   # reported as an `unknown` row, never dropped
        on = doc.get("on", doc.get(True))           # PyYAML reads the bare key `on` as boolean True
        sched = on.get("schedule") if isinstance(on, dict) else None
        crons = [s.get("cron") for s in (sched or []) if isinstance(s, dict) and s.get("cron")]
        mine = (fn not in OTHER_STATE_JOBS) if state is None else \
            (fn in STATE_SURFACES[state]["jobs"] or fn in SHARED_JOBS)
        if crons and mine:
            out.append((fn, str(doc.get("name") or fn),
                        crons[0] if len(crons) == 1 else " | ".join(str(c) for c in crons), ""))
    return out


def _gh(path):
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}{path}",
                                 headers={"Accept": "application/vnd.github+json"})
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GitHub API {path}: {last}")


def takes_no_inputs(fn, wf_dir=None):
    """True when the workflow's manual run has no inputs, read from its own file. Unreadable -> False (a manual run then
    proves nothing, the strict answer; scheduled_workflows already reports the unreadable file)."""
    import yaml
    try:
        with open(os.path.join(wf_dir or os.path.join(ROOT, ".github", "workflows"), fn), encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
    except (yaml.YAMLError, OSError) as e:
        print(f"⚠️ [trust_surface] {fn} is unreadable ({type(e).__name__}): only its scheduled runs count")
        return False
    on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None
    if not isinstance(on, dict) or "workflow_dispatch" not in on:
        return False
    dispatch = on["workflow_dispatch"]
    return dispatch is None or (isinstance(dispatch, dict) and not dispatch.get("inputs"))


def production_runs(runs, fn, no_inputs=False):
    """The runs that are evidence about the PRODUCTION path: scheduled runs, every dispatch of a workflow in
    DISPATCH_IS_PRODUCTION, and runs of main proven to do the same work (see LIVE_WRITE above). Pure; unit-tested."""
    def counts(r):
        if r.get("event") == "schedule" or fn in DISPATCH_IS_PRODUCTION:
            return True
        return (r.get("event") in SAME_AS_SCHEDULE and r.get("head_branch") == "main"
                and (no_inputs or str(r.get("display_title") or "").endswith(LIVE_WRITE)))
    return [r for r in runs if counts(r)]


def recent_marks(runs, n=RECENT_N):
    """The last `n` COMPLETED runs, any trigger, newest first, as one cell: p = success, f = failure / timed out /
    startup failure, n = anything else (cancelled, skipped, neutral). Any trigger, because the Health strip shows the
    job's real activity (the Cloudflare ticks dispatch the workers). Pure; unit-tested."""
    done = [r for r in runs if r.get("status") == "completed"][:n]
    mark = lambda c: "p" if c == "success" else "f" if c in ("failure", "timed_out", "startup_failure") else "n"  # noqa: E731
    return "".join(mark(r.get("conclusion")) for r in done)


def last_run(runs):
    """When the newest completed run that actually ran (not cancelled/skipped) started; None if there is none. Pure."""
    real = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in NOT_EVIDENCE]
    return _parse_ts(real[0].get("created_at")) if real else None


STATE_JOB_LOOKUPS = 10   # completed non-success runs whose per-state job is looked up (one API call each)


def state_job_runs(runs, state, jobs_of):
    """The runs of a SHARED matrix workflow as seen by ONE state: each run's conclusion becomes that state's own job's.

    A workflow `success` means every matrix job succeeded, so it needs no lookup. For the newest STATE_JOB_LOOKUPS
    other completed runs, `jobs_of(run_id)` lists the run's jobs and the one named "... (XX)" decides. A run with no
    job for this state (older than the matrix, or the state was not in it) is `skipped`: no evidence either way. Older
    unresolved runs are `skipped` too — ten failures in a row already make the verdict. Pure but for `jobs_of`."""
    out, looked = [], 0
    for r in runs:
        if r.get("status") != "completed" or r.get("conclusion") == "success":
            out.append(r)
            continue
        concl = "skipped"
        if looked < STATE_JOB_LOOKUPS:
            looked += 1
            mine = [j for j in jobs_of(r.get("id")) if str(j.get("name", "")).endswith(f"({state})")]
            if mine:
                concl = mine[0].get("conclusion") or "skipped"
        out.append({**r, "conclusion": concl})
    return out


def _jobs_of(run_id):
    return _gh(f"/actions/runs/{run_id}/jobs?per_page=100").get("jobs", [])


def judge_runs(runs, period, now, born=None):
    """Pure verdict over newest-first completed/in-progress runs. Returns dict (no I/O; unit-tested).
    `born` = when GitHub first saw the workflow file (None if unknown -> no allowance, fail-closed)."""
    done = [r for r in runs if r.get("status") == "completed"]
    last_success = next((_parse_ts(r.get("created_at")) for r in done if r.get("conclusion") == "success"), None)
    fails = 0
    for r in done:
        if r.get("conclusion") == "success":
            break
        if r.get("conclusion") in NOT_EVIDENCE:
            continue                                   # not evidence either way
        fails += 1
    # Liveness comes from SUBSTANTIVE runs only: a cancelled/skipped run proves nothing ran, so it must not refresh
    # the overdue clock (Codex #247 -- a daily job cancelled every day would otherwise read ok forever).
    real = [r for r in done if r.get("conclusion") not in NOT_EVIDENCE]
    latest = _parse_ts(real[0].get("created_at")) if real else None
    first_fail = None
    if fails:
        streak = [r for r in done if r.get("conclusion") not in ("success", "skipped", "cancelled")][:fails]
        first_fail = _parse_ts(streak[-1].get("created_at")) if streak else None
    # Calibrated against the job's OWN rhythm, not just its cron (pre-push #14). GitHub throttles schedules:
    # measured 2026-10-27, the `*/15` workers actually fire every ~3-4 h, so a cron-only grace of 2 h would
    # raise a false alarm every night -- and a false alarm IS an incident on our own ledger. Use the larger of
    # twice the cron period, twice the median observed gap, and 1.5x the largest gap in the recent window.
    times = [t for t in (_parse_ts(r.get("created_at")) for r in runs) if t]
    gaps = sorted((a - b) for a, b in zip(times, times[1:]) if a > b)
    observed = [gaps[len(gaps) // 2] * 2, gaps[-1] * 1.5] if gaps else []
    grace = max([period * 2, timedelta(hours=2)] + observed)
    if not done and any(r.get("status") in ("in_progress", "queued") for r in runs):
        # First run ever, happening now (the guard's own first cycle sees exactly this). Not a failure -- opening an
        # incident here would put a false alarm on the ledger on day one. GitHub's job timeout ends a stuck run,
        # after which a real verdict follows.
        state, since, detail = "running", None, "first run in progress"
    elif not done and born is not None and now - born < grace:
        # 2026-10-29: the guard's own first DISPATCHED run saw no SCHEDULED run of itself (dispatches are filtered
        # out above) and opened a false never_run incident. A workflow younger than its grace has simply not been
        # due yet. Born is GitHub's own created_at for the file; unknown -> this branch never fires.
        state, since, detail = "not_yet_due", None, f"new: first scheduled run due by {_iso(born + grace)}"
    elif not done:
        state, since, detail = "never_run", None, "no completed run on record"
    elif last_success is None:
        state, since = "never_succeeded", _parse_ts(done[-1].get("created_at"))
        detail = f"none of its last {len(done)} runs succeeded"
    elif fails:
        state, since, detail = "failing", first_fail, f"{fails} failed run(s) in a row"
    elif latest and now - latest > grace:
        state, since, detail = "overdue", latest + grace, f"no run since {_iso(latest)}"
    else:
        state, since, detail = "ok", None, ""
    return {"state": state, "since": since, "last_success": last_success, "fails": fails, "detail": detail,
            "url": (done[0].get("html_url") if done else "") or ""}


def _workflow_states():
    """{file: (state, created_at)} from GitHub (active / disabled_manually / disabled_inactivity ...; created_at
    as a datetime or None). {} if unreachable."""
    try:
        wfs = _gh("/actions/workflows?per_page=100").get("workflows", [])
    except RuntimeError as e:
        print(f"⚠️ [trust_surface] could not read workflow states ({e}); treating every scheduled job as active")
        return {}
    born = lambda w: _parse_ts(w["created_at"][:19] + "Z") if w.get("created_at") else None   # noqa: E731
    return {os.path.basename(w.get("path", "")): (w.get("state", ""), born(w)) for w in wfs}


def check_workflows(now, state=None):
    rows = []
    states = _workflow_states()
    for fn, name, cron, why in scheduled_workflows(state=state):
        st, born = states.get(fn, ("active", None))
        if st and st != "active":
            # Switched off deliberately (e.g. the paused legacy worker): shown, never an incident. NOTE GitHub's
            # own `disabled_inactivity` (60 days without a push) also lands here -- shown, so it cannot hide.
            rows.append({"check": f"workflow:{fn}", "label": re.sub(r'^[^A-Za-z0-9]+', '', name).strip() or fn,
                         "state": "disabled", "since": None, "last_success": None, "fails": 0, "every": "off",
                         "detail": f"switched off on GitHub ({st})", "url": "", "last_run": None, "recent": ""})
            continue
        if cron is None:
            rows.append({"check": f"workflow:{fn}", "label": fn, "state": "unknown", "since": None,
                         "last_success": None, "fails": 0, "every": "?", "detail": why, "url": "",
                         "last_run": None, "recent": ""})
            continue
        period, every = cron_period(cron)
        label = f"{re.sub(r'^[^A-Za-z0-9]+', '', name).strip()} — {PROVES.get(fn, name)}"
        if period is None:
            rows.append({"check": f"workflow:{fn}", "label": label, "state": "unknown", "since": None,
                         "last_success": None, "fails": 0, "every": every, "detail": every, "url": "",
                         "last_run": None, "recent": ""})
            continue
        try:
            runs = _gh(f"/actions/workflows/{fn}/runs?per_page=30").get("workflow_runs", [])
            if fn in PAGE_JOBS or (state is not None and fn in SHARED_JOBS):
                runs = state_job_runs(runs, state or "VA", _jobs_of)
            v = judge_runs(production_runs(runs, fn, takes_no_inputs(fn)), period, now, born=born)
            v.update(last_run=last_run(runs), recent=recent_marks(runs))
        except RuntimeError as e:
            v = {"state": "unknown", "since": None, "last_success": None, "fails": 0,
                 "detail": f"could not read run history: {e}"[:300], "url": "", "last_run": None, "recent": ""}
        rows.append({"check": f"workflow:{fn}", "label": label, "every": every, **v})
    return rows


# ── 2. the bill backend's check results reached the live sheet ─────────────────────────────────────────────
def _json_obj(c):
    """The cell as a JSON object, or None when it is brace-shaped but not JSON (the caller keeps looking)."""
    try:
        v = json.loads(c)
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def payload_in_header(cells, key="universe_count"):
    return header_payload(cells, key) is not None


def check_session(now, state, payload):
    """Is the site on the session it should be on? (session_gate.verdict; one row in every state, so a job that keeps the finished
    session is seen, never only written in its log.) `payload` None = the summary did not read: unknown, never a pass."""
    from zoneinfo import ZoneInfo
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import session_gate
    from states import get_state
    zone = "America/New_York" if state == "NY" else get_state(state).timezone
    verdict, words = (session_gate.verdict(state, payload, now.astimezone(ZoneInfo(zone)).date()) if payload is not None
                      else ("unknown", "the bill job's summary could not be read"))
    return {"check": "session", "label": "The site is on the current session", "every": "each bill cycle", "state": verdict, "since": None,
            "last_success": None, "fails": 0, "detail": words[:300], "url": "", "last_run": None, "recent": ""}


def header_payload(cells, key="universe_count"):
    """The bill job's summary, or None: one header cell is JSON carrying `key` (an int) — found by CONTENT, like the front end. Virginia,
    Pennsylvania and California publish `universe_count`; New York's payload counts `records_written`."""
    for c in cells:
        c = (c or "").strip()
        if c.startswith("{") and f'"{key}"' in c:
            obj = _json_obj(c)
            if obj is not None and isinstance(obj.get(key), int):
                return obj
    return None


def _sheet_token():
    """A read-only bearer token from GCP_CREDENTIALS, or None without credentials. The app went private (#242): once
    the sheet is Restricted, an anonymous gviz read gets Google's sign-in page, and this check would raise a false
    `unknown` every run. Same credentials the ledger write already uses."""
    raw = os.environ.get("GCP_CREDENTIALS")
    if not raw:
        return None
    from google.auth.transport.requests import Request
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(
        json.loads(raw), scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    creds.refresh(Request())
    return creds.token


def check_bill_payload_api(now, sheet, tab, key):
    """The same verdict as check_bill_payload, read through the Sheets API (a state with no site; see STATE_SURFACES)."""
    import gspread
    base = {"check": "bill_backend_checks", "label": "Bill backend check results reach the live sheet",
            "every": "each bill cycle", "last_success": None, "fails": 0, "url": "", "last_run": None, "recent": ""}
    try:
        header = _open_sheet(sheet).worksheet(tab).row_values(1)
    except gspread.exceptions.WorksheetNotFound:
        return {**base, "state": "failing", "since": None, "detail": f"the {tab} tab does not exist"}
    except _sheet_io_errors() as e:   # unreadable -> unknown (opens an incident), never a pass; a bug fails loudly
        return {**base, "state": "unknown", "since": None, "detail": f"could not read the sheet: {type(e).__name__}: {e}"[:300]}
    if payload_in_header(header, key):
        return {**base, "state": "ok", "since": None, "detail": "", "payload": header_payload(header, key)}
    return {**base, "state": "failing", "since": None,
            "detail": f"the bill backend's completeness payload is missing from the {tab} header"}


def check_bill_payload(now, sheet=None, tab="Bill_Tracker", key="universe_count"):
    import csv
    import io
    from urllib.parse import quote
    url = (f"https://docs.google.com/spreadsheets/d/{sheet or SHEET}/gviz/tq?tqx=out:csv&sheet={quote(tab)}"
           f"&range=A1:AF1&headers=0")
    base = {"check": "bill_backend_checks", "label": "Bill backend check results reach the live sheet",
            "every": "each bill cycle", "last_success": None, "fails": 0, "url": "", "last_run": None, "recent": ""}
    req = urllib.request.Request(url)
    try:
        tok = _sheet_token()
    except Exception as e:   # bad JSON, missing google-auth, refresh refused (revoked key): categorized, read anyway
        print(f"⚠️ [API_FAILURE] [trust_surface] service-account token unavailable ({type(e).__name__}: {e}); "
              f"reading the sheet without one")
        tok = None
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            txt = r.read().decode("utf-8", "replace")
        header = next(csv.reader(io.StringIO(txt)), [])
    except (urllib.error.URLError, TimeoutError) as e:
        return {**base, "state": "unknown", "since": None, "detail": f"could not read the sheet: {e}"[:300]}
    if not header or (header[0] or "").strip() != "Bill":
        return {**base, "state": "unknown", "since": None,
                "detail": f"the response was not the {tab} tab (gviz serves the first sheet for a missing tab)"}
    if payload_in_header(header, key):
        return {**base, "state": "ok", "since": None, "detail": "", "payload": header_payload(header, key)}
    return {**base, "state": "failing", "since": None,
            "detail": f"the bill backend's completeness payload is missing from the {tab} header; "
                      "the Health tab cannot confirm outcomes, completeness or patron coverage"}


# ── outputs: Guard_Status snapshot + ledger, from the same verdicts ────────────────────────────────────────
def _carry_since(rows, prior):
    """A failure's start must not reset each run. Keep the earliest known SinceUTC for a still-failing check."""
    for r in rows:
        p = prior.get(r["check"])
        if r["state"] in STATES_OK:
            r["since"] = None
        elif p and p.get("State") not in STATES_OK and p.get("SinceUTC"):
            ps = _parse_ts(p["SinceUTC"])
            if ps and (r["since"] is None or ps < r["since"]):
                r["since"] = ps
    return rows


def _carry_success(rows, prior, now):
    """When each check last passed. A check that runs inside this guard passed just now if it is ok; if it is not, its
    last pass is the one on the previous status. Workflow rows keep what GitHub's run history says, blank included."""
    for r in rows:
        if r["check"].startswith("workflow:") or r["last_success"]:
            continue
        if r["state"] == "ok":
            r["last_success"] = now
        else:
            r["last_success"] = _parse_ts((prior.get(r["check"]) or {}).get("LastSuccessUTC"))
    return rows


_SHEETS: dict = {}


def _sheet_io_errors():
    """The failures a Sheets read can EXPECT (Sheets API, network, auth, a malformed key). Anything else is a bug and
    fails loudly (case law #105; the same set as calendar_worker._tick_gate_io_errors, plus the key's JSON). Resolved
    when matched, not at import, so the tests need no google-auth."""
    import gspread
    import google.auth.exceptions
    import requests
    return (gspread.exceptions.GSpreadException, requests.exceptions.RequestException,
            google.auth.exceptions.GoogleAuthError, OSError, ValueError)


def _open_sheet(sheet):
    """One opened spreadsheet per id per run (each open costs quota reads), through the retrying client: four states
    in one job hit Google's 60-reads-a-minute limit on 2026-12-15 without it (sheets_retry: wait and retry a 429)."""
    if sheet not in _SHEETS:
        sys.path.insert(0, ROOT)
        import sheets_retry
        from google.oauth2.service_account import Credentials
        gc = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
        _SHEETS[sheet] = gc.open_by_key(sheet)
    return _SHEETS[sheet]


def read_check_results(sheet):
    """The state's Check_Results values ([] when the tab does not exist yet — check_rows says never_run)."""
    import gspread
    try:
        return _open_sheet(sheet).worksheet("Check_Results").get_all_values()
    except gspread.exceptions.WorksheetNotFound:
        return []


def write_status(rows, now, sheet=None):
    import gspread
    sh = _open_sheet(sheet or SHEET)
    try:
        ws = sh.worksheet(STATUS_TAB)
        prior = {r.get("Check"): r for r in ws.get_all_records()}
    except gspread.exceptions.WorksheetNotFound:
        ws = sh.add_worksheet(title=STATUS_TAB, rows=100, cols=len(STATUS_HEADER))
        prior = {}
        print(f"🆕 [trust_surface] created the {STATUS_TAB} tab")
    rows = _carry_success(_carry_since(rows, prior), prior, now)
    values = [STATUS_HEADER] + [[_iso(now), r["check"], r["label"], r["state"], _iso(r["since"]),
                                 _iso(r["last_success"]), r["fails"], r["every"], r["detail"], r["url"],
                                 _iso(r.get("last_run")), r.get("recent", "")]
                                for r in rows]
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import sheet_replace
    sheet_replace.replace_tab(ws, values)   # ONE request: a failed write leaves the last status whole (audit #179)
    return rows


_LEDGER_ERRORS: list = []   # ledger calls that raised here; folded into the exit code with the ledger's own count


def _finish(rc):
    """Exit code with every counted ledger-write failure folded in (open_anti_patterns #16): Guard_Status is written
    first either way, but a run whose incidents could not be recorded is red, not green."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)   # this file runs as a script; ledger() may not have run (e.g. --help paths)
    try:
        from tools.incident_log.log import exit_code
    except Exception as e:
        for x in _LEDGER_ERRORS + [f"cannot import the incident log: {e}"]:
            print(f"::error::[trust_surface] incident ledger write FAILED — {x}")
        return rc or 1
    return exit_code(rc, "trust_surface", _LEDGER_ERRORS)


def ledger(rows, sheet=None):
    sys.path.insert(0, ROOT)
    try:
        from tools.incident_log import log as _ledger
        from tools.incident_log.log import close_incident, record_incident
    except ImportError as e:   # fail-open on bookkeeping, but loudly: Guard_Status is already written (Gemini #247)
        print(f"❌ [API_FAILURE] [trust_surface] cannot import the incident log ({e}); the ledger was NOT updated "
              f"for {len(rows)} check(s).")
        _LEDGER_ERRORS.append(f"cannot import the incident log: {e}")
        return
    if sheet:
        # Another state's ledger lives in its own spreadsheet. The module reads SPREADSHEET_ID at call time.
        _ledger.SPREADSHEET_ID = sheet
    for r in rows:
        det = f"{DETECTOR}:{r['check']}"
        try:
            if r["state"] in STATES_OK:
                close_incident("unverified", det)
            else:
                # The ledger records WHEN WE DETECTED it (start = now): incidents before genesis are not
                # backfilled (incident_counter.md, pre-genesis rule). The true start stays in Guard_Status.
                since = f" (since {_iso(r['since'])})" if r["since"] else ""
                record_incident("unverified", f"{r['label']}: {r['state']}{since} — {r['detail']}", det)
        except Exception as e:            # fail-open: bookkeeping must never stop the status write
            print(f"⚠️ [trust_surface] ledger write failed for {det} (non-fatal, counted): {e}")
            _LEDGER_ERRORS.append(f"{det}: {e}")
    if sheet:
        return   # the retirement below is Virginia's ledger only
    # RETIRE incidents of jobs taken off Virginia's trust surface (OTHER_STATE_JOBS). They are no longer in `rows`,
    # so without this an incident opened before the exclusion would stay open on Virginia's ledger forever, its only
    # recovery path removed (Codex #256). close_incident is a no-op when nothing is open, so this is safe every run.
    for fn in OTHER_STATE_JOBS:
        det = f"{DETECTOR}:workflow:{fn}"
        try:
            close_incident("unverified", det)
        except Exception as e:            # fail-open, loudly, like the loop above
            print(f"⚠️ [trust_surface] could not retire {det} (non-fatal, counted): {e}")
            _LEDGER_ERRORS.append(f"retire {det}: {e}")


def check_shape(now, sheet, tab, write, has_site=True, others=(), state="VA"):
    """The forward-looking check (shape_watch.py): does each published tab the site reads still look like itself?
    One row for the bill tab, one per other watched tab (a roster). Needs the service account (it reads each whole
    tab and keeps its history in the state's own sheet)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import session_gate
    import shape_watch
    rows = [shape_watch.run(_open_sheet, sheet, tab, now, _sheet_io_errors(), write=write, has_site=has_site,
                            begun=lambda code: session_gate.begun(state, code, now.date()))]   # UTC: never behind a state
    for other in others:
        why = (lambda: roster_waiting(sheet, tab)) if other == "Committee_Roster" else None
        rows.append(shape_watch.run(_open_sheet, sheet, other, now, _sheet_io_errors(), write=write, bill_tab=False,
                                    why_empty=why, people=lambda: serving_people(sheet, tab, state)))
    return rows


def serving_people(sheet, bill_tab, state):
    """Who has a seat today, how many seats there are, and which session the committee list is for; None when it can't be read
    (a shorter list then stays a failure: nothing explains it)."""
    from states import get_state
    try:
        book = _open_sheet(sheet)
        rows = book.worksheet("Legislators").get_all_values()
        payload = header_payload(book.worksheet(bill_tab).row_values(1)) or {}
    except _sheet_io_errors() as e:
        print(f"⚠️ [API_FAILURE] [trust_surface] the member list is unreadable ({type(e).__name__}: {e}); a shorter list can't be explained")
        return None
    col = {h.strip(): i for i, h in enumerate(rows[0])} if rows else {}
    if not {"Member ID", "Serving", "Other IDs (JSON)"} <= set(col):
        print("⚠️ [DATA_ANOMALY] [trust_surface] the member list has no Serving or id column; a shorter list can't be explained")
        return None
    serving = [r for r in rows[1:] if r[col["Serving"]] == "yes"]
    ids = {r[col["Member ID"]].strip(): r for r in serving}
    return {"serving": _with_other_ids(ids, col["Other IDs (JSON)"]), "people": len(ids), "seats": sum(get_state(state).seats.values()),
            "list_session": payload.get("roster_session") or ""}


def _with_other_ids(ids, other):
    out = set(ids)
    for r in ids.values():
        try:
            out |= {str(x) for x in json.loads(r[other] or "[]")}
        except (ValueError, TypeError) as e:   # the shape watch also fails on this cell
            print(f"⚠️ [DATA_ANOMALY] [trust_surface] a member's other ids are not readable ({e}): {r[other][:60]!r}")
    return out - {""}


def roster_waiting(sheet, bill_tab):
    """The bill job's own reason for an empty roster ("roster_waiting" in its payload), or "" when it gave none or the
    header cannot be read: an empty roster then fails, as before."""
    try:
        header = _open_sheet(sheet).worksheet(bill_tab).row_values(1)
    except _sheet_io_errors() as e:
        print(f"⚠️ [API_FAILURE] [trust_surface] {bill_tab} header unreadable ({type(e).__name__}: {e}); "
              f"the empty roster is judged without the job's reason")
        return ""
    for c in header:
        if '"roster_waiting"' in str(c):
            try:
                return str(json.loads(c)["roster_waiting"] or "")
            except (ValueError, KeyError, TypeError):   # not JSON, or JSON that is not the payload (a list, a string)
                print(f"⚠️ [DATA_ANOMALY] [trust_surface] {bill_tab} payload is not readable JSON; roster reason unknown")
                return ""
    return ""


def check_live_site(now, state, bill_tab):
    """The site probe (site_probe.py): the live site works for a visitor and runs the code on main. Two rows. Needs no
    sheet credentials: it reads the site the way a visitor does, and main's commits through GH_TOKEN."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import site_probe
    return site_probe.check_site(state, now, site_probe.github_get, REPO, bill_tab)


def main(argv):
    now = _now()
    state = argv[argv.index("--state") + 1].upper() if "--state" in argv and argv.index("--state") + 1 < len(argv) else None
    if state is not None and state not in STATE_SURFACES:
        print(f"❌ [trust_surface] unknown state {state!r}; known: {', '.join(STATE_SURFACES)}")
        return 2
    if state is None:
        payload = check_bill_payload(now)
        rows = check_workflows(now) + [payload, check_session(now, "VA", payload.pop("payload", None))]
        sheet = None
    else:
        cfg = STATE_SURFACES[state]
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from state_checks import check_names, sheet_id
        sheet = sheet_id(state)
        if not sheet:
            print(f"❌ [trust_surface] {state}: no spreadsheet id ({cfg['sheet_env']}) — cannot judge or write this state.")
            return 1
        key = "records_written" if state == "NY" else "universe_count"
        payload = (check_bill_payload_api(now, sheet, cfg["bill_tab"], key) if cfg.get("payload_via") == "api"
                   else check_bill_payload(now, sheet, cfg["bill_tab"], key))
        rows = check_workflows(now, state) + [payload, check_session(now, state, payload.pop("payload", None))]
        if os.environ.get("GCP_CREDENTIALS"):
            # Only the READ is guarded, and only for the failures a Sheets read can expect: a bug in check_rows (or
            # anywhere else) fails the run loudly instead of wearing an outage costume (Gemini #285; case law #105).
            try:
                results = read_check_results(sheet)
            except _sheet_io_errors() as e:   # unreadable -> every check row says unknown (never a silent pass)
                print(f"⚠️ [API_FAILURE] [trust_surface] {state}: Check_Results unreadable ({type(e).__name__}: {e})")
                results = None
            if results is None:
                rows += [{**r, "state": "unknown", "detail": "Check_Results unreadable"}
                         for r in check_rows([["CheckedUTC", "Check", "State", "Value", "Limit", "Detail"]], now,
                                             check_names(state))]
            else:
                rows += check_rows(results, now, check_names(state))
    if state is None or STATE_SURFACES[state].get("site", True):
        rows += check_live_site(now, state or "VA", STATE_SURFACES[state]["bill_tab"] if state else "Bill_Tracker")
    if os.environ.get("GCP_CREDENTIALS"):
        rows += check_shape(now, sheet or SHEET, STATE_SURFACES[state]["bill_tab"] if state else "Bill_Tracker",
                            write="--dry" not in argv,
                            has_site=STATE_SURFACES[state].get("site", True) if state else True,
                            others=STATE_SURFACES[state].get("watch_tabs", ()) if state else VA_WATCH_TABS, state=state or "VA")
    else:
        print("⚠️ [trust_surface] GCP_CREDENTIALS unset — shape watch not run (the write below refuses anyway)")
    bad = [r for r in rows if r["state"] not in STATES_OK]
    for r in rows:
        print(f"  [{r['state']:>15}] {r['check']:40s} {r['detail']}")
    print(f"\n{len(rows)} checks, {len(bad)} not OK.")
    if "--dry" in argv:
        return 0
    if not os.environ.get("GCP_CREDENTIALS"):
        print("❌ [trust_surface] GCP_CREDENTIALS unset — cannot write Guard_Status or the ledger.")
        return 1
    rows = write_status(rows, now, sheet)
    ledger(rows, sheet)
    return 0


if __name__ == "__main__":
    sys.exit(_finish(main(sys.argv[1:])))
