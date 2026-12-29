---
tags: [architecture, calendar, pipeline, worker]
updated: 2026-09-28
status: active
answers: how does the calendar get built | how does the calendar pick a meeting time
---

# Calendar Worker Pipeline Architecture


## Where bill actions come from while HISTORY.CSV is frozen
HISTORY.CSV stopped on 2026-07-30 ([[state/open_anti_patterns]] #22). `fill_history_from_bill_events` adds the actions it lacks from the `Bill_Events` tab the bill job keeps, with no request to LIS. If the file moves again its rows win.
On those rows LIS's action code names the committee, and what the action points at names where the bill went. Alarms: bills whose newest action on
their own page is missing here (`calendar_actions_behind`), a recent day a chamber met with no action by it (`calendar_floor_days_silent`), bills LIS's fields don't place (`bills_place_unknown`), and committee votes on bills we never
listed for that meeting (`meetings_unlisted`). Evidence: [[testing/va_two_sources]].

## Data Flow

```
LIS Session API -> get_active_session_info() -> ACTIVE_SESSION code
                                              -> test_start_date / test_end_date

LIS Committee API -> build_committee_code_map() -> COMMITTEE_CODE_MAP (runtime)
                                                -> LOCAL_LEXICON (derived)
                                                -> PARENT_MAP (ParentCommitteeID)

Google Sheets API_Cache -> api_schedule_map (historical)
                        -> convene_times (historical)

LIS Schedule API -> build_time_graph() -> resolved_parent_map  {(date, name): "HH:MM"}
                 -> api_schedule_map (live, merged with cache)
                 -> convene_times (live)
                 -> agenda URLs -> extract_rogue_agenda() -> bill lists
                    (Agenda_Cache: settled >2d-old meetings served from cache,
                     skip fetch+PDF-parse; recent/future always re-parse —
                     speed audit 2026-06-15, [[failures/assumptions_audit]] #89)

Azure Blob DOCKET.CSV -> docket_memory (date -> bill -> committees)
Azure Blob HISTORY.CSV -> Sequential Turing Machine:
                          - resolve_committee_from_refid() [Phase 1: structural]
                          - LOCAL_LEXICON matching [Phase 2: text fallback]
                          - bill_locations state machine
                          - find_api_schedule_match() [time resolution]
                          -> master_events

master_events -> noise filter -> journal collapse -> dedup -> viewport slice -> Sheet1
             -> new_cache_entries -> API_Cache
```

## Committee Resolution Priority
1. **History_refid** (structural primary key) - COMMITTEE_CODE_MAP lookup
2. **LOCAL_LEXICON** (text-based fallback) - alias matching against outcome text
3. **bill_locations** memory (state machine) - where the bill was last seen

## Time Resolution Priority
1. **Exact match** in api_schedule_map (date + normalized committee name) → `Origin=api_schedule`
2. **Parent fallback** (subcommittee inherits parent time via ParentCommitteeID) → `Origin=api_schedule`
3. **Hint matching** (derive_room_hints from outcome text like "placed on X agenda") → `Origin=api_schedule`
4. **Substring matching** (partial name overlap) → `Origin=api_schedule`
5. **Convene time** (Floor actions inherit chamber convene time) → `Origin=convene_anchor`
6. **LegislationEvent API fallback** (PR-C3) — non-Floor rows where steps 1-4 found no concrete time hit `_resolve_via_legislation_event_api()`. Two-step LIS lookup (`LegislationVersion` → `LegislationEvent`) returns `EventDate` with minute precision for the bill's action on that date, even when the Schedule API has no entry for the parent committee. → `Origin=legislation_event`. See "Secondary Time Source via LegislationEvent (PR-C3)" below.
7. **No match** → `Time="⏱️ [NO_SCHEDULE_MATCH]"`, `Origin=journal_default` (or `"⏱️ [NO_CONVENE_ANCHOR]"` / `Origin=floor_miss` for Floor actions that couldn't resolve via convene).

Every `master_events` row carries an `Origin` column (added in PR-A). This is the provenance field that survives the Journal→Ledger rename so downstream (X-Ray Section 0) can distinguish silent defaults from concrete sources. See [[workflow/source_miss_visibility]].

### `build_time_graph` — the `SortTime` resolver (DATE-AWARE, 2026-07-02)
`build_time_graph(schedules)` produces `resolved_parent_map`, the per-meeting `SortTime` (intra-day ordering key; the DISPLAYED `Time` stays LIS's verbatim string). LIS publishes many committee/subcommittee times **only as prose** ("½ hour after adjournment of the House", "Immediately upon adjournment of the House Appropriations Committee", "Immediately after the Transportation & Public Safety Subcommittee") — a transitive within-day dependency. The resolver:
- **Resolves each DAY independently** and keys the output `{(date_str, name): "HH:MM"}` (`_resolve_one_day`). Before 2026-07-02 it was NAME-keyed with no date, so a committee's 27 dated meetings collapsed to one value and a single "house adjourned" clock stood in for all 443 dates — the relative chains were mis-sorted (assumptions_audit #95, [[ideas/calendar_chain_ordering]] §8). The caller (the live-Schedule loop in `run_calendar_update`) looks up `(date_str, owner_lower)` with the SAME whitespace-collapsed lower-casing.
- **Honors every published clock exactly.** A concrete `ScheduleTime` always wins (even when the same name also has a relative entry that day) — the resolver never re-derives a time LIS published. Validated offline: 0 of 2,889 published-clock `(date,name)` keys resolve to a derived time (`tools/edge_case_replay/validate_relative_chains.py`).
- **Anchors a committee reference to the committee, not the floor.** `_committee_parent` matches "adjournment of the House **Appropriations Committee**" to that day's Appropriations node (so a subcommittee sorts after its parent), reserving the published "[chamber] adjourned" floor clock for BARE chamber references. A zero-offset ("immediately") child is nudged +1 min past its resolved parent so a transitive A→B→C chain stays strictly ordered. Front-end needs no change — `web/src/data/calendar.ts toMinutes()` already sorts by `SortTime`.
- **[REVERTED 2026-07-11 — §9d, not in production; regressed `meeting_unsourced`, see [[../failures/assumptions_audit#101]].]** Matches on the token MULTISET, and refuses on a tie (§9d). LIS names a subcommittee by repeating the distinctive word ("…Natural Resources **Agriculture** Subcommittee"), which a token *set* collapses into its own parent's name; a multiset keeps them apart. Where the reference is a bare ordinal ("Subcommittee #2") it is read as a **self-lineage** reference and scoped to the referring node's committee. If two candidates still tie, the resolver **refuses** and the row stays unresolved — honest-absent over plausible-wrong (Standard #3). See assumptions_audit #100/#101.
- **[REVERTED 2026-07-11 — §9 anchor ladder, not in production; see [[../failures/assumptions_audit#101]].]** Anchor ladder for IMPLICIT anchors (§9). Three strictly-additive rungs run only after every rung above returns `None`, so no already-resolved row can move: (5) sibling token-overlap, (6) `"full committee"` → the node's own parent from its `Parent - Sub` name, (7) a phrase naming **no** body at all → its own chamber's floor marker, picking adjourned-vs-recessed by the phrase's verb. Rung 7 is guarded: a phrase that names a body nobody matched must never fall through to the floor. `ANCHOR_RUNG_COUNTS` reports which rung placed each row, and `anchor_unresolved` is the drift canary.
- **Residual: 1/450 rows.** `2025-02-22 house convenes` points at *"the Recess of the 2024 Special Session I"* — a prior session with no node in that day's graph. Correctly refused. `TimeClass` marks it `relative_unresolved` and the front-end renders it as unplaceable rather than guessing.

## Sheet1 Schema (worker output)
11 columns: `Date | Time | SortTime | Status | Committee | Bill | Outcome | AgendaOrder | Source | Origin | DiagnosticHint`.

The `Origin` column was added in PR-A. Enumerated values: `api_schedule`, `convene_anchor`, `legislation_event` (PR-C3), `journal_default`, `floor_miss`, `admin_default` (PR-C7.1g), `sibling_meeting` (PR-C7.1j), `scheduled_future` (PR-FC1 — registered, no producer yet), `executive_default` (PR-C8.4b — action-required governor action; surfaces under 🏛️ Governor), `derived_standing` (#76 — the flagged last-resort ASSUMED time, e.g. SJ209→5:34 PM; carries a real clock time), `system_alert`, `system_metrics`. `admin_default` is a journal_default row the structural router classified `route=="admin"` whose time recovery was deliberately skipped (no wrong document-batch timestamp); it collapses into 📋 Ledger Updates like journal_default/floor_miss but does NOT count `unsourced_journal` (it's structurally administrative, not merely unmatched). **NB (2026-07-03):** the per-row `TIMING_LAG` WARN the `journal_default` block once emitted was DROPPED — a no-schedule-match deferral to Ledger is a routine disposition, not an anomaly (Standard #8); it floods the operator feed and the only genuine anomaly (a MEETING action without a time) is tracked separately by I4/`meeting_unsourced`. Rows stay visible via the `[NO_SCHEDULE_MATCH]` marker + `diagnostic_hint` + the `unsourced_journal` counter. `sibling_meeting` is a timeless meeting-routed *secondary* split-action row (e.g. "Rereferred to Y" — LIS HISTORY splits this off from the combined "Reported from X and rereferred to Y" committee vote) that **inherited** the Time/SortTime/Committee of a same-`(Bill, Date)` resolved committee/floor meeting, applied only when that meeting time is unambiguous; it carries a real time (concrete source for I3) and does NOT collapse to Ledger. One `SYSTEM_METRICS` row per run carries a JSON-encoded snapshot of the source-miss counters (`total_processed`, `sourced_api`, `sourced_convene`, `sourced_legislation_event`, `unsourced_journal`, `unsourced_anchor`, `dropped_ephemeral`, `dropped_noise`, `floor_anchor_miss`, `legislation_event_attempted`, `legislation_event_recovered`). X-Ray Section 0 parses this row to render the denominator.

The `DiagnosticHint` column was added in PR-B. Populated ONLY for rows where `Origin in {journal_default, floor_miss}`; empty string otherwise. Value format: `loc='<bill_locations[bill]>'; api_<date>=[<committee>@<time>; ...]` (nearest-3 same-chamber Schedule API candidates for that date, or `<none>`). Pure measurement — no classification impact. See [[workflow/source_miss_visibility]] and [[failures/gemini_review_patterns]] #37.

## Key Design Decisions
- Calendar subsystem is separate from v2_shadow_test to allow independent perfection
- API_Cache provides resilience when LIS API is offline
- Mismatch detection catches state machine errors without stopping processing
- Noise filtering happens AFTER state machine updates (so memory stays correct)
- Ledger-Updates collapse happens BEFORE dedup (so phantom committees merge properly) and gates off the `Origin` column, not the Time string, so provenance survives the rename (PR-A)
- Viewport slice exempts `Origin in {system_alert, system_metrics}` from the `scrape_start..scrape_end` window so meta rows (stamped with the run timestamp, not investigation dates) actually reach Sheet1 (PR-B, see [[failures/gemini_review_patterns]] #36)

## Write-Time Safety Rails (PR-C1)

All bill-row writes into `master_events` pass through a single closure,
`_append_event()`, defined inside `run_calendar_update()`. The chokepoint
enforces four invariants:

| # | Invariant | Failure mode |
|---|-----------|--------------|
| I1 | Schema completeness — all 11 columns present | fill missing with `""`, push `DATA_ANOMALY / CRITICAL` alert |
| I2 | `Origin` in `{api_schedule, convene_anchor, legislation_event, journal_default, floor_miss, admin_default, sibling_meeting, scheduled_future, executive_default, derived_standing, system_alert, system_metrics}` (the live `_VALID_ORIGINS`) | push `DATA_ANOMALY / CRITICAL` alert (row is not rewritten — downstream must handle visibly). **NB: `derived_standing` was added 2026-06-25 — it was emitted in production but omitted from the set, so the lone SJ209 row tripped a FALSE I2 every cycle (the persistent `invariant_violations=1`).** |
| I3 | Concrete-source Origins (`api_schedule` / `convene_anchor` / `legislation_event` / `sibling_meeting`) cannot carry a `⏱️ [NO_*]` Time | push `DATA_ANOMALY / CRITICAL` alert |
| I4 | Telemetry counter `meeting_unsourced` (no invariant) — outcome contains a meeting verb AND Origin is unsourced | increment counter; fed to the circuit breaker |

Rows are NEVER dropped by the chokepoint. Visibility beats silence; the
mass-violation circuit breaker downstream watches the rate. Violations and
the meeting-verb counter both surface through the existing `SYSTEM_METRICS`
row (X-Ray Section 0 renders them alongside the prior counters).

### Mass-Violation Circuit Breaker

Just before the whole-sheet replace (`sheet_replace.replace_tab`, ONE request since assumptions_audit #179; it was `clear()` + `update()`), the worker evaluates:

- `violation_rate > 10%` (invariants / **`rows_appended`** — see Counter schema below; review-fix from Gemini)
- OR `invariant_violations >= 50`
- OR **`meeting_unsourced_delta > 25`** (regression vs `Sheet1!Y2` rolling baseline; only active when `last_known_good > 0`) — PR-C7.0.4
- OR **`meeting_unsourced > 500`** (catastrophic absolute floor; always active) — PR-C7.0.4

The `meeting_unsourced` check was originally an absolute threshold of 50
(set against a pre-PR-C7 crossover-week baseline of ~9). PR-C7 changed
the metric's distribution: every `journal_default` row now attempts
LegEvent recovery, recoverable rows drop out, **structurally
non-recoverable rows stay** (X-Ray classifier false positives like
`Governor's Recommendation` matching the substring `recommend`). The
post-PR-C7 steady-state floor is ~150 — well above the old absolute
threshold, which froze Sheet1 for 3+ days. PR-C7.0.4 replaced the
absolute check with a **delta-vs-rolling-baseline** check (`Y2`)
plus a catastrophic absolute floor:

- Steady state at 150: delta=0 → breaker passes → Sheet1 updates
- Real regression spike (delta>25): breaker still trips
- PR-C7.1 improvement (e.g., 150 → 30): Y2 ratchets down on the
  successful cycle, locking in the new floor automatically
- Catastrophic spike (>500): absolute floor still trips

See [[failures/assumptions_audit#53]] for the full lesson and proposed
Point 14 audit upgrade (*Threshold Calibration Check*).

If any threshold trips, the worker **refuses the Sheet1 overwrite** and
leaves the previous cycle's data intact as last-known-good. Three
durable visibility writes happen on trip (review-fix from Codex —
`alert_rows` is in-memory and dies with the process, so the original
design would have lost SYSTEM_ALERT visibility of the trip):

- `Sheet1!X1` — compact human-readable banner (truncated to 4500 chars)
- `Sheet1!W1` — machine-readable JSON trip record (`trip_utc`,
  `invariant_violations`, `meeting_unsourced`, `rows_appended`,
  `total_processed`, `violation_rate`, `thresholds`). Read at the TOP
  of the next cycle as a carry-forward; that cycle emits a proper
  `DATA_ANOMALY / CRITICAL` SYSTEM_ALERT row describing the prior
  trip, so Bug_Logs / SYSTEM_ALERT monitors see the trip one cycle
  delayed. W1 is cleared on the next successful overwrite so the
  carry-forward doesn't double-report.
- In-memory `alert_rows` entry — surfaces THIS cycle's stdout /
  GitHub Actions log, but is expected to die with the process on the
  breaker branch. The durable W1 + next-cycle carry-forward is the
  real monitoring path.

The state cell `Y1` is NOT advanced, so the next cycle's gap-backfill
window (PR-C2) naturally covers the skipped cycle.

Thresholds are intentionally generous — a safety net for REGRESSIONS, not
a gate on normal operation.

### State Cell `Sheet1!Y1` — `last_successful_cycle_end_utc`

Written at the end of every successful Sheet1 overwrite with the ISO UTC
timestamp of the cycle (**real UTC via `datetime.now(timezone.utc)`** —
review-fix from Codex. The `now` variable used throughout the cycle is
`datetime.now(America/New_York).replace(tzinfo=None)` i.e. naive ET;
using it for the Y1 "UTC" write would shift the cursor by 4–5 hours
across DST). Read at the top of the next cycle (logged only in C1;
PR-C2 will consume this as the "since" cursor so a failed cycle auto-
backfills in the next healthy cycle). Empty on first post-PR-C1 deploy —
that's expected and does not alert. A read or write API error emits a
categorized `API_FAILURE` alert.

### State Cell `Sheet1!AA1` — public data-freshness marker (site display)

Written at the end of every successful cycle with the **same value as `Y1`**
(`_cycle_end_utc_iso`, real UTC), but kept as a SEPARATE cell on purpose:
`Y1` is the internal PR-C1 backfill cursor and may change meaning as that
logic evolves, whereas `AA1` is a **stable public contract** the lobbyist-
facing site reads (`gviz…&sheet=Sheet1&range=AA1&headers=0`) to show "data
refreshed X ago". It measures TRUE freshness — only a fully successful cycle
reaches the write, so a failed / GitHub-delayed / breaker-halted run leaves
the last-good timestamp and the site correctly surfaces staleness (the
dispatch time is NOT a freshness signal — it precedes the ~variable queue
delay). The whole-sheet replace blanks it each cycle; re-written on every healthy cycle. A
write error emits a categorized `API_FAILURE` WARN (display-only; non-fatal).

### State Cell `Sheet1!AC1` — cadence state (LIS-safety guardrail #5, PR #198)

JSON written at the end of every successful cycle (unconditional on the
success path — pre-push audit #11): `{"lfr": "<UTC iso>", "win": [["<ET
start>","<ET end>"], …]}`. `lfr` = this cycle's end (the calendar worker's
last full run); `win` = forward **meeting windows** — for each concrete-time
meeting row (`Origin ∈ {api_schedule, convene_anchor, legislation_event}`,
non-placeholder `Time`) within a 36 h horizon, the span `[meeting − 30 min,
meeting + 120 min]`, merged so overlapping same-day meetings collapse to a
few spans. STRUCTURAL only (Standard #3 — no text decides cadence).

Read by BOTH scheduled workers in their gate to decide fast vs slow WITHOUT
any LIS call (Sheets-only): `cadence.decide()` classifies the tier from `win`
(IN_WINDOW / IDLE / EMPTY) and compares elapsed-since-last-run to that tier's
floor. Empty / unreadable / malformed AC1 → EMPTY tier + no marker → **run at
baseline eligibility** (fail-toward-freshness); a future `lfr` → run (never
trapped below a floor — audit #15). Pure logic + parsing live in `cadence.py`
(unit-tested `cadence_test.py`); `AC1` shares the AA/AB grid widen (col 29).

### State Cell `Bill_Tracker!Z1` — bill worker's cadence marker (PR #198; moved U1 → Z1 2026-09-28)

The bill worker's OWN last-full-run timestamp (UTC iso), written in its
`batch_update` on success. It reads the SHARED `Sheet1!AC1` window signal for the tier but
throttles against Z1 (its own clock), so the two workers' cadences are
independent while keying off one activity signal. Missing Z1 (first deploy, and
the first cycle after the move) → no marker → run.

**Bill_Tracker layout rule (2026-09-28).** Data columns run from A (A–U today;
U = co-patrons JSON). Row-1 metadata lives in a **reserved zone from Z**: Z1 =
cadence marker, AA1 = completeness payload. `bill_tracker.py` checks at import
that the metadata cells are distinct and that no data column reaches the zone —
the rule exists because the same bug nearly shipped twice (completeness moved
onto U1 in July; the co-patron column would have landed on U1 in September).
The front end finds completeness by content, so it never cared where it sits.

**`Bill_Summaries` tab (2026-09-28).** One row per LIS summary version (`Bill`,
`Summary Type`, `Stage Rank`, `Summary`), `F1` = content hash (identical cycles
skip the ~3.8 MB rewrite). The bill card queries it one bill at a time
(`select A,B,C,D where A = 'HB1'`) and verifies the header — gviz serves the
first sheet for a missing tab. An empty Summaries.csv leaves the tab untouched.

### State Cell `Sheet1!W1` — durable breaker trip record (PR-C1 review-fix)

JSON-encoded record written on circuit-breaker trip so the trip survives
the process exit when the normal `worksheet.update(...)` path is skipped.
Read at the top of the next cycle and surfaced as a carry-forward
`DATA_ANOMALY / CRITICAL` SYSTEM_ALERT. Cleared (`""`) on every
successful Sheet1 overwrite.

Format (post-PR-C7.0.4):
```json
{
  "trip_utc": "2026-04-21T14:30:00Z",
  "invariant_violations": 52,
  "meeting_unsourced": 175,
  "meeting_unsourced_delta": 25,
  "meeting_unsourced_baseline_y2": 150,
  "rows_appended": 4500,
  "total_processed": 63081,
  "violation_rate": 0.0116,
  "thresholds": {
    "rate": 0.10,
    "violations_abs": 50,
    "meeting_unsourced_delta": 25,
    "meeting_unsourced_abs": 500
  }
}
```

### State Cell `Sheet1!Y2` — last-known-good `meeting_unsourced` (PR-C7.0.4)

Integer count of `meeting_unsourced` from the last successful Sheet1
overwrite. Read at the top of every cycle (alongside Y1 and W1); used
to compute the breaker's `_meeting_unsourced_delta = max(0, current -
prior)`. Written ONLY on successful overwrite — a tripped or halted
cycle leaves Y2 at the previous good value so the next cycle's delta
is computed against the same baseline (no drift while the system is
failing).

When PR-C7.1 lands and meeting_unsourced drops sharply, Y2 ratchets
down automatically on each successful cycle, locking in the new floor.
The breaker thereby tracks the metric's improvements without manual
recalibration.

Empty on first post-PR-C7.0.4 deploy — that's expected. Delta-check
is bypassed (`_delta_check_active = baseline > 0`) and the catastrophic
absolute floor (500) handles edge cases. The first successful cycle
establishes the baseline. Malformed integer in Y2 emits a `WARN /
DATA_ANOMALY` alert and falls back to baseline=0 (delta-check inactive,
floor still applies). Any read or write API error emits a categorized
`API_FAILURE` alert.

Non-JSON content in W1 triggers a `WARN` SYSTEM_ALERT (possible manual
edit or partial write). Read errors emit `API_FAILURE / INFO`.

### GitHub Actions Concurrency

`.github/workflows/calendar_worker.yml` declares
`concurrency: { group: calendar-worker, cancel-in-progress: false }`. If a
cycle's runtime slips past 15 min, the next cron firing queues rather than
running in parallel. No in-flight cycle is ever cancelled — half-written
Sheet1 is worse than a delayed cycle.

### Counter schema additions (for X-Ray Section 0)

`source_miss_counts` gains three orthogonal tag counters:
- `invariant_violations` — tally of rows that failed I1/I2/I3 at `_append_event` time
- `meeting_unsourced` — rows with meeting-verb outcome AND Origin in `{journal_default, floor_miss}` (the Section 9 bug shape)
- `rows_appended` (PR-C1 review-fix, Gemini) — the true denominator for
  the circuit breaker's violation-rate threshold. Counts rows that
  actually reached `_append_event` (i.e. where an invariant COULD have
  fired). `total_processed` is NOT used for the rate because it also
  counts rows that died before append (noise drops, etc.), which would
  dilute the rate and make the threshold less sensitive.

All three overlap the existing denominator buckets by design, like
`unsourced_anchor` and `dropped_ephemeral`. See [[failures/gemini_review_patterns]] #31 for the orthogonal-vs-denominator pattern.

## Gap Detection + Witness Log + Reconciliation (PR-C2)

PR-C2 closes the loop from PR-C1 scaffolding. Three cooperating pieces, each
doing one thing:

### Part A — Y1 gap detection

At the top of every cycle, the worker now parses `Sheet1!Y1`
(`last_successful_cycle_end_utc`), computes `gap_minutes` against
`datetime.now(timezone.utc)`, and classifies the cause. `gap_cause` is one of:

| Value | Meaning | Alert |
|-------|---------|-------|
| `first_run` | Y1 empty — fresh deploy / cleared | (none) |
| `future_cursor` | Y1 > now (clock skew / manual edit) | WARN `DATA_ANOMALY` |
| `stale_cursor` | Y1 > 30 days old | CRITICAL `DATA_ANOMALY` |
| `malformed_cursor` | Y1 parse failed | WARN `DATA_ANOMALY` |
| `breaker_carryforward` | W1 populated — previous cycle tripped breaker | (carry-forward alert from W1 block) |
| `outage` | valid cursor, gap past threshold | WARN @ >`GAP_WARN_MINUTES`, CRITICAL @ >`GAP_CRITICAL_MINUTES` (`API_FAILURE`) |
| `normal` | gap within `GAP_WARN_MINUTES` | (none) |

Thresholds in code AUTO-SCALE with the cron cadence (no longer the old 15-min-era 20/60):
`GAP_WARN_MINUTES = SCHEDULE_CADENCE_MINUTES * 2` and `GAP_CRITICAL_MINUTES =
QUIET_WINDOW_MINUTES + SCHEDULE_CADENCE_MINUTES * 2`. With the current cron `0 */3 * * *`
(`SCHEDULE_CADENCE_MINUTES=180`, `QUIET_WINDOW_MINUTES=420`) that is **WARN @ >360 min (6 h),
CRITICAL @ >780 min (13 h)** — so a ~3 h inter-cycle gap is correctly `normal`. `GAP_STALE_DAYS=30`,
`GAP_RECONCILIATION_MAX_DAYS=7`.

`source_miss_counts` gains two new keys for SYSTEM_METRICS: `gap_minutes`
(float, or `-1` sentinel when N/A) and `gap_cause` (string). Both are
orthogonal to the denominator buckets.

`_gap_window_start_utc` is the usable bound for Part C — set ONLY when Y1
parses cleanly and is neither future nor stale.

### Part B — `Schedule_Witness` change-feed tab

Append-only log of **ADDED + CHANGED** LIS Schedule API deltas, one row per
delta. Schema (13 cols):

```
seen_at_utc | run_id | event_type | meeting_date | committee | time |
sort_time | status | location | prev_time | prev_sort_time | prev_status |
prev_location
```

Delta computation:
1. **Before** the live Schedule API loop: deep-copy `api_schedule_map` →
   `_pre_live_schedule_snapshot`.
2. Live loop runs unchanged, mutating `api_schedule_map`. Each meeting's
   `Location` is extracted via `_extract_meeting_location()` — a fallback
   chain over `Location` → `Room` → `RoomDescription` because the field
   is not explicitly documented (see [[knowledge/lis_api_reference]]).
3. **After** the live loop (but before the `best_times` post-pass, so we
   capture raw LIS signal): iterate `api_schedule_map` and diff each entry
   against the snapshot using the strict whitelist `WITNESS_DELTA_FIELDS =
   ("Time", "SortTime", "Status", "Location")`. ADDED = key not in
   snapshot. CHANGED = any whitelisted field differs.

**Whitelist rule (Gemini round-1 concern #1, round-2 concern #1):** fields
outside `WITNESS_DELTA_FIELDS` are invisible to delta logic. Volatile LIS
metadata (last_modified, ETags, opaque IDs) MUST NOT be added here or the
change-feed explodes into junk. Room moves are a real-world schedule
delta a legislative tracker cares about, so Location is in; purely
cosmetic server-side metadata is out.

**Migration burst guard:** API_Cache did not store Location before this
PR, so the first cycle post-deploy has `prev.Location = ""` for every
cached entry. Without suppression, every meeting would emit a bogus
CHANGED delta. We suppress the delta when the ONLY changed field is
Location going empty → populated, and count suppressions in
`witness_location_backfills` so the one-time burst is visible but quiet.
Real room moves (prev and cur both non-empty but different) pass through
normally.

**REMOVED** is intentionally NOT emitted — absence from a poll cannot be
reliably distinguished from cross-session cache staleness or filtering.
Data-loss detection for those cases is handled by Part C reconciliation.

- **Tab auto-created** on first delta (via `gspread.exceptions.WorksheetNotFound`
  → `sheet.add_worksheet(...)` + header write).
- **API_Cache schema migration:** on every cycle, if `row_values(1)` lacks
  `"Location"`, cell F1 is repaired so future `get_all_records()` reads
  pick up the Location column. Idempotent. Failure surfaces an INFO alert
  (`cache_header_migration_fail`) — migration-burst guard keeps delta
  stream clean even if repair stalls.
- **Retention ownership moved to L3b Nightly Audit** (Gemini round-1
  concern #2). The original design pruned inside the 15-min cycle with
  `append_rows` + `col_values(1)` + `delete_rows` on the same tab; that
  is a documented eventual-consistency race in the Sheets API and has
  been removed. Retention is now a TODO owned by
  [[ideas/future_improvements]].
- **Size canary** replaces the prune: a cheap `len(col_values(1))` read
  exposes the row count in `source_miss_counts["witness_rows"]` and
  emits a WARN (`witness_canary_over_threshold`) if rows exceed
  `WITNESS_CANARY_ROW_THRESHOLD = 500_000`. The canary's purpose is to
  make L3b-audit lag visible, not to enforce retention.
- **Write is NOT gated by the circuit breaker** — witness rows survive
  even when Sheet1 overwrite is suppressed. This is the whole point:
  reconciliation on the next healthy cycle needs the record of what LIS
  told us even during a trip.
- **Volume math:** steady-state deltas/cycle is small (cache warms
  quickly). Worst case 100 deltas × 96 cycles × 90 days × 13 cols ≈ 11M
  cells — trims close to the 10M limit, which is why the canary
  threshold is set to trigger well before that ceiling and why L3b
  ownership is required.

### Part C — Gap-triggered reconciliation (HISTORY-vs-witness)

Runs ONLY when `gap_cause in {outage, breaker_carryforward}` AND
`gap_minutes >= GAP_CRITICAL_MINUTES (60)` AND `_gap_window_start_utc` is
set.

Hard cap: `GAP_RECONCILIATION_MAX_DAYS = 7`. Gaps larger than the cap emit
a CRITICAL `DATA_ANOMALY` (`dedup_key=gap_reconciliation_oversized::<date>`)
and skip the check — manual review required.

Within the cap, the worker:
1. Builds the gap date range in ET (dates from `_gap_window_start_utc`
   through current cycle, inclusive).
2. Builds a **witness date index** = `{meeting_date}` from THIS cycle's
   deltas + all prior rows in `Schedule_Witness`. The prior-rows read
   fetches **only the `meeting_date` column** via `col_values()` (not
   `get_all_values()`) — the witness tab is a change-feed that can
   approach Sheets' 10M-cell ceiling and a full-sheet pull is a memory
   cliff at scale (Gemini round-3 HIGH). Column index comes from
   `WITNESS_HEADER.index("meeting_date") + 1` (1-indexed Sheets API).
3. Filters `df_past` (HISTORY.CSV) to rows whose `ParsedDate` is in the gap
   window AND whose description contains any `MEETING_VERB_TOKENS` entry.
4. Groups candidates by date. For each gap-window date with HISTORY
   meeting-verb rows but **no** witness evidence → emits WARN
   `DATA_ANOMALY` (`dedup_key=blind_window_loss::<date>::<gap_cause>`)
   labeled "CONFIRMED BLIND-WINDOW LOSS".

Counters added to `source_miss_counts`: `reconciliation_blind_dates`,
`reconciliation_checked_dates`.

**Why date-granularity, not committee-granularity:** HISTORY rows don't
carry committee names directly — committee is resolved by the Sequential
Turing Machine later in the cycle. Running reconciliation BEFORE the
state machine keeps the check cheap and independent of STM correctness.
A date with zero witness events is unambiguous blind-window loss
regardless of which committee met.

### Future-consideration flag

The CRITICAL alerts emitted by PR-C2 (`y1_stale`, `gap_reconciliation_oversized`,
`gap_critical`) are routed through the existing `push_system_alert` path
(appear as `SYSTEM_ALERT` rows in Sheet1 / Bug_Logs). Owner may later want
to re-route these through a dedicated dashboard or push channel. See
[[ideas/future_improvements#Notification Routing (flagged 2026-04-24, PR-C2)]].

## Front-end Calendar integration (web/ reads Sheet1 read-only via gviz, PR #166)

The lobbyist front end's **Calendar tab** (`web/src/views/Calendar.tsx` + `web/src/data/calendar.ts`) is the
"by time" lens of [[ideas/product_vision]] §3c. It consumes **this subsystem's `Sheet1` output directly**,
the same auth-free gviz CSV path the X-Ray uses (`pages/ray2.py load_sheet_df`) — `Sheet1` is in the SAME
workbook as `Bill_Tracker`, so the existing `SPREADSHEET_ID` + a `tq` **column projection**
(`select A,B,C,E,F,G,J` = Date,Time,SortTime,Committee,Bill,Outcome,Origin, ~5 MB vs ~9 MB full) is all it
needs. No new credentials, no worker change. This is the long-planned calendar↔product integration, done
**read-only** (the subsystem stays the single source of truth for meeting times — vote-time decision in [[log]]).

**What the front end treats as a meeting:** a `(Date, Committee, Time)` group. It EXCLUDES the `📋 Ledger
Updates` collapse (admin, no meeting), `🏛️ Governor` executive rows, and the `system_alert`/`system_metrics`
meta rows. It KEEPS `Time TBA` meetings (api_schedule meetings LIS scheduled without a concrete time),
marked honestly rather than dropped (vision §1/§7 — never silently hide a real meeting). Freshness is read
from `Sheet1!AA1` (the documented public freshness contract). The crossover guillotine is pinned per session
in the front end (`CROSSOVER_BY_SESSION`, 20261→2026-02-17) — **follow-up: the worker should emit the
crossover date** so the marker is structural, not a front-end constant.

## Secondary Time Source via LegislationEvent (PR-C3)

The 4 Class-1 crossover-week bugs (HB111/505/972 → House P&E Feb 12;
HB609 → House Finance Feb 12) share a single root cause: **the Schedule
API has no entry for the parent committee on the date the action
happened**. HISTORY.CSV records the bill action; the Schedule API is
silent. Until PR-C3, those rows fell through to `Origin=journal_default`
with `Time="⏱️ [NO_SCHEDULE_MATCH]"`.

### What PR-C3 does

When `find_api_schedule_match()` returns no concrete time AND the row is
not a Floor action, the worker now calls
`_resolve_via_legislation_event_api(http_session, bill_num,
action_date_str, session_code_5d, acting_chamber_code,
legislation_id_cache, push_alert)` as a final fallback before tagging
the row `journal_default`. The helper performs a two-step LIS lookup:

1. `LegislationVersion/api/GetLegislationVersionbyBillNumberAsync` —
   resolve `bill_num` → `LegislationID` (cached per cycle in
   `_legislation_id_cache`; LegislationIDs are stable within a session).
2. `LegislationEvent/api/GetPublicLegislationEventHistoryListAsync` —
   fetch the bill's full action history.

Events are filtered to `EventDate.date() == action_date_str` AND
`ChamberCode == acting_chamber_code` (House actions cannot borrow
Senate-side timestamps, and vice versa). Midnight-only timestamps
(date-only filings) are skipped. Among real-time matches, the latest is
chosen — when a committee meets and votes on multiple bills, EventDate
captures per-action timestamps and the latest is the action we want to
time. The `EventDate` HH:MM is rendered as a 12-hour string consistent
with `Schedule API ScheduleTime` so downstream sorting and rendering
behave identically to a clean `api_schedule` resolution.

### Verified outcomes (2026-04-25, against API_261 snapshot)

- HB111 → 9:02 PM (`EventDate: 2026-02-12T21:02:00`)
- HB505 → 9:02 PM (`EventDate: 2026-02-12T21:02:00`)
- HB972 → 9:03 PM (`EventDate: 2026-02-12T21:03:00`)
- HB609 → 9:24 AM (`EventDate: 2026-02-12T09:24:00`)

All four were `journal_default` before PR-C3; all four collapse to
`Origin=legislation_event` with concrete times after.

### Two integration gotchas (locked in code + comments)

1. **Different API key.** `LegislationEvent` rejects the worker's legacy
   `WebAPIKey` with HTTP 401. The endpoints use the SPA's public key
   (`FCE351B6-...` from `lis.virginia.gov/handleTitle.js`), exposed as
   `LIS_PUBLIC_API_KEY` at module top. Both keys are public; neither
   alone covers the full LIS API surface. See
   [[knowledge/lis_api_reference#Two API keys (don't confuse them)]].
2. **Different session-code format.** New MVC endpoints reject the
   legacy 3-digit `261` with `"Provided Session Code is invalid"` and
   require 5-digit `20261`. Conversion happens once per cycle via
   `_normalize_session_code_5d(ACTIVE_SESSION)` and is cached in
   `_session_code_5d`.

### Failure semantics (CLAUDE.md Standard #4 compliance)

The helper never raises into the caller. Every failure path emits one
categorized `push_system_alert` with a stable dedup_key:

| Failure | Category | Severity | dedup_key |
|---|---|---|---|
| LegislationVersion HTTP error | API_FAILURE | WARN | `legislation_version_http::<bill>::<status>` |
| LegislationVersion network exception | API_FAILURE | WARN | `legislation_version_exc::<bill>` |
| LegislationVersion JSON parse error | DATA_ANOMALY | WARN | `legislation_version_parse::<bill>` |
| LegislationEvent HTTP error | API_FAILURE | WARN | `legislation_event_http::<bill>::<status>` |
| LegislationEvent network exception | API_FAILURE | WARN | `legislation_event_exc::<bill>` |
| LegislationEvent JSON parse error | DATA_ANOMALY | WARN | `legislation_event_parse::<bill>` |
| EventDate string parse error | DATA_ANOMALY | WARN | `legislation_event_time_parse::<bill>` |
| EventDate H/M out of valid range | DATA_ANOMALY | WARN | `legislation_event_time_range::<bill>` |

LegislationVersion lookups that return an empty result set (bogus bill
number) are silently negative-cached as `""` in
`_legislation_id_cache` so subsequent rows for the same bill skip the
network round-trip.

### Counter schema additions

- `sourced_legislation_event` — denominator bucket. Increments once per
  row whose Time was successfully recovered via LegislationEvent. Sums
  with `sourced_api`, `sourced_convene`, `unsourced_journal`, etc. to
  `total_processed`.
- `legislation_event_attempted` — orthogonal tag counter. Number of
  `journal_default` rows that triggered the fallback call. Useful as
  the denominator for the "what fraction of would-be journal_default
  bugs did LegislationEvent rescue?" metric.
- `legislation_event_recovered` — orthogonal tag counter. Subset that
  actually got a usable EventDate. The delta
  (`attempted - recovered`) is the count of rows that remain truly
  unrecoverable from any API — the genuine source-gap signal.

### What this fix does NOT address

- **Sheet1 `Committee` column accuracy for Class-2 rows (subcommittee
  attribution).** LegislationEvent recovers TIME for HB24/1266/1372 +
  SB494/555 (the `MEETING_VERB_TOKENS` allowlist at
  `calendar_worker.py:362` includes `"subcommittee offered"` and
  `"recommends continuing"`, so all 5 outcomes pass the PR-C3.1 gate;
  the endpoint is keyed by bill+date+chamber, not committee, so
  attribution doesn't gate time recovery — that's why the bug count
  went 9 → 0 in PR-C3.1, see [[log#2026-04-26-milestone--meeting-actions-without-times--0-first-half-of-claudemd-done-hit]]).
  However, LegislationEvent's `CommitteeNumber`/`CommitteeName` fields
  are `None` on these vote-style events, so the Sheet1 `Committee`
  column may still show parent or "Memory Anchor" rather than the
  actual subcommittee for these rows. **PR-C4 is provisionally retired**
  because the project's bug-count metric (CLAUDE.md "Current Goal") is
  meeting actions without times, not committee-name accuracy. Re-open
  only if Sheet1 `Committee` accuracy is later promoted to a tracked
  metric — at which point the fix is `CommitteeLegislationReferral`
  walking or tightening `bill_locations` to follow the subcommittee
  that received the action.

## Cross-Cycle Persistent LegEvent Cache (PR-C7, in flight 2026-05-04)

PR-C7 replaces PR-C3.1's `MEETING_VERB_TOKENS` text-pattern gate with a cross-cycle persistent LegislationEvent cache. The pivot is the architectural answer to "why pattern-list maintenance doesn't scale to 50 states" (CLAUDE.md Standard #6) — text patterns become a last-resort fallback; structural API data becomes the source of truth.

**Trigger:** PR-C6.4 LegEvent sizing audit returned the surprising fact that `MEETING_VERB_TOKENS` was firing on 0.1% of `journal_default` rows (3 of 4,893). The verb gate was effectively turned off in production while creating the false expectation that LegEvent recovery was happening for "all the bills it should." PR-C6.3 verb dump separately revealed that the X-Ray's reported 994 "meeting bugs" were 80%+ false positives (admin actions matching meeting-substring patterns like `recommend`, `passed`, `failed`). Together: the existing time-recovery path was both nearly off AND the metric measuring its impact was inflated by misclassification.

### Cache schema (two new tabs)

**`LegEvent_Bills`** — one row per `(bill, session_5d)` — bill-level metadata:

| col | meaning |
|---|---|
| `Bill` | normalized bill number (HB123) |
| `Session` | 5-digit session code (20261) |
| `LastHistoryHash` | SHA256 hex digest of sorted `(date, outcome, refid)` HISTORY rows for this bill |
| `FetchedAtUTC` | ISO-8601 UTC timestamp of last successful fetch |
| `LatestEventType` | `Description` field of the chronologically latest event in the cache (truncated to 200 chars) |
| `LatestEventDate` | YYYY-MM-DD of the latest event |
| `IsTerminal` | TRUE/FALSE — whether `LatestEventType` matches `TERMINAL_DESCRIPTION_PATTERNS` |

**`LegEvent_Events`** — one row per `(bill, event_id)` — per-event records:

| col | meaning |
|---|---|
| `Bill` | bill number |
| `Session` | session code |
| `EventID` | LIS `LegislationEventID` (PR-C7.0.6 fixed the key — was read as `EventID`, which the API doesn't return, so freshly-hydrated events persisted blank IDs) |
| `EventDate` | full datetime string from LIS API |
| `ChamberCode` | `H` / `S` / blank |
| `Description` | LIS API description (truncated to 1000 chars) |
| `EventCode` | **structural action code** (e.g. `H4020`, `S5100`, `G7050`) — added PR-C7.0.6, **appended LAST**. OPTIONAL on read. |
| `ReferenceType` | LIS's semantic type (`Vote`, `LegislationText`, `LegislationFile`, `Committee`, `Subcommittee`, `Communication`, …) — added PR-C7.1b-1, appended. Router input. OPTIONAL on read. |
| `VoteTally` | vote tally string when present (e.g. `21-Y 19-N`) — present ⟺ a recorded vote. Added PR-C7.1b-1, appended. OPTIONAL. |
| `ActorType` | `House` / `Senate` / `Governor` — added PR-C7.1b-1, appended. OPTIONAL. |
| `Status` | LIS's published bill-status `Name` (e.g. `In House`, `Enrolled-House`) from `GetLegislationStatusListAsync` — added PR-C7.1b-1, appended. Router's middle-bucket input. OPTIONAL. |

**Every new column is APPENDED** (never inserted mid-schema) so a partial write-then-clear mix of old-narrower / new-wider rows stays readable — stale rows keep legacy columns at fixed indices, absent new columns default `""` (assumptions_audit #56). The 4 PR-C7.1b-1 fields feed `structural_router.route_event()` ([[failures/assumptions_audit#58]]) — the dictionary-free calendar-vs-ledger router that replaces the X-Ray's substring text matching.

**Sheet1 gains an additive `LegEventRoute` column (PR-C7.1b-1)** carrying the router's verdict (`meeting`/`admin`/`""`) per HISTORY-derived row. **Observability ONLY in C7.1b-1** — it does NOT change `Origin`, `Committee`, row placement, or `meeting_unsourced` (so the breaker + calendar + UI are unchanged). PR-C7.1b-2 has the X-Ray `classify_action()` consume it. A startup drift check fetches `GetLegislationStatusListAsync` and CRITICAL-alerts on any published status the router hasn't grouped (Standard #1 runtime validation).

Initial allocations: `LegEvent_Bills` 3,000 rows × 7 cols = 21,000 cells; `LegEvent_Events` 25,000 rows × 11 cols = 275,000 cells (PR-C7.0.6 added EventCode → 7; PR-C7.1b-1 appended ReferenceType/VoteTally/ActorType/Status → 11; existing narrower tabs widened in-place via `add_cols`). Total ~296k cells — small fraction of post-PR-C6.2 ~7M-cell workbook headroom.

### Three-layer refresh policy (live-readiness)

The cache uses HISTORY.CSV mutation as the primary refresh signal, with TTL safety net and terminal short-circuit.

**Layer 1 — Source-change refresh.** Per bill, compute `current_history_hash = sha256(sorted (date, outcome, refid) tuples)`. Compare against `LastHistoryHash` in the cached `LegEvent_Bills` row. If different → bill is hot, refresh. Latency on new event: < 15 minutes (next worker cycle detects the new HISTORY row → flags the bill → fetches LegEvent within the same cycle).

**Layer 2 — TTL safety net.** Every bill is force-refreshed if `FetchedAtUTC` is older than 6 hours, regardless of hash status. Catches LegEvent-leads-HISTORY drift.

**Layer 3 — Terminal-bill short-circuit.** A bill whose `LatestEventType` matches `TERMINAL_DESCRIPTION_PATTERNS` cannot mutate further. Skip refresh entirely. Initially empty pending real API observation; populate in PR-C7.2 after first prod cycle samples actual descriptions.

### Refresh queue priority (owner-mandated EXPLICIT, not organic)

Tier A (uncached bills, no cache row exists yet) **drains first** before Tier B (hash-changed) and Tier C (TTL-expired). Owner reasoning: "Because our WAF budget is strictly capped at 500 fetches per cycle, queue prioritization is paramount. An 'Organic' blend risks exhausting the WAF budget on TTL-expirations while bills with zero cached data are starved."

Cap: `LEGEVENT_FETCHES_PER_CYCLE = 500`. Excess queued for next cycle; tracked via `legevent_hydration_queued` telemetry.

### Worker integration points

```
1. Startup, after API_Cache load:
   - _get_or_create_legevent_tabs(sheet)
   - _load_legevent_cache(bills_ws, events_ws) → bills_meta, events_cache
   - _legislation_event_cache.update(events_cache)  [seed per-cycle resolver cache]

2. After df_past is filtered, BEFORE the iterrows loop:
   - candidate_bills = unique CleanBill in df_past
   - history_hashes = compute per-bill SHA256
   - queue, tiers = _build_legevent_refresh_queue(...)
   - _hydrate_legevent_cache(queue, ...)  [up to 500 fetches]
   - SEED non-hydrated bills with negative cache:
       _legislation_id_cache[(bill, session)] = ""
       _legislation_event_cache[(bill, session)] = []
     [PR-C7 review fix per Codex P1 + Gemini critical — prevents row
     loop from triggering ad-hoc fetches on Tier A overflow bills]

3. Row loop (calendar_worker.py:3110):
   - DROP the verb gate: `if origin == "journal_default" and any(v in
     outcome_lower for v in MEETING_VERB_TOKENS):` → `if origin ==
     "journal_default":`
   - Call _resolve_via_legislation_event_api as before — but it is
     now strictly a cache lookup (no network) thanks to (a) hydration
     pre-populating cache for queue bills and (b) negative-cache seed
     for overflow bills.

4. Post-noise-filter, pre-metrics (function-scope, post-PR-C7.0.2):
   - _persist_legevent_cache(bills_meta, events_cache, ...) writes
     both tabs back UNCONDITIONALLY at function scope, just before
     the source-miss metrics block (~line 3340). Runs after the noise
     filter ends and before `alert_rows` is folded into `filtered_events`.
   - Two design constraints satisfied by this placement:
     (a) Truly unconditional — no enclosing `if not final_df.empty:`,
         no breaker gate, no viewport-non-empty gate. The cache persists
         on EVERY cycle.
     (b) Persist-failure alerts (`push_system_alert` calls inside
         `_persist_legevent_cache`) reach this cycle's Sheet1 output
         because they land in `alert_rows` BEFORE the
         `filtered_events.extend(alert_rows)` fold, not after.
   - Uses write-then-clear-trailing pattern (Gemini PR-C7 medium review):
     mid-write crash leaves OLD data in unwritten rows, not empty sheet.
   - History: PR-C7 originally placed this in the breaker-pass `else`
     branch — Groundhog Day at cold-start, fixed in PR-C7.0.2 commit
     `7493d45`. That fix moved it before the breaker check but still
     inside `if not final_df.empty:` blocks — Gemini medium review on
     PR #43 caught the residual gating, fixed in commit `b0f3998`. See
     [[failures/assumptions_audit#51]] for the full bot-review fold-in
     and the lesson generalization (every enclosing `if`, not just the
     most-obvious one).
```

### Why the PR-C3 hang vector cannot recur

PR-C3 ([[failures/assumptions_audit#42]]) hung the worker because uncapped LegEvent fetches fired from inside the row loop, racing the LIS WAF with urllib3 backoff stacking. PR-C7 inverts the timing: ALL fetches happen in the pre-iteration hydration phase under hard 500 cap. The row loop calls `_resolve_via_legislation_event_api` only for cache lookups — network-free for hydrated bills, instant negative-cache hit for non-hydrated bills via the existing PR-C3.1 short-circuit. The row loop never makes a network call.

### Telemetry (orthogonal to denominator buckets)

Eleven new counters in `source_miss_counts` (added in PR-C7):

```
legevent_cache_loaded_bills          — bills meta loaded from sheet
legevent_cache_loaded_events         — events loaded from sheet
legevent_tier_a_uncached             — Tier A queue depth
legevent_tier_b_hash_changed         — Tier B queue depth
legevent_tier_c_ttl_expired          — Tier C queue depth
legevent_skipped_terminal            — bills short-circuited (terminal)
legevent_skipped_fresh               — bills skipped (cache fresh)
legevent_fetched_this_cycle          — actual fetches performed
legevent_hydration_queued            — bills needing fetch but over cap
legevent_cache_hits                  — row-loop cache lookup hits (events present)
legevent_cache_misses                — row-loop cache lookup misses (empty list)
legevent_overflow_no_fetch           — bills seeded with negative cache (PR-C7
                                        review fix, Codex P1 + Gemini critical)
```

These don't change the bucket math (`sourced_api + sourced_convene + ...
= total_processed`). They observe cache behavior, not source classification.

### Graceful degradation

Every cache touchpoint has a categorized `push_system_alert` on failure and the worker falls back to today's behavior:

| Failure | Behavior |
|---|---|
| Cache tab creation fails | `push_alert` + `None` ws handle → cache load returns `({}, {})` → hydration is no-op → row loop behaves like PR-C3.1 with empty per-cycle cache |
| Cache load (read) fails | Same as above |
| Cache persist (write) fails | `push_alert`; next cycle re-hydrates whatever the sheet doesn't have |
| Per-fetch failure | Existing PR-C3.1 negative-cache logic; categorized alert; no retry storm |

### What PR-C7 does NOT address (deferred to PR-C7.1 / PR-C7.2)

- **Sheet1 schema migration:** no `LegEventType` column added in PR-C7. The cache classifies bills internally but doesn't surface structural EventType to Sheet1 consumers.

  **Update (PR-C7.1b-1, merged):** Sheet1 gained an additive `LegEventRoute` column (`meeting`/`admin`/`""`) sourced from the dictionary-free structural router (`structural_router.py`, routes on LIS's own `ReferenceType` / `VoteTally` / `Status`). The router replaces the earlier `LegEventType` aspiration — no per-code dictionary to maintain. Observability-only at C7.1b-1 (does not change `Origin`, `Committee`, row placement, or `meeting_unsourced`).
- **X-Ray classifier rewrite:** `pages/ray2.py` `classify_action()` originally used only `MEETING_ACTION_PATTERNS` substring matching. This was the source of the ~942 false-positive "meeting bugs" measured in PR-C7.1d (`H5601`/`S5601` "Bill text as passed", `G7210` "Governor's Recommendation").

  **Resolved (PR-C7.1b-2, this PR):** `classify_action(outcome_text, legevent_route="")` now reads `LegEventRoute` FIRST (route wins when present) and falls back to text patterns only when the route is blank/unknown. Default arg keeps any external caller working; unseen future route values (LIS introducing a new category) fall through to text — never silently mis-routed. Section 9 displays a self-proving counter: "before" = text-only flagged subset, "after" = route distribution showing the admin-recovery split. Diff-identical mirror to `calendar_xray.py`.
- **`TERMINAL_DESCRIPTION_PATTERNS` population:** empty initially. Populate in PR-C7.2 after observing real LIS API response shapes from PR-C7's first cold-start.
