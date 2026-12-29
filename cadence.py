"""Activity-correlated cadence — LIS-safety guardrail #5 (docs/knowledge/lis_api_safety.md).

Both scheduled workers (calendar_worker.py, bill_tracker.py) fire on a FAST fixed cron and SELF-THROTTLE
here: they run a full cycle only when the legislature is actually active — a real, concrete-time meeting
on the Schedule API (STRUCTURAL, Standard #3, never a text/keyword guess) — and otherwise skip down to a
slow baseline. Load tracks the legislature, not a blind metronome (Standard #8). This replaces the fixed
3h / 6h crons: the cron only *offers* a tick; this module decides whether the tick does real work.

ONE structural signal drives BOTH workers so they never re-derive "is there activity" independently: the
calendar worker maintains the cadence-state cell **Sheet1!AC1** every successful cycle, and the bill worker
reads the same cell. Single source of truth.

AC1 payload (JSON, compact):
    {"lfr": "2026-02-09T14:03:11Z",                 # calendar worker's last full-run START (UTC; was end)
     "win": [["2026-02-09T08:30:00","2026-02-09T11:00:00"], ...]}  # forward meeting windows, ET-local

Each window is [meeting_time - WINDOW_LEAD_MIN, meeting_time + WINDOW_TAIL_MIN] in ET wall-clock, merged so
overlapping same-day meetings collapse to a few spans (keeps the cell tiny).

SAFETY POSTURE — why guardrail #5 is safe to ship even with an edge-case bug in here. BOTH failure
directions are non-catastrophic, so every default fails toward the safe side:
  * Wrongly "always active"  -> workers run the FAST tier 24/7. Guardrails #1 (conditional fetch -> mostly
    304s), #2 (jitter) and #4 (hard request cap) already make 4x/hour sustainable — wasteful, not a ban
    risk (see lis_api_safety.md "Is 4x/hour sustainable?").
  * Wrongly "never active"   -> workers run at today's slow baseline. Identical to current behavior.
  * Any parse/read error     -> treated as EMPTY windows + unknown last-run -> RUN at baseline eligibility
    (fail-toward-freshness, never a silent skip).
The gate ALSO fails OPEN on any exception in the caller (a cadence bug can never *silence* a worker).

Pure decision functions (classify_tier / should_run / decide*) take already-parsed values and do no I/O,
so they are unit-tested directly in cadence_test.py (Standard #7 — measured, not vibed).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytz

# --- structural constants -------------------------------------------------------------------------------

CADENCE_STATE_CELL = "AC1"           # calendar worker's Sheet1: the shared cadence-state JSON (this module)
# Bill worker's Bill_Tracker tab: its OWN last-full-run marker (UTC iso). Lives in the tab's RESERVED METADATA
# ZONE (row 1, Z onward), clear of the data columns: at U1 it sat in the next free data column, and the U1
# completeness collision (2026-09-28) plus the co-patron column (which lands at U) both hit it. bill_tracker
# asserts at import that no data column reaches this zone.
BILL_LAST_RUN_CELL = "Z1"

# final_df Origins that carry a CONCRETE, real meeting time (not an administrative/placeholder row). Mirrors
# the _CONCRETE set in calendar_worker.run_calendar_update — keep in sync (both derive "a real meeting").
CONCRETE_ORIGINS = frozenset({"api_schedule", "convene_anchor", "legislation_event"})

ET = pytz.timezone("America/New_York")

# Window shape around a meeting's listed time. Votes/reports post DURING and shortly AFTER a meeting, so the
# window opens a little before (agendas/quorum) and stays open for a tail afterward.
WINDOW_LEAD_MIN = 30
WINDOW_TAIL_MIN = 120
FORWARD_HORIZON_HOURS = 36           # only cache windows this far ahead — comfortably covers the largest
                                     # gap between full runs (the EMPTY baseline is ~3h), so a window is
                                     # always cached before we enter it, with no LIS call needed to notice.
MAX_WINDOWS = 300                    # seatbelt on AC1 size (a Sheets cell caps at 50k chars; 300 spans is
                                     # ~15 KB and far more than a real 36h horizon ever produces post-merge).

# Per-tier minimum interval (MINUTES) between FULL runs. Tier is derived from the meeting windows below.
# Calibrated (pre-push audit #14): the ACTIVE tiers are EQUALIZED across both workers (owner 2026-07-05 —
# bill info like floor votes / committee report outcomes posts DURING a meeting, so it's as time-sensitive
# as the calendar on the 15-min track; running it slower would hide fresh results a lobbyist needs). Only the
# quiet EMPTY floor differs: bill data is static off-calendar, so ~6h there is plenty while the calendar
# holds its ~3h reconciliation baseline.
#   IN_WINDOW  a meeting is happening right now      -> fastest: BOTH ~15 min (every scheduled tick)
#   IDLE       meetings on the forward calendar,      -> medium:  BOTH ~hourly
#              but none active this instant
#   EMPTY      nothing on the forward calendar        -> quiet baseline: calendar ~3h, bill ~6h
#
# The markers record when a full cycle STARTED (its process start, before jitter), not when it ended (since
# 2026-11-02, Codex #270). With two tick sources (GitHub's cron + Cloudflare's dispatch) a duplicate tick can
# queue behind a running cycle and start the moment it ends; measured from the START, it is <12 min after and
# skips, while the next real tick (15 min after) runs -- even when a cycle takes longer than 15 min. So in a
# meeting window there is AT MOST ONE full cycle per 12 minutes, whatever the number of tick sources.
# The calendar's IDLE/EMPTY floors gained 10 min (55->65, 175->185) so start-based timing lands on the same
# 15-min ticks as the old end-based floors: a calendar cycle runs ~8 min (measured 2026-11-02 01:37:52 ->
# 01:45:27 UTC). The bill cycle runs <=3 min, inside one tick, so its floors are unchanged. Off-window LIS
# load is therefore unchanged.
IN_WINDOW_MIN_INTERVAL = 12
CALENDAR_TIER_FLOORS = {"IN_WINDOW": IN_WINDOW_MIN_INTERVAL, "IDLE": 65,  "EMPTY": 185}
BILL_TIER_FLOORS     = {"IN_WINDOW": IN_WINDOW_MIN_INTERVAL, "IDLE": 55,  "EMPTY": 355}

# --- the speed switch (owner 2026-11-16; four speeds 2026-11-18) ------------------------------------------------------
# One word per state in cadence_profiles.json (repo root). Owner 2026-11-18: "once a day should be the longest cadence,
# then a 4 hour version, then a super fast, then an instant — all within the terms and rules."
#   daily    at most one full run per day                (every worker, every tier)
#   4h       at most one full run per 4 hours            (every worker, every tier)
#   fast     the tested activity-correlated cadence      (the tier floors above; was called "normal" — still accepted)
#   instant  every scheduled tick (>= IN_WINDOW_MIN_INTERVAL apart) at all hours outside quiet hours
#   slow     the 2026-11-16 in-between setting (kept so no file breaks)
# The SOURCE's own floor always wins: PA's export updates hourly (instant = hourly), California's pubinfo daily
# (every speed = daily). Quiet hours, jitter, the request cap and conditional fetch apply at every speed.
# Fail direction: a missing/unreadable file or an unknown word -> "fast" (today's tested cadence) + a printed line.
# The site reads the SAME file at build time (web/vite.config.ts) to set its freshness limits; test_states.py pins
# that the two tables agree.
PROFILES_FILE = "cadence_profiles.json"
CALENDAR_SLOW_FLOORS = {"IN_WINDOW": 55, "IDLE": 175, "EMPTY": 355}
BILL_SLOW_FLOORS     = {"IN_WINDOW": 55, "IDLE": 175, "EMPTY": 715}
_ALL = lambda m: {"IN_WINDOW": m, "IDLE": m, "EMPTY": m}   # noqa: E731
SPEED_FLOORS = {"daily": _ALL(1435), "instant": _ALL(IN_WINDOW_MIN_INTERVAL)}
FOUR_HOUR_FLOOR = 235   # "4h" = never more often than every 4 h, and never more often than fast (bill EMPTY stays ~6 h)
# Hours between runs for a job with no tiers (PA, CA). None = every scheduled tick (the job's own cron).
JOB_HOURS = {"daily": 24, "4h": 4, "slow": 6, "fast": None, "instant": None}
# The interval each speed promises, in hours (None = activity-correlated; the site keeps its learned rhythm).
SPEED_INTERVAL_HOURS = {"daily": 24, "4h": 4, "instant": 0.25, "fast": None, "slow": None}
PA_SLOW_HOURS = JOB_HOURS["slow"]
KNOWN_PROFILES = ("daily", "4h", "fast", "instant", "slow")
ALIASES = {"normal": "fast"}


def profile_for(state: str, path: str = None) -> str:
    """This state's speed (one of KNOWN_PROFILES). Never raises; anything unreadable reads "fast" (printed)."""
    import os
    p = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), PROFILES_FILE)
    try:
        with open(p, encoding="utf-8") as f:
            word = str(json.load(f).get(state, "fast")).strip().lower()
    except (OSError, ValueError, AttributeError) as e:
        print(f"⏱️ Speed switch: {PROFILES_FILE} unreadable ({type(e).__name__}) — {state} runs at fast speed")
        return "fast"
    word = ALIASES.get(word, word)
    if word not in KNOWN_PROFILES:
        print(f"⏱️ Speed switch: unknown speed {word!r} for {state} in {PROFILES_FILE} — runs at fast speed")
        return "fast"
    return word


