---
tags: [ideas, engineering]
updated: 2026-12-29
status: active
answers: older engineering ideas not on the idea list | which old engineering ideas were built | why is the faster calendar mode switched off
---

# Future Improvements

## Where each one stands (checked against the code, 2026-12-29)
Many boxes below were never ticked after the work was done. **This table wins over any box or status below it.** The sections are the record of the reasoning.

| Idea | Now |
|---|---|
| Skip a calendar run when nothing changed (Step 4) | Not built. The job compares and logs whether its inputs changed, and still does the full run |
| Run more often in session, less off season (Step 5) | Built: `cadence.py` |
| Redo only the bills that changed (Step 6) | Built and tested, switched off: no job sets `STM_INCREMENTAL_PRIMARY` |
| Trim `API_Cache` rows | A cleanup job exists, started by hand. Regular trimming is parked by the owner |
| Save a finished session by itself | Built ([[architecture/session_archive]]) |
| Show meetings before they happen | Built: future meetings are written with their own mark (`scheduled_future`) and the X-Ray lists them |
| Sort actions by LIS's codes, not words | Built. Two word lists remain in `calendar_worker.py` as a fallback |
| Virginia's word lists in their own file | Not built; state settings now live in `states/` |
| Keep old meetings out of the schedule-change record | Not built: the comparison still goes through every saved meeting |
| Read past schedules from LIS's web page (and fill in old rooms) | Not built, and would need the owner's yes: it goes beyond our limits for LIS pages |
| Send serious alerts somewhere people look | Built: Slack ([[architecture/alerting]]) and the incident record ([[architecture/incident_counter]]) |
| Write calendar alerts to the `Bug_Logs` tab | Not built that way; the two above do the job |
| Find sessions and committees at run time; alert levels; a weekly check against LIS; settings per state | Built |
| Alarm when a floor day has no actions | Built, goes live with the calendar change on or after December 31 ([[state/current_status]]) |
| Similar bills in other states | A report started by hand exists ([[architecture/text_similarity]]) |
| Replay a session day by day | Built: `stm_replay_sim.yml` |
| Which review bots to use | Decided in [[workflow/reviewer_strategy]] |
| Trend charts over sessions; one name for each kind of committee across states; the four performance ideas | Not built, nobody has asked again |

## Left open by the July 2026 audits (each one settled, 2026-12-29)
Six things were left when the July audit pages closed ([[audits/fable_2026-07/README]], [[audits/build_wave_2026-07/README]]). Each was checked against the code and the live tabs.

| Left over | Could it hurt in the 2027 sessions? | Settled |
|---|---|---|
| Say so when Virginia renames an outcome column (vetoed, approved, failed and so on) | **Yes.** Every bill would read "not set", outcomes would come from words, and nothing would say why | **Open.** With the bug hunt, round 2 |
| Publish ready-made files for the sites, so they don't read Google Sheets | Only while Google is down: the pages can't load data. How often that happens is not measured | **Open, an idea.** The useful part is a last good copy shown with its date. It changes what visitors see, so it needs a demo and a yes |
| Split the calendar job's one very large file into parts | No. It is hard to edit, not wrong. Splitting it now would collide with the three calendar changes going live | **Open, after Virginia's 2027 session,** behind the replay test |
| Clear old sessions out of the saved agendas and committee events | No | **Closed: already built.** Agendas older than 540 days are dropped (the oldest on 2026-12-29 was exactly 540 days old) and events from another session are dropped (none there) |
| Count meetings outside 7 am to 11 pm, and give "assumed time" an "out of how many" | No | **Closed.** A real late-night action keeps its time, because the exact match runs first and takes any hour (`test_late_night_actions.py`). A meeting with no time is counted, and Health's limit is 0. The "out of how many" was already printed each run |
| Move Virginia's wording for "after the Senate adjourns" into its settings | No | **Closed: not shared.** Only Virginia's calendar job uses it; Pennsylvania and California have their own (`states/pa_calendar.py`, `states/ca_calendar.py`). Do it if another state ever reuses that code |

