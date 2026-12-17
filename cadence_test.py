"""Unit tests for cadence.py (LIS-safety guardrail #5). Pure logic, no I/O — runnable with plain python:

    python3 cadence_test.py        # -> prints "ALL N cadence tests passed" or raises

Covers the decision layer AND every fail-toward-safe default (Standard #7: measured, not vibed). No pytest
dependency so it runs anywhere the workers run.
"""
from datetime import datetime, timedelta, timezone

import cadence as c

ET = c.ET
_checks = 0


def ok(cond, msg):
    global _checks
    _checks += 1
    if not cond:
        raise AssertionError(msg)


def et(y, mo, d, h, mi):
    return ET.localize(datetime(y, mo, d, h, mi))


def utc(y, mo, d, h, mi, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)


# --- parse_state: total function, safe empty on garbage; malformed distinguishes failure from empty -------
# EMPTY cell (first deploy / cleared) is NOT malformed — a legitimate "no meetings" state.
for empty in [None, ""]:
    st = c.parse_state(empty)
    ok(st == {"lfr": None, "windows": [], "malformed": False},
       f"empty {empty!r} must be the non-malformed empty state, got {st}")
# Non-empty-but-unreadable IS malformed (a real load/parse failure — audit #15 sentinel distinction).
for bad in ["not json", "[]", "123", '{"win": "nope"}', '{"lfr": 42}']:
    st = c.parse_state(bad)
    ok(st["lfr"] is None and st["windows"] == [] and st["malformed"] is True,
       f"garbage {bad!r} must parse to empty state flagged malformed, got {st}")

st = c.parse_state('{"lfr":"2026-02-09T14:03:11Z","win":[["2026-02-09T08:30:00","2026-02-09T11:00:00"]]}')
ok(st["lfr"] == datetime(2026, 2, 9, 14, 3, 11, tzinfo=timezone.utc), "lfr should parse to UTC")
ok(len(st["windows"]) == 1 and st["windows"][0][0] == et(2026, 2, 9, 8, 30), "window start should parse to ET")
ok(st["malformed"] is False, "a fully valid AC1 is not malformed")
# a window with end < start is dropped; a malformed pair is dropped; good ones survive — AND it's flagged
st = c.parse_state('{"win":[["2026-02-09T11:00:00","2026-02-09T08:30:00"],["x"],["2026-02-09T09:00:00","2026-02-09T10:00:00"]]}')
ok(len(st["windows"]) == 1, f"only the one valid ordered window should survive, got {st['windows']}")
ok(st["malformed"] is True, "dropped window entries must flag malformed (observable), not silently vanish")
# a valid dict with NO win key is legitimately empty, not malformed
ok(c.parse_state('{"lfr":"2026-02-09T14:03:11Z"}')["malformed"] is False, "absent win == no meetings, not malformed")

# --- classify_tier --------------------------------------------------------------------------------------
w = [(et(2026, 2, 9, 8, 30), et(2026, 2, 9, 11, 0))]
ok(c.classify_tier(et(2026, 2, 9, 9, 0), w) == "IN_WINDOW", "inside the span -> IN_WINDOW")
ok(c.classify_tier(et(2026, 2, 9, 8, 0), w) == "IDLE", "before an upcoming span -> IDLE")
ok(c.classify_tier(et(2026, 2, 9, 12, 0), w) == "EMPTY", "after the only span -> EMPTY")
ok(c.classify_tier(et(2026, 2, 9, 9, 0), []) == "EMPTY", "no windows -> EMPTY")
# boundary: exactly at start and exactly at end are inclusive
ok(c.classify_tier(et(2026, 2, 9, 8, 30), w) == "IN_WINDOW", "start boundary inclusive")
ok(c.classify_tier(et(2026, 2, 9, 11, 0), w) == "IN_WINDOW", "end boundary inclusive")