def gap_alert_minutes(profile: str, warn_base: float, crit_base: float) -> tuple:
    """(WARN, CRITICAL) active-hours gap limits for the calendar's "time since the last write" alert, at this speed.

    The alert assumed the fast speed's ~3-hour rhythm (warn 360 / critical 720 active minutes). On the daily speed a
    normal run lands ~24 h after the last one, so it fired CRITICAL "outage" every single day (2026-12-16 and -17,
    owner 2026-12-17: "a ton of red and concerning alerts"). The limits now scale with the speed's own promise, the
    same 1.25x the site uses for its freshness limit: WARN after 1.25 intervals (one run missed), CRITICAL after 2.
    Never LOWER than the base: speeds faster than the base keep today's limits, so a real daytime outage on the fast
    speed still fires exactly as before.
    """
    hours = SPEED_INTERVAL_HOURS.get(profile)
    interval = (hours or 0) * 60
    return max(warn_base, round(1.25 * interval)), max(crit_base, 2 * interval)


def floors_for(worker: str, state: str, path: str = None) -> dict:
    """The tier floors for 'calendar' or 'bill' in this state's current speed."""
    speed = profile_for(state, path)
    print(f"⏱️ Speed switch: {state} {worker} = {speed} ({PROFILES_FILE})")
    if speed in SPEED_FLOORS:
        return SPEED_FLOORS[speed]
    if speed == "slow":
        return CALENDAR_SLOW_FLOORS if worker == "calendar" else BILL_SLOW_FLOORS
    tiers = CALENDAR_TIER_FLOORS if worker == "calendar" else BILL_TIER_FLOORS
    if speed == "4h":
        return {k: max(FOUR_HOUR_FLOOR, v) for k, v in tiers.items()}
    return tiers


