---
tags: [architecture, trust, health, multi-state, breaker, virginia, pennsylvania, california, new-york]
updated: 2026-12-29
status: active
answers: what stops a job from publishing a partial or smaller bill list
---

# Publish breaker: a bill list never shrinks inside its session

The PREVENTION half of forward-looking health. [[architecture/shape_watch]] *detects* a published tab that stopped
looking like itself, one guard run after the fact. This breaker stops the most common shape of that failure from
ever reaching the site: a bill job that would replace the published list with a **smaller list in the same
session**. Standard #2: on anomalous data, stop and alert, don't write bad data.

Code: `publish_breaker.py` (pure `judge`, plus `read_prior` and `hold`). Wired into every state's bill job:
`bill_tracker.py` (VA), `pa_bill_tracker.py`, `ca_bill_tracker.py`, `ny_bill_tracker.py`.

> **2026-12-29:** a new session also waits when the finished one could not be saved first (`publish_held.kind` = `session_not_saved`, [[architecture/session_archive]]).

## Measured before building
Every state's `Metrics_History`, read 2026-12-19: about 200 publishes (VA 89 since 2026-11-03, PA 90 since
2026-11-01, CA 20 since 2026-11-18). **Inside one session the published bill count never went down.** The three
drops on record were all session changes:

| Date | State | Count | What it was |
|---|---|---|---|
| 2026-12-10 | VA | 3,645 → 3,512 | session read backwards, 20261 → 20251 (audit #163) — a fault |
| 2026-12-14 | CA | 5,040 → 140 | new session 20252026 → 20272028 — legitimate |
| 2026-12-15 | VA | 3,645 → 501 | new session 20261 → 20271 — legitimate |

So a shrink within a session is a fault (truncated feed, partial download, a parse that dropped rows), and a session
that goes backwards is a fault. A forward session change is the only legitimate drop.

## The rule (`judge(prior, session, count, state, today, new_bills, published)`)
The job reads the payload of the tab it is about to replace (its own completeness cell: VA/PA/CA `AA1`, NY `R1`).

| Prior payload says | This run | Decision |
|---|---|---|
| nothing / unparsable / no session or count | anything | publish; WARN if the tab already held bills |
| same session | every published bill is still listed | publish (`ok`) |
| same session, count N | bills missing and count < N, runs 1 and 2 | **HOLD** `missing`: a short read usually heals itself |
| same session | bills missing on run 3 or later, or while the list still grows | publish the fresh rows **plus the last row of every missing bill**; `publish_held_runs` keeps counting (Health limit 0) until the source lists them |
| session S | a session that cannot have begun (`session_gate.py`), or not a code of that state | **HOLD** `session_not_open` |
| session S | a later session with no bill yet | **HOLD** `session_empty` |
| session S that cannot have begun (a wrong reading) | a session that has | publish: the right one is back at once |
| session S | a later session that has begun and holds a bill | publish (`new session`), on the first run |
| session S | an earlier session | **HOLD** `session_backwards`, never un-sticks |

**When a site must have moved** (`session_gate.due`, one Health row per state, "The site is on the current session"): the day after its legislature convenes by law: Virginia the second Wednesday of January, Pennsylvania the first Tuesday of January,
California the first Monday of December, New York the Wednesday after January's first Monday.

**When a session can have begun** (each rule is early on purpose, so a real session is never late): Virginia January 1 of the year before
(prefiling opened 2024-07-15, 2025-11-17, 2026-07-20); Pennsylvania December 1 before (first action of all nine sessions 2009-2025: January 1-7);
California December 1 before (convenes the first Monday of December); New York January 1. A new state must write its own rule or its job stops.

Session values compare as text only when the same length (VA `20271`, PA `2025_0`, CA `20272028`, NY year `2025`,
which NY's payload stores as an int under `session_year`; `judge(..., session_key="session_year")`).

## What a hold does
- **No row is written.** The published list stays exactly as it was.
- The payload cell is rewritten in one single-cell write as the PRIOR payload plus `publish_held` (kind, counts,
  run number, reason, time), `publish_held_runs` and `publish_breaker`. The payload therefore still describes the
  rows on screen, and the un-stick count survives to the next run.
- **Nothing else built from that run publishes either** (Codex #317): VA skips `Action_Where` and `Bill_Summaries`
  (`write_bill_tracker` returns `published=False` and `run_bill_tracker` stops after flushing its alerts); PA and CA
  skip the calendar, `Action_Where` and the committee roster. A run whose bill list is anomalous is suspect as a whole,
  and summaries are looked up by bill id alone, so a fresh summaries tab beside held rows would show another
  session's text on a reused id. The Legislators directory (Open States, a separate source) and the heartbeat still
  publish. NY writes only its bill tab.
- An alert: VA `_alert("CRITICAL","DATA_ANOMALY")` (Bug_Logs) and its bill tick is skipped; PA/CA an `::error::`
  line plus the heartbeat key; NY `_alert` CRITICAL (Slack).
- Health: a counted row `publish_held_runs`, limit 0 — VA's "held" instrument, PA/CA intake row "Runs held back:
  the bill list shrank within its session". A hold turns Health red; it clears on the first published run.

## Why it un-sticks on its own
Pre-push #11: a gate that can stay true must not be the only path to recovery. If a legislature really does remove
bills mid-session (never seen, but possible), the same lower count arrives run after run. Three identical runs is
taken as real and published, with the acceptance recorded. Cost of a real removal: two runs of delay. Cost of a
truncated feed without the breaker: a site missing bills until someone notices. A backwards session has no
un-stick because it cannot be legitimate; a person looks.

## Known limits
- It only judges the COUNT. A same-size list with wrong contents passes; that is [[architecture/shape_watch]]'s
  and the outside checks' job.
- A partial run that is *larger* than the last one passes (it cannot be a shrink).
- Calibration read-back: the first in-session weeks (VA from 2027-01-13) are the first real test. If a hold fires
  on healthy operation, pre-push #14 says treat it as a calibration bug, not a transient.

Related: [[architecture/state_health]], [[architecture/shape_watch]], [[failures/assumptions_audit]] #163.