# --- should_run: floors + fail-toward-freshness ---------------------------------------------------------
F = c.CALENDAR_TIER_FLOORS
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), None, "EMPTY", F)
ok(run, "no last-run marker -> RUN (fail-toward-freshness)")
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), utc(2026, 2, 9, 8, 0), "EMPTY", F)   # 240m >= 175
ok(run, "240m elapsed >= EMPTY floor 175 -> RUN")
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), utc(2026, 2, 9, 11, 0), "EMPTY", F)  # 60m < 175
ok(not run, "60m elapsed < EMPTY floor 175 -> SKIP")
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), utc(2026, 2, 9, 11, 0), "IN_WINDOW", F)  # floor 0
ok(run, "IN_WINDOW 60m >= 12m floor -> RUN")
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), utc(2026, 2, 9, 11, 30), "IDLE", F)  # 30m < 55
ok(not run, "30m elapsed < IDLE floor 55 -> SKIP")
run, _ = c.should_run(utc(2026, 2, 9, 12, 0), utc(2026, 2, 9, 13, 0), "EMPTY", F)  # future marker
ok(run, "future last-run marker -> RUN (never trapped below floor)")

# --- build_windows --------------------------------------------------------------------------------------
now = et(2026, 2, 9, 7, 0)
rows = [
    ("2026-02-09", "09:00"),   # forward -> window [08:30, 11:00]
    ("2026-02-09", "10:00"),   # overlaps the above -> merges into one span
    ("2026-02-01", "09:00"),   # fully past -> dropped
    ("2026-02-20", "09:00"),   # beyond 36h horizon -> dropped
    ("bad", "nope"),           # unparseable -> counted, not crash
    ("2026-02-09", ""),        # unparseable time -> counted
]
wins, stats = c.build_windows(iter(rows), now)
ok(stats["parsed"] == 4, f"4 parseable rows expected, got {stats['parsed']}")
ok(stats["skipped"] == 2, f"2 unparseable rows expected, got {stats['skipped']}")
ok(stats["dropped_past"] == 1, f"1 past window expected, got {stats['dropped_past']}")
ok(stats["dropped_horizon"] == 1, f"1 beyond-horizon window expected, got {stats['dropped_horizon']}")
ok(len(wins) == 1, f"the two same-day meetings should MERGE to 1 span, got {len(wins)}: {wins}")
ok(wins[0] == ["2026-02-09T08:30:00", "2026-02-09T12:00:00"], f"merged span wrong: {wins[0]}")

# empty input is fine
wins, stats = c.build_windows([], now)
ok(wins == [] and stats["windows"] == 0, "no rows -> no windows")

# --- round trip: serialize -> parse ---------------------------------------------------------------------
raw = c.serialize_state(utc(2026, 2, 9, 14, 3, 11), [["2026-02-09T08:30:00", "2026-02-09T11:00:00"]])
back = c.parse_state(raw)
ok(back["lfr"] is not None and len(back["windows"]) == 1, "round-trip should survive parse")

# --- decide: calendar (own lfr) vs bill (own marker, shared windows) ------------------------------------
raw = c.serialize_state(utc(2026, 2, 9, 8, 55), [["2026-02-09T08:30:00", "2026-02-09T11:00:00"]])
# calendar tick at 09:00 ET / 14:00 UTC, lfr in cell = 08:55 UTC -> IN_WINDOW floor 0 -> RUN
run, tier, _ = c.decide(raw, utc(2026, 2, 9, 14, 0), et(2026, 2, 9, 9, 0), c.CALENDAR_TIER_FLOORS)
ok(run and tier == "IN_WINDOW", f"calendar in-window -> RUN/IN_WINDOW, got {run}/{tier}")
# bill worker EQUALIZED in-window (owner 2026-07-05): IN_WINDOW floor 0, same as calendar — even 20m after
# its own last run it RUNS (the 15-min track), so fresh floor votes / report outcomes aren't held back.
run, tier, _ = c.decide(raw, utc(2026, 2, 9, 14, 0), et(2026, 2, 9, 9, 0),
                        c.BILL_TIER_FLOORS, last_run_utc=utc(2026, 2, 9, 13, 40))
ok(run and tier == "IN_WINDOW", f"bill in-window is equalized (floor 0) -> RUN, got {run}/{tier}")
# ...but a bill EMPTY tick 30m after its last run still SKIPS (6h floor) — quiet-legislature throttle intact.
run, tier, _ = c.decide(c.serialize_state(utc(2026, 7, 4, 12, 0), []),
                        utc(2026, 7, 4, 12, 30), et(2026, 7, 4, 8, 30),
                        c.BILL_TIER_FLOORS, last_run_utc=utc(2026, 7, 4, 12, 0))