# --- low-level parsing (total functions: never raise) ---------------------------------------------------

# --- which ticks are gated -----------------------------------------------------------------------------
# A SCHEDULED tick is gated (quiet hours, cadence floor, jitter); a human "Run Now" is not. Two sources offer
# scheduled ticks: GitHub's own cron (event "schedule") and Cloudflare's cron Worker (worker/index.js), which
# calls workflow_dispatch with the REQUIRED input tick=scheduled because GitHub delivered the `*/15` cron only
# every 4-7 h (measured 2026-11-02). The workflow passes that input as CADENCE_TICK. Fail direction: the input is
# required, so a dispatch that omits it is REJECTED by GitHub (HTTP 422) -- it can never arrive as an ungated
# run; a human must pick "manual" to bypass. Structural (the event name + a choice input), never text.
SCHEDULED_TICK = "scheduled"


def is_scheduled_tick(env) -> bool:
    event = env.get("GITHUB_EVENT_NAME", "")
    return event == "schedule" or (event == "workflow_dispatch" and env.get("CADENCE_TICK", "") == SCHEDULED_TICK)


def _parse_utc(s):
    """ISO string -> tz-aware UTC datetime, or None. Accepts a trailing 'Z' or an explicit offset."""
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        t = s.strip()
        if t.endswith("Z"):
            t = t[:-1] + "+00:00"
        dt = datetime.fromisoformat(t)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _parse_et(s):
    """ET-local ISO string ('YYYY-MM-DDTHH:MM:SS', naive) -> tz-aware ET datetime, or None."""
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        dt = datetime.fromisoformat(s.strip())
        return ET.localize(dt) if dt.tzinfo is None else dt.astimezone(ET)
    except Exception:
        return None