## ⏱️ Worker speed audit — get under ~15 min (queued 2026-06-15, prerequisite for in-session 15-min cadence)
- [x] **Step 1 — phase instrumentation (DONE, #139):** `⏱️ PHASE` marks via `time.perf_counter()` at the 5 heavy stages. Caveat: GitHub's buffered stdout collapses the lines, so the profile was hard to read from the log alone.
- [x] **Step 2 — BOTTLENECK FOUND + first big win shipped (#agenda-cache, 2026-06-15):** the real dominant cost was **NOT** the Sheet1 write (the code-level hypothesis below) — it was **re-parsing every committee agenda PDF EVERY cycle, uncached.** Owner's screenshot showed the worker step at 11m40s still running, the log flooded with `pdfminer` `Could not get FontBBox` warnings. Off-season the worker re-parsed the ENTIRE immutable adjourned-session agenda set every run. **Fix:** `Agenda_Cache` tab (`url -> bills`) reused for settled (>2-day-old) meetings — immutable dockets skip the fetch+parse entirely; recent/future always re-parse; cache gated on a `fetch_ok` success signal so a transient-empty is never frozen (see [[failures/assumptions_audit]] #89). Pure speedup, fail-safe (any cache failure → parse fresh). Pruned to 540d on load (bounded; registered in the sustainability harness). Also silenced the `pdfminer` FontBBox log flood. **Expect the off-season run to drop sharply once the first post-merge cycle populates the cache.**
- [x] **Step 3 — re-measured (warm profile, #140 + #145).** Warm 8m ≈ **245s fetches + ~181s recompute** (the 60k-row STM `iterrows` loop) + ~35s Sheets writes. **The original Sheet1-clear()+rewrite hypothesis was WRONG** — the Sheet1 write is only **12-23s** (noisy), NOT the bottleneck. The STM recompute over all of HISTORY is the inherent cost. **Stage 1 shipped (#145):** prefetch DOCKET+HISTORY blobs concurrently (`ThreadPoolExecutor`, thread-safe `safe_fetch_csv`) so the 4.7 MB HISTORY download overlaps phase 1 → verified **0.0s** download phase. BUT the ~20-40s win is **inside the ±30-60s single-run noise floor** (Sheets-API jitter: persist 23↔38s, Sheet1 12↔23s run-to-run). Lesson: trimming a fixed 8m can't make cycles *reliably* fast — only skipping the heavy work can.
- [ ] **Step 4 — STAGE 2: verified-unchanged short-circuit (the big lever, ~8m → ~20-30s off-season).** An EARLY-EXIT probe: cheaply detect whether ANY input that affects Sheet1 changed since the last successful cycle; if not, skip the entire recompute (STM + classification + persists + Sheet1 rewrite) and just refresh `AA1` + state cells. Design:
  - **Signature = content-hashes of every output-affecting input** + a `LOGIC_VERSION` constant: `HISTORY.CSV`, `DOCKET.CSV`, `VOTE.CSV` (RefidClass feeds Sheet1), the Schedule API (hash a **canonical projection** — sorted `(date,committee,time,status,agenda_url)` tuples, NOT raw JSON which may reorder), `ACTIVE_SESSION`, the committee map. Store the signature in a state cell (next free, e.g. `AB1`) + a `skip_count` cell.
  - **Cheap detection (the enabler):** Azure blobs return `ETag`/`Last-Modified` (verified 2026-06-16). `ETag` match → content definitely unchanged → no download (fast path). `ETag` differs → off-season DOCKET+VOTE are **regenerated daily** (fresh ETag at 16:00 GMT) with possibly-identical content, so download + **content-hash** to decide — NEVER trust ETag-change as content-change. HISTORY's ETag is stable through the day → most cycles skip its 4.7 MB download.
  - **[x] ETag conditional-fetch byte-reuse SHIPPED (2026-06-17, LIS-safety guardrail #1):** `safe_fetch_csv` now sends `If-None-Match` and reuses cached bytes (`.lis_blob_cache/`, persisted via the Actions cache) on a 304 — the 4.7 MB HISTORY transfer is skipped when unchanged. This is the **byte-reuse half** (always full-processes the real bytes → zero accuracy risk). The **skip-recompute half** (use the ETag/signature to skip the STM+Sheet1 rewrite entirely) is the rest of Step 4, still pending — it carries the signature-completeness risk and needs the THREE backstops below. VOTE.CSV still re-downloads (separate ragged path). See [[knowledge/lis_api_safety]].
  - **Skip iff:** `signature == stored` AND Sheet1 is intact (non-empty, expected row count) AND `skip_count < MAX_SKIP_CYCLES`. Else → today's full path, then store the new signature + reset `skip_count`.
  - **THREE backstops (so it can NEVER silently freeze stale data — Standard #2):** (1) forced full recompute every `MAX_SKIP_CYCLES` (~8 = ~24h at 3h cadence) — self-heals even if an input was missed from the signature; (2) the chained accuracy sentinel's in-session staleness gate (S1=ACTIVE + stale → CRITICAL); (3) `AA1` freshness marker keeps updating on a skip (the data IS current — inputs verified unchanged), so staleness is always visible to the site.
  - **Must hash a CANONICAL projection, not raw bytes/JSON, for any source with volatile ordering/metadata** (the Schedule API especially) or every cycle false-detects "changed". Blobs are files → raw content-hash is fine.
  - **Fail-safe = recompute:** any probe error (fetch fails, hash can't compute, Sheet1 read fails) → full recompute, never skip. The short-circuit is a pure speedup; a miss costs time, never accuracy.
- [ ] **Step 5 — session-aware cadence:** with Stage 2 making cycles cheap, run 15-30 min in-session / hourly off-season without pile-up. Pairs with the chained sentinel so detection is immediate regardless of cadence.
  - **OWNER DECISION (2026-06-17): DEFER.** Owner raised the right objection to naive "GA adjourned → run 1×/day" gating: *interim committee meetings and other off-season events still appear on the calendar between sessions*, so cadence can't key purely off the S1 ADJOURNED flag — there may be real meetings/activity to capture. The gate must account for "is there anything on the forward calendar in the next N days" (ties into the Forward-calendar block idea below), not just session lifecycle. Revisit after the incremental flip ships. The S1 flag remains a necessary input but is **not sufficient** on its own.
- [ ] **Step 6 — INCREMENTAL STM (the real IN-SEASON lever; Stage 2 only helps off-season/quiet).** Gemini (2026-06-16) correctly flagged that the short-circuit (Step 4) almost never fires in-season (HISTORY changes constantly), and the active-session bottleneck is the full 60k-row STM re-run on every cycle a new action lands. **Decisive feasibility finding (code-read, 2026-06-16):** the STM has **NO cross-bill state** — the only cross-row state is `bill_locations[bill_num]` + `last_seen_date[bill_num]` (both bill-keyed); `docket_memory`/`convene_times`/schedule map are read-only inputs in the loop. So it's **per-bill decomposable** → reprocess only the bills whose history changed (reuse `_hash_history_rows_for_bill`, already used for LegEvent hydration), carry forward the rest.
  - **MEASURED in-season delta (real 2026 HISTORY, 65,367 rows / 3,645 bills):** typical active day **324 bills changed (8.9%)**, busiest (Mar 10) **1,236 (33.9%)**, crossover ~700-920/day (~20-25%). Per-CYCLE (estimated, spread over ~8 active hrs — HISTORY is date-only, no timestamps): **~120 bills/3h cycle (~30× fewer than 3,645)**, **~10/15-min cycle (~99%+)**. So Gemini's "only 12 bills" is right only at fine cadence; per-DAY it's hundreds. Incremental STM **+ faster cadence are synergistic**.
  - **Honest scope:** incremental STM saves the ~180s STM → ~6s (8min → ~5min in-season). **Phase 1 (245s fetches + the 3,310-row schedule loop) then becomes the new wall** — incremental STM is necessary, not sufficient, for sub-minute cycles.
  - **THE hard subtlety (why the differential oracle is mandatory):** it's NOT just HISTORY-changed bills. When the schedule/docket changes (constantly in-season), bills whose *resolved TIME* changes must ALSO reprocess even though their own history didn't move. So the incremental key per bill = hash(bill HISTORY rows) **+** the shared-input entries that bill depends on. A naive "only HISTORY-changed bills" engine silently drops time updates.
  - **BUILD ORDER (replay-sim-first = step 1 of the incremental STM, NOT an alternative):** (1) extract the STM into a replayable pure-ish function; (2) build the **differential-replay harness** — feed HISTORY day-by-day, run full STM at each step (the in-season measurement + the correctness oracle); (3) build the incremental engine; (4) at each replay step assert `incremental_output == full_output` across the WHOLE 2026 session; ship only when identical. The replay harness is the safety net that makes the most-dangerous-change-in-the-system buildable without silent corruption.
  - **STATUS 2026-06-17: the flip is MERGED (#157, flag-gated, dormant) — default off, NO production change on merge.** Validation: order-invariance ✅, cache shadow ✅ (3645 reused / 0 recomputed / match), day-by-day replay ✅ (28/28). `STM_INCREMENTAL_PRIMARY` env: `""`=full STM (default), `shadow`=full drives Sheet1 + incremental runs in isolation and proves events **and** breaker telemetry identical, `1`=incremental drives Sheet1. Reuse gated on cache-loaded AND the shared-input signature unchanged (`_compute_stm_shared_sig`, ONE shared definition). Primary mode is FAIL-SAFE (any incremental error → discard partial + full STM). ~9 review rounds caught real bugs: shadow-restore-in-try (→ try/finally, else corrupt Sheet1), PHANTOM events for a bill that left HISTORY (→ skip cached bills absent from `legevent_history_hashes`), `_floor_miss_dates` leak, corrupt-cache iteration guards. TYPE FIDELITY: `_reconstruct_stm_event` restores `AgendaOrder`'s int (cache str-coerces it; the shadow can't see type — locked by `test_incremental_flip.py`).
    - **Telemetry/breaker risk RESOLVED by construction:** reconstruct unchanged bills **through `_append_event`**, so `meeting_unsourced` / `rows_appended` / `invariant_violations` (the breaker inputs) are reproduced exactly — they are pure functions of the (identical) event set; `_unconfirmed` is computed from the final set. The earlier worry (counts only for changed bills) only applied to a *direct-append* reconstruction; routing reused events back through `_append_event` closes it. The `shadow` mode's telemetry diff is the proof.
    - **SUBTLE CATCH (`_reconstruct_stm_event`):** `_stm_event_key` `str()`-coerces every field, so the cache stores `AgendaOrder` (the ONLY int field, range −100..999) as a STRING. A naive `dict(zip(...))` reconstruction would write `"-1"` where a full run writes `-1` → a mixed-type Sheet1 column — and **the shadow can't catch it** (it str-coerces both sides). Fixed by restoring int type in `_reconstruct_stm_event` + locked by `tools/verification/test_incremental_flip.py`; `_STM_EVENT_INT_FIELDS` guards against a future non-string field being added silently.
    - **TELEMETRY PARITY (the deep finding, Gemini #157 high + owner decision 2026-06-17):** the STM moves ~25 counters; reconstruction-via-`_append_event` reproduces the breaker counters (exact) but NOT the STM-loop counters. Those split: **event-derived** (route/class/origin/floor — a 1:1 function of the cached event's `Origin`/`LegEventRoute`/`RefidClass`/`ScheduleClass`, so *reproducible*) and **per-row PROCESS** (`total_processed`, `dropped_noise`, `legevent_cache_hits/misses`, `legislation_event_attempted`, `*_recovered` — about rows/network the incremental SKIPPED, so **inherently irreproducible** without re-processing). **CALENDAR + breaker are 100% exact regardless.** Owner chose (2026-06-17) the **empirical** path: the shadow now logs the FULL per-counter delta on real cycles, so the event-derived reproduction gets built against ground truth (not blind-replicated), and the process-counter under-report is documented as inherent. Build order: shadow → read real deltas → reproduce event-derived counters in the reconstruction loop → shadow confirms only the (inherent) process counters differ → `=1`.
    - **Non-breaker telemetry — settled (NOT a reproduction TODO):** the STM's process counters (`dropped_noise`, `total_processed`, `legevent_cache_*`, `*_attempted`/`*_recovered`, `sourced_*`, `_floor_hit`/`_floor_miss`) describe work DONE, are NOT present in the final events, and feed nothing downstream (`_floor_hit/_floor_miss` are STM-internal; verified). In `=1` they correctly report only the changed bills processed. A partial event-derived mirror would be WRONG, not more complete, so it's deliberately not done. The shadow logs the full deltas observe-only (`all-telemetry-Δ`) so they're visible during the window. Full process parity would need per-bill delta caching — unnecessary for correctness.
    - **ROLLOUT (do NOT skip):** set repo var `STM_INCREMENTAL_PRIMARY=shadow`, confirm `✅ INCREMENTAL-PRIMARY SHADOW MATCH` (calendar + breaker) and zero `🚨 DIVERGENCE` over a window of real cycles **including a crossover-style busy day**, THEN set `=1`. Revert instantly by unsetting. CRITICAL alert (`dedup_key=stm_incremental_primary_divergence`) on any calendar/breaker divergence.

## ⚠️ Workbook capacity — API_Cache row retention + stale-tab cleanup (LIVE finding, sustainability_audit 2026-06-14, OWNER DECISION NEEDED)

**The finding (surfaced by `sustainability_audit` CAPACITY on its first live run):** the Mastermind DB workbook is at **79.7% of Google Sheets' 10M-cell cap** (7,969,640 / 10,000,000; ~2M headroom, 17 tabs). At the cap, the worker's Sheet1 write fails (`gspread.APIError [400] … above the limit of 10000000 cells` — the exact crash in `tools/cell_count_audit/audit.py`). The cell-ceiling guard (`LEGEVENT_WORKBOOK_CELL_CEILING=9.5M`) protects the LegEvent-cache writes but NOT Sheet1/API_Cache appends. Two contributors need a decision:

1. **`API_Cache` — 353,811 append-only rows, no row-retention (the structural risk).** The worker appends new `(Date,Committee,…)` schedule-cache entries every cycle (the `cache_sheet.append_rows` call in `calendar_worker.py`) and never prunes rows; it grows every session. The existing `trim_api_cache_cols.py` trims *padding columns* (26→6), not rows. **Options:** (a) session-scoped prune on rollover — drop prior-session rows (mirrors the LegEvent cache S1 fix / [[architecture/stress_test_failure_modes]] S1); (b) age-based retention; (c) dedup on `(Date,Committee,Location)`. **(a) is the cleanest and matches an existing pattern.** *Destructive (deletes cache rows — re-fetchable from LIS), needs careful design so time-recovery lookups aren't broken; needs owner go-ahead.*
2. **`C7_1a_RawCorpus` — 65,447 rows of DEAD data.** A one-shot corpus from the PR-C7.1a audit (`tools/c7_1a_audit/audit.py`), referenced by nothing in production. Deleting the tab (+ siblings `C7_1a_TokenStats`/`C7_1a_DLQ_Samples`/`C7_1a_Summary`) reclaims the cells immediately. *Whole-tab delete = irreversible; regenerable by re-running the audit; needs owner go-ahead.*

**Tracking:** `sustainability_audit` keeps `API_Cache` as an `unrecognised-tab` WARN until a policy is declared (register in `RETENTION_DAYS` or `BOUNDED_TABS`). Cross-ref [[architecture/stress_test_failure_modes]] Y5 + standing-open #1.

**Status 2026-06-14:** `C7_1a_RawCorpus` (+ siblings) **DONE** — archived to "Mastermind Archive" and removed from the live workbook ([[architecture/session_archive]]); cap 79.7%→75.3%. **`API_Cache` is PARKED by owner decision** — owner has their own ideas and wants a bigger conversation before any change; do NOT prune it unilaterally. It's regenerable scratch (not trend data), so it does NOT go in the session archive; the likely fix when revisited is a session-scoped prune (mirror the LegEvent cache S1 self-prune). The harness watches the cap, so there's runway.

## Session-archive auto-rollover hook (flagged 2026-06-14, post-#131; not urgent — fires at 2027 session open)
- [ ] Wire `tools/session_archive/archive.py snapshot-session` into the worker so a COMPLETED session's `Sheet1` is archived AUTOMATICALLY when the worker detects the active session changed from the last-archived one. The worker already detects rollover for the cache prune (`active_session` vs persisted) — same trigger; record the last-archived code in a state cell so it's idempotent. This is the "automatic" half of the owner's requirement; the manual `snapshot-session` mechanism already exists and was used for the 2026 first archive. The cross-session **trend-analytics** feature (per-committee survival rates) READS the archive and is a separate, later project — out of scope here.

## Forward-calendar block — upcoming meetings before they happen (flagged 2026-06-02 post-PR-#57/#58, real-work-prep priority)

**Strategic context:** Section 9's structural fix is *in flight* — PR #57 + #58 merged 2026-06-02, but live verification showed they're no-ops until the cache-capacity bug lands (PR #61 / PR-C7.1e) and the cache re-hydrates; see [[failures/assumptions_audit#62]]. (An earlier draft of this block said "structurally closed" — the same premature-victory mistake #62 documents. Corrected.) Once that's done, the next dynamic frontier for the 2027 session is showing lobbyists *upcoming* meetings — not just past actions. The product today is HISTORY.CSV-backed and shows "what happened in committee at time T." The real lobbyist surface is "what's on the schedule for the next 7-14 days?"

**Why this is the right next move for real-work readiness:** the structural router + LegEvent recovery handle past-action accuracy. The forward calendar is functionally NEW capability — a different signal source (Schedule API future-window) writing different row shapes (SCHEDULED-not-yet-happened). VA GA is currently adjourned, so we can ship the code with synthetic test fixtures and have it ready before 2027-01.

**Architecture (extends existing patterns, not a rewrite):**
1. **Data source — Schedule API future window.** `getschedulelistasync` returns the FULL session's schedule including future-dated meetings. The worker already calls this endpoint (line 2460); today it filters to `test_start_date ≤ meeting_date ≤ test_end_date` and the viewport slice further filters to `[scrape_start, scrape_end]`. Extend the viewport on the upper end. **⚠️ Both the fetch filter AND the final viewport slice must use the new `effective_scrape_end` upper bound (Gemini PR-#60 finding):** the worker fetches against one bound but the viewport slice (`final_df = final_df[... Date <= scrape_end]`) re-filters before Sheet1 write. If the slice still uses the old `scrape_end`, every future-dated row we just fetched gets silently dropped before write. Thread `effective_scrape_end` through to the slice, not just the fetch.
2. **Effective viewport upper bound.** New constant `FORWARD_WINDOW = timedelta(days=14)` (configurable). `effective_scrape_end = min(test_end_date, max(scrape_end, today + FORWARD_WINDOW))`. Keeps the upper bound within-session (no spurious 2028 entries) and capped at +14 days (no mile-long calendar when a session has months of scheduled meetings). **Two type/semantics traps (Gemini PR-#60 findings):**
   - **`today` must be a tz-naive `datetime`, not `date.today()` (TypeError risk).** `test_end_date` / `scrape_end` are tz-naive `datetime` objects in the worker; `min()`/`max()` between a `date` and a `datetime` raises `TypeError`. Build `today` from the existing ET `now` helper (`datetime.now(pytz.timezone('America/New_York')).replace(tzinfo=None)`, normalized to midnight) so all operands are the same type. `FORWARD_WINDOW` is a `timedelta` so `today + FORWARD_WINDOW` is a `datetime`.
   - **Only extend forward in a LIVE/in-session run, not a pinned investigation (reproducibility).** When `scrape_end` is pinned to a historical date via `investigation_config.py`, real-world `today` is far later, so `max(scrape_end, today + FORWARD_WINDOW)` collapses to `today + FORWARD_WINDOW` → capped at `test_end_date` → the worker scrapes the WHOLE session, silently ignoring the pinned `INVESTIGATION_END`. Guard: only apply the forward extension when the run is live (e.g. `scrape_end >= today - small_epsilon`, or an explicit `IS_LIVE_RUN` flag), so pinned investigations stay reproducible at their configured window.
3. **Row shape — distinctive Origin.** Schedule API future-dated entries get `Origin = "scheduled_future"` (new enum value). HISTORY-backed (past) entries keep their existing Origins. The chokepoint's I2 validator (`_VALID_ORIGINS`) gets the new value added.
4. **Reconciliation — natural transition as future becomes past.** Each cycle re-fetches the Schedule API. As "today" advances, a previously-future meeting either:
   - Has HISTORY rows now → the HISTORY-backed row supersedes the future entry (existing logic; structural router classifies the action).
   - Has no HISTORY rows → the meeting is "in progress today" or "happened but no bills moved" → stays as `scheduled_future` until it's clearly in the past, then either gets a HAPPENED marker (if HISTORY shows up later) or stays in the calendar as "no bills moved."
5. **X-Ray section — `Section X: Upcoming meetings (next 14 days)`.** Filters Sheet1 rows where `Origin == "scheduled_future" AND meeting_date > today`. Renders as a calendar widget grouped by date.
6. **Cancellation handling.** Schedule API already exposes `IsCancelled` (line 2472). Cancelled future meetings render with strikethrough + `Status="CANCELLED"`. No code change needed beyond the section's display.

**Dynamic-safety considerations:**
- Schedule API may return MORE fields in 2027 than today (LIS adds metadata). The worker already does defensive `.get()` reads; verify no `dict[key]` accesses on the Schedule API response path.
- A meeting that's scheduled today + has bills move TODAY → both `scheduled_future` row and HISTORY-backed rows would exist on the same meeting until `meeting_date < today`. Dedup: if a HISTORY row exists for the meeting, suppress the `scheduled_future` placeholder (HISTORY is the source of truth). **⚠️ Dedup key must NOT be just `(date, committee)` (Gemini PR-#60 finding) — too coarse.** A committee can meet twice in one day (morning + afternoon), and subcommittees normalize to the same parent name, so a single HISTORY row would wrongly suppress an unrelated `scheduled_future` placeholder for the *other* meeting that day. Use a finer key — `(date, committee, time)` (distinguishes morning/afternoon sittings) or `(date, committee, bill)` (suppress the placeholder only for meetings whose bills actually moved). Prefer `(date, committee, time)` since the Schedule API carries the meeting time and that's the natural identity of a sitting; fall back to bill-level suppression only if time granularity proves insufficient.
- Sheet1 capacity (currently 29.2% of 10M-cell cap) easily absorbs +14 days × 50 meetings/day = ~700 cells/cycle. No headroom concern.
- The structural router (`_route_for_row`) currently returns `""` for rows without cached LegEvent (true for scheduled_future rows by definition — no LegEvent until the meeting happens). The X-Ray's full-column drift scan (PR #57 fold-in) treats `""` as `"blank"` → no false drift alerts on the new rows.

**Testing approach (since VA GA is adjourned and no real future data exists today):**
- Synthetic Schedule API fixture: inject mock future-dated entries via `pages/v2_shadow_test.py` "Manual upload" mode (the existing manual-upload pattern is the test seam).
- A pytest-style unit test that calls the worker's row-processing on synthetic data and asserts the resulting Sheet1-shape includes `scheduled_future` rows.
- A workflow_dispatch tool that POSTS synthetic Schedule API rows into a test spreadsheet and runs the worker against it. Smoke-tests the full pipeline.

**Sequencing:**
1. **Step 1a (DONE — PR-FC1, 2026-06-03):** the date-window FOUNDATION shipped — `FORWARD_WINDOW = timedelta(days=14)` + the pure, unit-tested `compute_effective_scrape_end(scrape_end, test_end_date, today)` (both Gemini #1 tz-safety + #2 pinned-reproducibility findings baked in: pinned/historical runs return scrape_end unchanged, live runs extend +14d capped at session end), wired into the viewport slice (Gemini #4), and `scheduled_future` registered in `_VALID_ORIGINS`. **Verified no-op on the current adjourned session** (scrape_end pinned in the past). NO producer yet.
   - **Step 1b (next):** the row-GENERATION — turn Schedule-API meetings with `meeting_date > today` into `scheduled_future` master_events rows (the risky part; touches the Schedule-API→rows path). Worker writes future rows. Still no X-Ray change.
2. **Step 2 (small):** X-Ray Section X — read `Origin = "scheduled_future"` rows, render as upcoming-meetings widget.
3. **Step 3 (med):** dedup + reconciliation — when HISTORY catches up to a previously-future meeting, suppress the duplicate. Test the boundary handoff.
4. **Step 4 (synthetic-test):** ship the workflow_dispatch tool with synthetic-injection capability so we can validate the 2027 flow without waiting for January.

**Owner guardrails:** same as today — Standard #1 / #4 / #6 / #8. The forward-calendar adds NEW dynamic surface but doesn't change the existing safety story (text-parsing forbidden, source-miss visibility maintained, etc.).

## ~~New-Verb Canary — drift detection at cycle 1~~ (REJECTED 2026-04-28)
- ❌ **REJECTED by owner 2026-04-28** as a band-aid that creates
  perpetual manual engineering debt. The end state still required a
  developer to hardcode each new verb into a lexicon file — unscalable
  to 50 states and to vocabulary drift within VA. A canary that fires
  visibility events at cycle 1 only shortens the time-to-detection;
  it does not change the response shape, which remains "human reads
  alert, human writes code." Replaced by the structural-classifier
  direction below. Audit trail preserved here so the rationale is
  not lost on next read.

## Structural classifier as source of truth — LegislationEvent over text patterns (flagged 2026-04-28, IMPLEMENTED 2026-05-03 in PR-C7)
- ✅ **IMPLEMENTED 2026-05-03 — PR #41 (in flight, awaiting bot re-review on commit `45c72b5`).** Time-recovery side of the pivot ships as PR-C7. Classification side deferred to PR-C7.1 (Sheet1 `LegEventType` column + X-Ray reads it). See [[log#2026-05-03-pr--pr-c7-opened-pr-41--drop-verb-gate--cross-cycle-persistent-legevent-cache]] and [[state/current_status]] for current state.
- [ ] **The architectural pivot.** Replace the text-pattern verb gate
  with structural data from the LIS LegislationEvent API as the
  classifier of record. The text-pattern architecture
  (`KNOWN_NOISE_PATTERNS`, `KNOWN_EVENT_PATTERNS`, `MEETING_VERB_TOKENS`,
  `MEETING_ACTION_PATTERNS`, `ADMINISTRATIVE_PATTERNS`,
  `ADMIN_OVERRIDE_PATTERNS`) doesn't scale: each new verb, each new
  session, each new state requires a hand-edit to a hardcoded list.
  The PR-C6 full-session stress test surfaced 997 meeting bugs
  precisely because new vocabulary entered HISTORY.CSV between the
  Feb 9-13 crossover sample and the rest of the session.
  **Why structural wins:** every state's bill-tracking system exposes
  SOME structured event API (VA's LegislationEvent, Congress.gov bulk
  data, NCSL state-legislatures aggregator). The structural API tells
  us WHAT happened — vote, report, reading, referral — without us
  parsing free-form text. Use it as the classifier of record; text
  patterns become a last-resort fallback for rows the structural data
  doesn't cover.
  **Concrete code move for VA (PR-C6.3 alternative direction):**
    1. Remove the `MEETING_VERB_TOKENS` gate from the LegislationEvent
       fallback at `calendar_worker.py:2522`. Today, a row only attempts
       LegEvent recovery if its outcome contains a verb in the allowlist
       — that is the verb-list dependency we are escaping.
    2. Add a persistent cross-cycle LegEvent cache (keyed by
       `(bill, session)`, persisted between worker runs in a sibling
       sheet or a small SQLite blob). The endpoint returns the bill's
       whole event history in one call, so a cache hit is a free
       in-memory lookup. Cost stays bounded as the cache fills.
    3. With #1 and #2 in place, ANY `journal_default` row attempts
       LegEvent recovery; matching events backfill time/committee.
       The 994 meeting bugs from the PR-C6 stress test should collapse
       without adding a single line to `MEETING_VERB_TOKENS`.
    4. The remaining tail (LegEvent has no matching event for the row)
       lands in a residual `unsourced_no_legevent` bucket — visible,
       counted, far smaller surface than the current verb-list
       maintenance burden.
  **Risk to manage:** PR-C3 (PR #30) hung the worker on N+1 LegEvent
  fetches against the LIS WAF — the original sin that drove the
  per-cycle cache in PR-C3.1 ([[failures/assumptions_audit]] #42).
  Going from "verb-gated" to "all journal_default rows fire LegEvent"
  enlarges the candidate set by ~15× per cycle. The per-cycle cache
  alone may not be enough; the cross-cycle cache (item #2 above) is
  what makes the move safe. Pre-merge audit MUST size
  `unique_bills_in_journal_default × expected_calls_per_bill` against
  the LIS WAF rate-limiter before shipping.
  **For 50 states:** each new state plugs in ONE structural-event
  adapter that normalizes its API response into a shared internal
  schema `(bill, date, chamber, action_type)`. The text pattern lists
  get archived as the VA-only fallback they already are. No more
  per-clerk verb maintenance.
  **Connects to:** [[failures/assumptions_audit]] #6 (Noise Words
  Negative Filter — names this risk class); CLAUDE.md Standard #6
  (50-state isolation); CLAUDE.md Standard #3 (data-driven, not
  text-driven — structural identifiers over text parsing).

## Per-state lexicon extraction — `lexicons/va.py` (flagged 2026-04-28, PR-C6 stress test)
- [ ] Extract every VA-specific pattern list from `calendar_worker.py`
  and `pages/ray2.py` into a single `lexicons/va.py` module. The
  pattern lists in scope (currently duplicated across files):
  `KNOWN_NOISE_PATTERNS`, `KNOWN_EVENT_PATTERNS`, `MEETING_VERB_TOKENS`,
  `MEETING_ACTION_PATTERNS`, `ADMINISTRATIVE_PATTERNS`,
  `ADMIN_OVERRIDE_PATTERNS`. The X-Ray and worker today carry partly
  overlapping copies — drift is silent and only caught by manual diff.
  **Why now:** PR-C6.3 will add verbs to the worker's
  `MEETING_VERB_TOKENS` to recover 994 lost meeting times. The X-Ray's
  `MEETING_ACTION_PATTERNS` has its own list; both need the same edit
  to stay aligned. A single source of truth eliminates the drift class.
  **50-state vector:** CLAUDE.md Standard #6 ("every VA-specific pattern
  must be isolated and swappable") names this — adding state #2 should
  be `lexicons/<state>.py` plus a config flag, NOT a code fork. Keeping
  this on the deferred list because it's a refactor with non-trivial
  blast radius and PR-C6.3/C6.4/C6.5 should land first to stabilize the
  current verb set before extracting it.
  **Tagged in:** CLAUDE.md Standard #6.

## ✅ DONE — L3b Nightly Audit — Schedule_Witness retention owner (flagged 2026-04-24; SHIPPED #126, 2026-06-14)
- [x] **SHIPPED in PR #126** as `tools/witness_retention/prune.py` + `.github/workflows/witness_retention.yml`. Deletes the contiguous leading prefix of `Schedule_Witness` rows whose `seen_at_utc < now − 90d`; aborts on schema drift; no-op when nothing expired. The workflow **joins the worker's `calendar-worker` concurrency group** (`cancel-in-progress: false`) → exclusive tab access, no append/delete race, zero worker-workflow change. Caught by `sustainability_audit` CAPACITY (asserts no Witness row older than the horizon). *(Note: surfaced by the sustainability audit, which found this had been a `TODO` the whole time despite stress-test Y5 claiming "retention prune exists.")* Original design notes below for history:
  **Context:** PR-C2's original design pruned the witness tab inside the
  15-min cycle (`append_rows` + `col_values(1)` + `delete_rows` on the same
  tab). Gemini round-1 concern #2 flagged this as a documented
  eventual-consistency race in the Sheets API — under load the prune can
  silently delete rows we just appended, or skew the retention boundary.
  The in-cycle prune was removed in the PR-C2 round-2 patches. Retention
  is now enforced by an L3b Nightly Audit which runs outside the 15-min
  hot path, reads the witness tab under exclusive use, and deletes rows
  whose `seen_at_utc` < `now_utc - 90d`.
  **Canary in place:** the 15-min cycle still reads `col_values(1)` and
  surfaces `witness_rows` in `source_miss_counts` + `witness_canary_over_threshold`
  WARN when rows > 500_000 — so L3b-audit lag is visible.
  **Tagged in:** [[architecture/calendar_pipeline#Part B — `Schedule_Witness` change-feed tab]]
  and in code comments at the canary site.

## Witness cache-carryover scope filtering (flagged 2026-04-24, PR-C2 post-merge)
- [ ] Filter `api_schedule_map` keys to a bounded date window before the
  `Schedule_Witness` delta diff so historical cache entries outside the
  active scrape window stop emitting `CHANGED` rows on every cycle.
  **Context:** First post-merge cycle showed `CHANGED` deltas for cached
  meetings dated Nov 2025 - Jan 2026 — well outside the Feb 9-13 scrape
  window. Mechanism: `api_schedule_map` is seeded from ALL `API_Cache`
  rows at `calendar_worker.py:1221` with no date filter. The live-loop
  date filter at `:1332` scopes only the *write* side; the delta diff at
  `:1472` then iterates the FULL map. The `{Location}`-only burst guard
  correctly suppresses Location-only changes, but any historical entry
  where SortTime/Status also drifts still emits a `CHANGED` row — noise
  for meetings the witness isn't responsible for tracking.
  **Fix:** Filter `api_schedule_map.items()` to keys whose
  `meeting_date >= scrape_start - <buffer>` immediately before the diff
  loop. Preserves Part C reconciliation's full witness index (it reads
  the tab via `col_values()`, independent of this filter).
  **Tagged in:** [[architecture/calendar_pipeline#Part B — `Schedule_Witness` change-feed tab]]

## PR-C2.1 — Playwright historical scraper (deferred from PR-C2)
- [ ] When Part C emits `CONFIRMED BLIND-WINDOW LOSS` for a date, launch a
  Playwright scrape of the LIS Meeting Schedule web page for that
  historical date so missing times can be filled in. Gemini correction
  (2026-04-24): the LIS Meeting Schedule page has a date-picker that
  exposes historical schedules, so the scraper CAN act as a time machine
  — Part C elevates from "detect blind-window loss" to "recover missing
  times where possible".
  **Must-have (Gemini round-2 concerns #2 and #3):**
  - Use `wait_for_selector()` bound to the actual schedule-table DOM
    element. Do NOT use `wait_for_load_state("networkidle")` — bloated
    government sites rarely reach true network idle (broken background
    trackers), causing indefinite hangs.
  - Per-date timeout ≥ 15 seconds. The prior plan's 5s budget is too
    tight for LIS during peak session and produces false-positive
    timeouts on slow historical-database queries.

## API_Cache historical Location backfill (flagged 2026-04-24, PR-C2 post-merge)
- [ ] Backfill `Location` on `API_Cache` rows that predate the PR-C2
  schema migration. The migration only writes `F1="Location"` in the
  header; pre-existing rows stay rectangular via `""` padding from
  `get_all_records()` and never receive a real Location value.
  **Context:** Post-merge inspection showed `API_Cache` rows for
  Nov 2025 - Dec 2025 with `Location=""` while the live LIS API returns
  real values (Senate Room A, House Chamber, Virtual Meeting, etc.). The
  witness `{Location}`-only burst guard correctly suppresses the
  first-cycle backfill noise on the witness, but the cache itself stays
  empty — every historical row is permanently degraded for downstream
  consumers (X-Ray, Sheet1 location resolution, future analytics).
  **Channel:** PR-C2.1's Playwright scraper is the natural backfill path
  — it already revisits historical schedules for `CONFIRMED BLIND-WINDOW
  LOSS` time recovery, and Location lives one DOM tier from time on the
  same page. Folding Location backfill into the same scrape avoids a
  second pass through LIS for the same dates.
  **Tagged in:** [[ideas/future_improvements#PR-C2.1 — Playwright historical scraper (deferred from PR-C2)]]

## Notification Routing (flagged 2026-04-24, PR-C2)
- [ ] Re-route PR-C2 CRITICAL alerts to a dedicated monitoring channel.
  **Context:** PR-C2 emits two CRITICAL classes via `push_system_alert` (so
  they surface as `SYSTEM_ALERT` rows in Sheet1/Bug_Logs):
  1. `y1_stale::*` — cursor older than 30 days (worker offline > 30d).
  2. `gap_reconciliation_oversized::*` — gap > 7 days, reconciliation cap
     hit, manual review required.
  3. Any `gap_critical::*` (gap > 60 min) — 4+ missed 15-min cycles.
  Owner (Tucker) flagged during PR-C2 scoping that these may eventually
  want a dedicated dashboard or push channel (e.g. email, pager, separate
  Streamlit alert panel) rather than routing through generic `SYSTEM_ALERT`
  rows. The 7-day cap alert in particular signals the scenario where
  blind-window losses cannot be confirmed programmatically and require
  human judgement — exactly the kind of signal that should not get buried
  in Bug_Logs if alert volume grows. Tagged in
  [[architecture/calendar_pipeline#Part C — Gap-Triggered Reconciliation (PR-C2)]]
  and in code comments on the two alert sites.

## Bug_Logs routing for calendar_worker (flagged 2026-04-24, PR-C2 post-merge)
- [ ] Wire `calendar_worker.py` to write categorized alerts to the
  `Bug_Logs` tab (PR-A's `source_miss_counts` denominator buckets,
  PR-C1's circuit-breaker trips, PR-C2's gap/witness/reconciliation
  alerts) rather than only routing them through `SYSTEM_ALERT` rows on
  `Sheet1`.
  **Context:** Post-merge inspection confirmed the `Bug_Logs` tab is
  empty for `calendar_worker`. Today, `push_system_alert()` appends to
  the in-memory `alert_rows` list, which lands as `SYSTEM_ALERT` rows in
  the cycle's `Sheet1` overwrite. `Sheet1` is rewritten on every cycle —
  alerts disappear once a healthy cycle ships. `Bug_Logs` exists in the
  workbook (only `backend_worker.py` writes there).
  **Why it matters now:** PR-C2's CRITICAL alerts (`y1_stale`,
  `gap_reconciliation_oversized`, `gap_critical`) deserve durable
  history per the [[ideas/future_improvements#Notification Routing (flagged 2026-04-24, PR-C2)]]
  entry above. Bug_Logs routing is a precondition for any future
  dashboard or push channel consuming those rows, since `Sheet1` is
  ephemeral while `Bug_Logs` is append-only. Already partially captured
  under "High Priority (Before v2 Merge)" below; this entry is the
  concrete post-PR-C2 confirmation that the gap exists and matters.
  **Tagged in:** [[architecture/calendar_pipeline]]

## High Priority (Before v2 Merge)
- [ ] Nightly session/committee discovery bot (Session API + Committee API)
- [ ] Bug_Logs integration in calendar_worker (currently only in backend_worker.py)
- [ ] Mismatch categorization with severity levels instead of suppression
- [ ] Runtime optimization (currently ~4-5min, target <3min)

## Medium Priority (Post-Merge)
- [ ] Reconciliation job: nightly diff of Sheet1 vs LIS Schedule API
- [ ] Circuit breaker: if zero events on a weekday during session, halt and alert
- [ ] Historical trend dashboard (committee activity patterns over sessions)
- [ ] Stale data detection: alert if API_Cache hasn't been updated in >24hrs during session

## Low Priority (Multi-State Expansion)
- [ ] Abstract Virginia-specific patterns into swappable config
- [ ] State adapter interface (committee codes, API endpoints, data formats)
- [ ] National committee name normalization
- [ ] Cross-state legislative intelligence (similar bills in different states)

## Performance Ideas
- [ ] Profile HISTORY.CSV iteration — possible vectorization with pandas ops
- [ ] Batch Google Sheets writes instead of clear+update
- [ ] Lazy agenda PDF extraction (only fetch if bill list is empty from docket)
- [ ] Cache Committee API response (changes only at session start)

## Dynamic-environment readiness (added 2026-06-02, owner mandate)
We validate against a FROZEN, complete session; the product's real job is the LIVE session. These design for that — see [[state/current_status#Why the remaining work is DESIGN-FOR-DYNAMIC, not static cleanup]] and [[log#2026-06-02 decision]].
- [ ] **Chronological-replay simulation** — feed HISTORY.CSV day-by-day in date order and confirm the worker/router/cache handle incremental arrival, a bill's state evolving across days, and late-breaking actions. The ONE dynamic test runnable on static data, pre-launch. Validates the structural router + cache stay correct as data accrues, not just on the complete snapshot.
- [ ] **Forward calendar (upcoming meetings before they happen)** — the real dynamic frontier and owner-flagged hardest future challenge. All work to date is HISTORY-backed (past actions). Requires the Schedule API future-window as the signal source + reconciliation against actual outcomes as days pass (predicted meeting → did it happen / reschedule / cancel). Different success metric ("did the predicted meeting occur as scheduled?"). Scope after C7.1b closes.
- [ ] **Bot-reviewer continuity** — Gemini Code Assist GitHub bot sunsets (consumer install blocked 2026-06-18, reviews cease 2026-07-17; per Google's deprecation page the for-individuals IDE extension + Gemini CLI stop 2026-06-18 too, migration target "Antigravity"). This is the free `gemini-code-assist[bot]` PR reviewer only — distinct from any consumer Gemini chatbot subscription, which is unaffected. **Codex (`chatgpt-codex-connector`) is unaffected and stays as reviewer #1.** Replacement candidates for the second pair of eyes (all free for public repos):
    - **CodeRabbit** — free Pro tier for public/OSS repos; closest drop-in to the Gemini bot's inline-PR-comment UX.
    - **Qodo PR-Agent** (formerly CodiumAI, open-source, ~8.5k★) — self-host via GitHub Action with our own LLM key; works with any model incl. local. Most control, no vendor lock-in.
    - **GitHub Copilot code review** — included if we ever hold a Copilot seat; native to the PR surface.
    - Fallback with zero new vendor: **Codex alone + the tightened 15-point self-audit** (already covers the bug classes the bots historically caught). Decide before mid-July; parked until C7.1b closes.

## ~~Structural migration of the Part C reconciliation verb pre-filter~~ — DONE (Part C, 2026-06-13)

DONE: the Part C gap-recovery check now uses a recorded-vote `RefidClass` signal
(`VOTE_COMMITTEE`/`VOTE_FLOOR`) instead of `MEETING_VERB_TOKENS` — cache-independent (it runs
before LegEvent hydration, so `route_event` was unavailable; computed from `History_refid` + the
VOTE.CSV id set). Measured MORE precise (drops non-session Sunday false-positives). The worker's
`MEETING_VERB_TOKENS` constant was removed — **the worker is now fully text-free on the meeting
path.** The only remaining verb lists are in OFFLINE standalone tools (their own copies, not
imports): `tools/crossover_audit/diff_sheet1.py` and `tools/meeting_bug_triage/`. Migrating those
is optional (offline, not the lobbyist/worker path).

## [2026-09-29] Confidence rank on each member guess (owner idea)

Owner: *"label what percentile of confidence they are at ... so we know where to spend more and less time."* Show each
guess's rank among all calls ("among our surest 30%") with its measured hit rate, instead of three labels. 2026 locked
test by decile: 99.5 / 98.8 / 98.4 / 96.0 / 95.4 / 91.8 / 86.3 / 74.5 / 63.7 / 54.3 in 100 ([[testing/first_vote]]).
Caveats: (1) rank says how sure we are of the vote, NOT whether a call can change it — nothing measures movability;
(2) cut points must be frozen from earlier years; (3) conflicts with the standing "labels only, no per-member
percentages" rule and the owner's "UI is fine for now" — mockup + owner decision before any build.