ok(not run and tier == "EMPTY", f"bill empty 30m<6h floor -> SKIP, got {run}/{tier}")
# bill worker off-season (empty windows), last run 7h ago -> EMPTY floor 355 -> RUN
raw_empty = c.serialize_state(utc(2026, 7, 4, 12, 0), [])
run, tier, _ = c.decide(raw_empty, utc(2026, 7, 4, 19, 0), et(2026, 7, 4, 15, 0),
                        c.BILL_TIER_FLOORS, last_run_utc=utc(2026, 7, 4, 12, 0))
ok(run and tier == "EMPTY", f"bill empty 7h -> RUN/EMPTY, got {run}/{tier}")

# --- which ticks are gated (GitHub cron, or Cloudflare's dispatch with tick=scheduled) -------------------
ok(c.is_scheduled_tick({"GITHUB_EVENT_NAME": "schedule"}), "GitHub cron tick is gated")
ok(c.is_scheduled_tick({"GITHUB_EVENT_NAME": "workflow_dispatch", "CADENCE_TICK": "scheduled"}),
   "Cloudflare dispatch (tick=scheduled) is gated like the cron")
ok(not c.is_scheduled_tick({"GITHUB_EVENT_NAME": "workflow_dispatch", "CADENCE_TICK": "manual"}), "human Run Now bypasses")
ok(not c.is_scheduled_tick({"GITHUB_EVENT_NAME": "workflow_dispatch"}), "a dispatch with no tick (Backfill Burst) bypasses")
ok(not c.is_scheduled_tick({"GITHUB_EVENT_NAME": "push", "CADENCE_TICK": "scheduled"}), "tick only counts on workflow_dispatch")
ok(not c.is_scheduled_tick({}), "local run (no event) bypasses, as before")

# --- two tick sources, at most one full cycle per 12 min in a window (Codex #270) ---------------------------
# markers are cycle STARTS. A duplicate tick queued behind a cycle that started 8 min ago -> SKIP.
run, _ = c.should_run(utc(2026, 2, 9, 14, 8), utc(2026, 2, 9, 14, 0), "IN_WINDOW", c.CALENDAR_TIER_FLOORS)
ok(not run, "duplicate tick 8m after the cycle started -> SKIP in a window")
# the next real tick, 15 min after the last start -> RUN (the 15-min track in a meeting is kept)
run, _ = c.should_run(utc(2026, 2, 9, 14, 15), utc(2026, 2, 9, 14, 0), "IN_WINDOW", c.BILL_TIER_FLOORS)
ok(run, "next real tick 15m after the last start -> RUN")
# a 19-min cycle: the :15 tick queues and starts at :19 -> 19m since the last START -> RUN (not starved)
run, _ = c.should_run(utc(2026, 2, 9, 14, 19), utc(2026, 2, 9, 14, 0), "IN_WINDOW", c.CALENDAR_TIER_FLOORS)
ok(run, "a long cycle never starves the next tick (19m since start -> RUN)")
# off-window grid unchanged: calendar started 12:00, ran ~8 min; old end-based 175 floor first ran at the 15:15
# tick; start-based 185 does too (15:00 SKIP, 15:15 RUN)
ok(not c.should_run(utc(2026, 7, 4, 15, 0), utc(2026, 7, 4, 12, 0), "EMPTY", c.CALENDAR_TIER_FLOORS)[0]
   and c.should_run(utc(2026, 7, 4, 15, 15), utc(2026, 7, 4, 12, 0), "EMPTY", c.CALENDAR_TIER_FLOORS)[0],
   "calendar EMPTY: same 15-min tick as before (15:00 skip, 15:15 run)")

# --- the speed switch (cadence_profiles.json, owner 2026-11-16) -------------------------------------------------------
import json as _json, os as _os, tempfile as _tf
_d = _tf.mkdtemp(); _f = _os.path.join(_d, "p.json")
def _w(obj):
    with open(_f, "w") as fh: fh.write(obj if isinstance(obj, str) else _json.dumps(obj))
_w({"VA": "slow", "PA": "normal"})
ok(c.floors_for("calendar", "VA", _f) == c.CALENDAR_SLOW_FLOORS and c.floors_for("bill", "PA", _f) == c.BILL_TIER_FLOORS,
   "VA slow -> slow floors; PA normal -> normal floors")