def _et_iso(dt):
    """tz-aware ET datetime -> naive ET wall-clock ISO (no offset suffix; that's how windows are stored)."""
    return dt.astimezone(ET).strftime("%Y-%m-%dT%H:%M:%S")


def parse_marker(s):
    """Public: parse a stored UTC-ISO last-run marker (e.g. Bill_Tracker!U1) -> tz-aware UTC datetime|None."""
    return _parse_utc(s)


def parse_state(raw):
    """Parse the AC1 JSON into {"lfr": datetime|None (UTC), "windows": [(start_et, end_et)], "malformed": bool}.

    TOTAL: never raises. The `malformed` flag distinguishes a genuine LOAD/PARSE FAILURE (a non-empty cell we
    couldn't read) from a LEGITIMATE empty state ("no meetings"), so the two aren't collapsed into one
    sentinel — a persistently unreadable cell stays observable instead of masquerading as "quiet legislature"
    (pre-push audit #15, sentinel collision; Qodo #198). It never changes the RUN decision (both still
    fail-toward-freshness) — the caller just logs the malformed case. An EMPTY/absent cell (first deploy,
    cleared) is NOT malformed; unparseable JSON, a non-dict, a present-but-bad lfr, or any dropped window
    entry IS.
    """
    out = {"lfr": None, "windows": [], "malformed": False}
    if not raw:
        return out                       # empty cell (first deploy / cleared) — expected, not malformed
    try:
        obj = json.loads(raw)
    except Exception:
        out["malformed"] = True          # non-empty cell we couldn't parse at all — a real failure
        return out
    if not isinstance(obj, dict):
        out["malformed"] = True
        return out
    lfr_raw = obj.get("lfr")
    out["lfr"] = _parse_utc(lfr_raw)
    if lfr_raw and out["lfr"] is None:
        out["malformed"] = True          # lfr present but unparseable -> corruption
    win = obj.get("win")
    if win is None:
        pass                             # absent windows == legitimately "no meetings" (not malformed)
    elif isinstance(win, list):
        parsed = []
        for pair in win:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                s = _parse_et(pair[0])
                e = _parse_et(pair[1])
                if s is not None and e is not None and e >= s:
                    parsed.append((s, e))
                else:
                    out["malformed"] = True   # a window entry we had to drop -> corruption
            else:
                out["malformed"] = True
        out["windows"] = parsed
    else:
        out["malformed"] = True          # win present but not a list
    return out


# --- pure decision logic (no I/O — unit-tested in cadence_test.py) ---------------------------------------

def classify_tier(now_et, windows):
    """Which activity tier are we in? PURE.

    windows: iterable of (start_et, end_et) tz-aware ET pairs. now_et: tz-aware ET datetime.
      IN_WINDOW  now falls inside a window (a meeting is active) — regardless of tail.
      IDLE       no active window, but a window still lies ahead (a meeting is coming).
      EMPTY      no window ends at or after now (nothing on the forward calendar).
    """
    upcoming_or_active = [(s, e) for (s, e) in windows if e >= now_et]
    if any(s <= now_et <= e for (s, e) in upcoming_or_active):
        return "IN_WINDOW"
    return "IDLE" if upcoming_or_active else "EMPTY"


def should_run(now_utc, last_full_run_utc, tier, floors):
    """Given elapsed since the last full run and this tier's floor, RUN or SKIP this tick? PURE.

    Returns (run: bool, reason: str). Fail-toward-freshness on every ambiguous input:
      * last_full_run_utc is None (never ran / unreadable cell) -> RUN.
      * last_full_run_utc in the FUTURE (clock skew / bad marker) -> RUN (never let a bad marker trap us
        below the floor forever — same root class as audit #11 side-effect-gating / #15 sentinel).
    """
    floor = floors.get(tier, 0)
    if last_full_run_utc is None:
        return True, f"tier={tier} floor={floor}m: no last-run marker -> RUN (fail-toward-freshness)"
    elapsed_min = (now_utc - last_full_run_utc).total_seconds() / 60.0
    if elapsed_min < 0:
        return True, f"tier={tier}: last-run is {(-elapsed_min):.0f}m in the FUTURE -> RUN (ignore bad marker)"
    if elapsed_min >= floor:
        return True, f"tier={tier} floor={floor}m: {elapsed_min:.0f}m elapsed -> RUN"
    return False, f"tier={tier} floor={floor}m: {elapsed_min:.0f}m elapsed -> SKIP (throttled, quiet legislature)"