_w({"VA": "turbo"}); ok(c.profile_for("VA", _f) == "fast", "unknown word -> fast (printed), never a guess")
_w("{not json"); ok(c.profile_for("VA", _f) == "fast", "unreadable file -> fast")
ok(c.profile_for("VA", _os.path.join(_d, "missing.json")) == "fast", "missing file -> fast")
_w({"VA": "normal"}); ok(c.profile_for("VA", _f) == "fast", "the old word 'normal' still reads as fast")
ok(c.profile_for("VA") in c.KNOWN_PROFILES and c.profile_for("PA") in c.KNOWN_PROFILES, "the committed file parses for both states")
# slow floors stay on the 15-min grid from the cycle start: an in-window cycle at 14:00 -> 14:45 skip, 15:00 run
ok(not c.should_run(utc(2026, 2, 9, 14, 45), utc(2026, 2, 9, 14, 0), "IN_WINDOW", c.CALENDAR_SLOW_FLOORS)[0]
   and c.should_run(utc(2026, 2, 9, 15, 0), utc(2026, 2, 9, 14, 0), "IN_WINDOW", c.CALENDAR_SLOW_FLOORS)[0],
   "slow in a window: hourly (14:45 skip, 15:00 run)")
ok(all(c.CALENDAR_SLOW_FLOORS[k] >= c.CALENDAR_TIER_FLOORS[k] and c.BILL_SLOW_FLOORS[k] >= c.BILL_TIER_FLOORS[k]
       for k in c.CALENDAR_TIER_FLOORS), "slow is never faster than normal, tier by tier")

# --- four speeds (owner 2026-11-18): daily is the longest, then 4h, then fast, then instant -----------------------
_w({"VA": "daily", "PA": "4h", "CA": "instant"})
ok(c.floors_for("bill", "VA", _f) == c.SPEED_FLOORS["daily"] and c.floors_for("calendar", "VA", _f) == c.SPEED_FLOORS["daily"],
   "daily: both VA workers share one daily floor")
ok(c.floors_for("bill", "CA", _f) == {k: c.IN_WINDOW_MIN_INTERVAL for k in c.BILL_TIER_FLOORS},
   "instant: every tier at the 12-min minimum (never faster than the in-window floor)")
# daily: a cycle that started 09:03 skips at 08:45 next day, runs at 09:00 next day (floor 1435 min = 23 h 55 m)
ok(not c.should_run(utc(2026, 2, 10, 8, 45), utc(2026, 2, 9, 9, 3), "IN_WINDOW", c.SPEED_FLOORS["daily"])[0]
   and c.should_run(utc(2026, 2, 10, 9, 0), utc(2026, 2, 9, 9, 3), "IN_WINDOW", c.SPEED_FLOORS["daily"])[0],
   "daily: once a day even inside a meeting window (08:45 next day skip, 09:00 run)")
_w({"VA": "4h"}); f4 = c.floors_for("calendar", "VA", _f)
ok(not c.should_run(utc(2026, 2, 9, 12, 45), utc(2026, 2, 9, 9, 0), "IN_WINDOW", f4)[0]
   and c.should_run(utc(2026, 2, 9, 13, 0), utc(2026, 2, 9, 9, 0), "IN_WINDOW", f4)[0],
   "4h: every 4 hours even in a meeting (12:45 skip, 13:00 run)")
order = ["daily", "4h", "fast", "instant"]
fl = {"daily": c.SPEED_FLOORS["daily"], "4h": c.floors_for("bill", "VA", _f), "fast": c.BILL_TIER_FLOORS, "instant": c.SPEED_FLOORS["instant"]}
ok(all(fl[a][k] >= fl[b][k] for a, b in zip(order, order[1:]) for k in c.BILL_TIER_FLOORS),
   "speeds are ordered: daily >= 4h >= fast >= instant, tier by tier")
ok(c.JOB_HOURS["daily"] == 24 and c.JOB_HOURS["4h"] == 4 and c.JOB_HOURS["fast"] is None and c.JOB_HOURS["instant"] is None,
   "jobs with no tiers: daily 24 h, 4h 4 h, fast/instant every tick")
ok(all(c.profile_for(st) in c.KNOWN_PROFILES for st in ("VA", "PA", "CA", "NY")), "the committed file parses for every state")

# --- tick gate: next_due (going private A1, 2026-11-20) --------------------------------------------------------------
daily = c.SPEED_FLOORS["daily"]
now10 = utc(2026, 11, 20, 15, 0)                       # 10:00 ET (EST, UTC-5)
ok(c.next_due("", now10, daily, now10) == now10 + timedelta(minutes=1435), "daily: just ran -> next due one floor later")
ok(c.next_due("", now10, daily, None) == now10, "no marker -> due now (fail toward freshness)")
ok(c.next_due("", utc(2026, 11, 20, 8, 0), daily, None) == utc(2026, 11, 20, 11, 0),
   "3am ET with no marker -> due when quiet hours end (6am ET)")
ok(c.next_due("", utc(2026, 11, 20, 4, 30), daily, utc(2026, 11, 20, 4, 30)) == utc(2026, 11, 21, 11, 0),
   "a floor that ends inside quiet hours -> due at 6am ET")
ok(c.next_due("", utc(2026, 11, 20, 3, 0), daily, utc(2026, 11, 20, 3, 0)) == utc(2026, 11, 21, 2, 55),
   "a floor that ends at 9:55pm ET -> due then (before quiet hours)")
meeting = c.serialize_state(now10, [["2026-11-20T09:30:00", "2026-11-20T12:00:00"]])
fast = c.CALENDAR_TIER_FLOORS
ok(c.next_due(meeting, now10, fast, now10) == now10 + timedelta(minutes=15),
   "fast speed inside a meeting window -> the next 15-minute tick (12-minute floor)")
ok(c.next_due(meeting, utc(2026, 11, 20, 17, 30), fast, utc(2026, 11, 20, 17, 30)) ==
   utc(2026, 11, 20, 17, 30) + timedelta(minutes=185), "after the last meeting window -> the EMPTY floor (185 min)")
huge = {"IN_WINDOW": 99999, "IDLE": 99999, "EMPTY": 99999}
ok(c.next_due("", now10, huge, now10) == now10 + timedelta(hours=c.NEXT_DUE_HORIZON_H),
   "nothing inside the horizon -> a bounded wake-up, never 'never'")
ok(c.next_due("{bad json", now10, daily, None) == now10, "a malformed AC1 still answers (no windows, fail toward freshness)")
ok(c.in_quiet_hours(et(2026, 11, 20, 23, 0)) and c.in_quiet_hours(et(2026, 11, 20, 5, 59)), "23:00 and 05:59 ET are quiet")
ok(not c.in_quiet_hours(et(2026, 11, 20, 6, 0)) and not c.in_quiet_hours(et(2026, 11, 20, 22, 59)), "06:00 and 22:59 ET are not")
ok(c.in_quiet_hours(et(2026, 11, 20, 2, 0), start=1, end=5) and not c.in_quiet_hours(et(2026, 11, 20, 6, 0), start=1, end=5),
   "a within-day quiet window also works")
ok(c.tick_gate_row("bill_tracker.yml", now10, now10, "x" * 400) ==
   ["bill_tracker.yml", "2026-11-20T15:00:00Z", "2026-11-20T15:00:00Z", "x" * 300], "row shape, UTC ISO, reason capped")
ok(set(c.TICK_GATE_ROWS) == {"calendar_worker.yml", "bill_tracker.yml"} and len(set(c.TICK_GATE_ROWS.values())) == 2,
   "one fixed row per ticked workflow")

ok(c.next_due("", now10, daily, now10 - timedelta(hours=25)) == now10,
   "the gate row uses the LAST SUCCESSFUL marker: a due cycle that then fails stays due, so the next tick retries (Codex #279)")
ok(c.TICK_GATE_HEADER == ["Workflow", "NextDueUTC", "WrittenUTC", "Reason"],
   "Tick_Gate header pinned as literals: worker/ticks.js reads exactly these (pinned the same way in test_ticks.mjs)")
ok(c.TICK_GATE_TAB == "Tick_Gate", "tab name pinned (worker/ticks.js TICK_GATE_TAB)")
# Gap alert at each speed (owner 2026-12-17: the daily speed fired CRITICAL "outage" on every normal run).
ok(c.gap_alert_minutes("daily", 360, 720) == (1800, 2880), "daily: WARN after 1.25 days, CRITICAL after 2 (active minutes)")
ok(c.gap_alert_minutes("daily", 360, 720)[0] > 1440, "daily: a normal run 24 h later stays silent")
for sp in ("fast", "slow", "instant", "4h"):
    ok(c.gap_alert_minutes(sp, 360, 720) == (360, 720), f"{sp}: today's limits unchanged (a daytime outage still fires)")
ok(c.gap_alert_minutes("not-a-speed", 360, 720) == (360, 720), "an unknown speed keeps the base limits (never silenced)")
print(f"ALL {_checks} cadence tests passed")