def decide(raw_state, now_utc, now_et, floors, last_run_utc=None):
    """High-level gate decision. Returns (run, tier, reason).

    Windows come from `raw_state` (the shared AC1 cell). The last-run marker is `raw_state`'s own `lfr` by
    default (the CALENDAR worker throttles against its own cadence), OR an explicitly-passed `last_run_utc`
    (the BILL worker throttles against ITS own marker but reads the SAME windows). PURE-ish: only the tiny
    string parse; no I/O.
    """
    st = parse_state(raw_state)
    tier = classify_tier(now_et, st["windows"])
    lfr = st["lfr"] if last_run_utc is None else last_run_utc
    run, why = should_run(now_utc, lfr, tier, floors)
    if st["malformed"]:
        # Make a parse failure OBSERVABLE in the caller's log (it never changes the decision — the calendar
        # worker rewrites AC1 every successful cycle, so a malformed cell self-heals on the next run).
        why = "[AC1 MALFORMED — self-heals next cycle] " + why
    return run, tier, why


# --- window construction (calendar worker writes AC1 from final_df) --------------------------------------

def _merge_windows(pairs):
    """Merge overlapping/adjacent (start_et, end_et) pairs into the fewest spans. Input/-output ET-aware."""
    spans = sorted(pairs, key=lambda p: p[0])
    merged = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            if e > merged[-1][1]:
                merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def build_windows(concrete_rows, now_et):
    """Build forward meeting windows from a cycle's concrete-time meeting rows.

    concrete_rows: iterable of (date_str 'YYYY-MM-DD', sorttime 'HH:MM') — the calendar worker's final_df
    rows whose Origin is in CONCRETE_ORIGINS and whose Time is not a placeholder. now_et: tz-aware ET.

    Returns (windows_iso, stats) where windows_iso is a list of [start_iso_et, end_iso_et] (ET-local, naive)
    within FORWARD_HORIZON_HOURS ahead, merged and capped at MAX_WINDOWS. EVERY skip is COUNTED into stats
    (never a silent `continue` — the caller logs the tally, satisfying source-miss visibility): `skipped`
    (unparseable date/time), `dropped_past` (window already elapsed), `dropped_horizon` (beyond the cache
    horizon — a later run recaptures it). A bad row is counted, never crashes cadence.
    """
    horizon_end = now_et + timedelta(hours=FORWARD_HORIZON_HOURS)
    lead = timedelta(minutes=WINDOW_LEAD_MIN)
    tail = timedelta(minutes=WINDOW_TAIL_MIN)
    pairs = []
    parsed = skipped = dropped_past = dropped_horizon = 0
    for date_str, sorttime in concrete_rows:
        dt = _parse_et(f"{str(date_str).strip()}T{str(sorttime).strip()}:00")
        if dt is None:
            skipped += 1                # unparseable date/time — counted, not silent
            continue
        parsed += 1
        start = dt - lead
        end = dt + tail
        if end < now_et:
            dropped_past += 1           # window already fully elapsed — irrelevant (counted)
            continue
        if start > horizon_end:
            dropped_horizon += 1        # beyond the 36 h horizon — a later full run recaptures it (counted)
            continue
        pairs.append((start, end))
    merged = _merge_windows(pairs)[:MAX_WINDOWS]
    windows_iso = [[_et_iso(s), _et_iso(e)] for (s, e) in merged]
    return windows_iso, {"parsed": parsed, "skipped": skipped, "dropped_past": dropped_past,
                         "dropped_horizon": dropped_horizon, "windows": len(windows_iso)}


def serialize_state(now_utc, windows_iso):
    """Build the compact AC1 JSON string from this cycle's START time (UTC; see IN_WINDOW_MIN_INTERVAL) and its
    forward windows. The key stays `lfr` so a cell written before 2026-11-02 still parses."""
    return json.dumps(
        {"lfr": now_utc.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "win": windows_iso},
        ensure_ascii=False, separators=(",", ":"),
    )


# --- the tick gate (going private A1, 2026-11-20) ------------------------------------------------------------------
# WHY: Cloudflare's cron offers both Virginia workers a tick every 15 minutes, and every offer STARTED a GitHub job,
# even though this gate then skips almost all of them (at the "daily" speed, ~190 of ~192 a day). Measured 2026-11-20
# over 28.5 h: the two tick-started workflows plus the sentinel that follows each calendar run were ~9,000 of ~11,000
# billed Actions minutes a month. Free on a public repo; a private repo gets 2,000 (docs/ideas/going_private.md A1).
# HOW: every time this gate decides (run or skip), the worker also works out WHEN the next full cycle could run and
# writes it to the Tick_Gate tab; Cloudflare's tick reads that one tab and starts a job only when one is due.
# The rule stays here, in one place: next_due() asks the SAME classify_tier + should_run, minute by minute, with the
# same quiet hours. Fail direction (worker/ticks.js): a missing, unreadable or stale row -> dispatch as before.
QUIET_START_ET, QUIET_END_ET = 23, 6        # 11pm-6am ET: no scheduled full cycles (both workers' quiet hours)
TICK_GATE_TAB = "Tick_Gate"
TICK_GATE_HEADER = ["Workflow", "NextDueUTC", "WrittenUTC", "Reason"]
TICK_GATE_ROWS = {"calendar_worker.yml": 2, "bill_tracker.yml": 3}   # fixed rows: each worker writes only its own
NEXT_DUE_STEP_MIN = 5                       # resolution; the ticks themselves come every 15 minutes
NEXT_DUE_HORIZON_H = 32                     # the longest floor (daily, 1435 min = 23.9 h) + the 7 h quiet night = 30.9 h


def in_quiet_hours(now_et, start=QUIET_START_ET, end=QUIET_END_ET) -> bool:
    """True inside the daily quiet window (handles a midnight-spanning window and a within-day one). PURE."""
    h = now_et.hour
    return (h >= start or h < end) if start > end else (start <= h < end)


def next_due(raw_state, now_utc, floors, last_run_utc, step_min=NEXT_DUE_STEP_MIN, horizon_h=NEXT_DUE_HORIZON_H):
    """The first instant from now (in `step_min` steps) at which a scheduled tick would run a full cycle: outside
    quiet hours AND past that instant's tier floor since `last_run_utc`. PURE (the windows come from `raw_state`, the
    AC1 cell). `last_run_utc` None -> now, outside quiet hours (fail toward freshness, like should_run). Nothing inside
    the horizon -> now + horizon: a bounded wake-up, never "never"."""
    windows = parse_state(raw_state)["windows"]
    t, end = now_utc, now_utc + timedelta(hours=horizon_h)
    while t < end:
        t_et = t.astimezone(ET)
        if not in_quiet_hours(t_et) and should_run(t, last_run_utc, classify_tier(t_et, windows), floors)[0]:
            return t
        t += timedelta(minutes=step_min)
    return end


def tick_gate_row(workflow, next_due_utc, now_utc, reason):
    """One Tick_Gate row: [workflow, next due (UTC ISO), written (UTC ISO), reason]. PURE."""
    iso = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
    return [workflow, iso(next_due_utc), iso(now_utc), str(reason)[:300]]


def write_tick_gate(spreadsheet, workflow, next_due_utc, now_utc, reason):
    """Write this worker's row of the Tick_Gate tab (I/O; gspread Spreadsheet). Creates the tab on first use. Raises on
    a Sheets error: the CALLER reports it and carries on (a missing row only means Cloudflare dispatches every tick,
    as before). Each worker owns a fixed row, so the two never overwrite each other."""
    import gspread
    row = TICK_GATE_ROWS[workflow]
    try:
        ws = spreadsheet.worksheet(TICK_GATE_TAB)
    except gspread.exceptions.WorksheetNotFound:
        try:
            ws = spreadsheet.add_worksheet(title=TICK_GATE_TAB, rows=10, cols=len(TICK_GATE_HEADER))
        except gspread.exceptions.APIError:
            ws = spreadsheet.worksheet(TICK_GATE_TAB)   # the other worker created it a moment ago
    ws.batch_update([
        {"range": "A1:D1", "values": [TICK_GATE_HEADER]},
        {"range": f"A{row}:D{row}", "values": [tick_gate_row(workflow, next_due_utc, now_utc, reason)]},
    ], value_input_option="RAW")


def lock_test_only():
    """A practice change for the merge lock. It is never merged."""
    return 2
