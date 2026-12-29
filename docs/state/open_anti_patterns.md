---
tags: [state, live, debt, anti-pattern]
updated: 2026-12-28
status: active
answers: what known problems are still in the code
---

# Open Anti-Patterns in Code

> **Open as of 2026-12-24:** #10 (theoretical), #21 (bill class for carried bills, partly fixed), #22 (same-day Virginia
> actions, decide before Jan 13), #23 (Virginia events naming the wrong committee), #24 (alarms that cannot clear by themselves), #26 (members with no party dropped from vote calls). Everything else below is history.

> **BACKLOG AUDITED 2026-07-07 (owner asked to clear it): essentially PAID DOWN.** #1-#7 + #9 resolved
> (PR#25 / PR-B / PR-C7.0.6); **#8 confirmed RESOLVED** by the C8 route-first admin classification; **#10 is
> the only genuinely-open item** — a THEORETICAL `nan or default` WARN in the STM body, correctly deferred:
> the STM is output-affecting + accuracy-critical, and Standard #7 forbids changing it on a hunch, so it
> needs a DATA-CONFIRM pass (does each flagged field ever go NaN?) via the incremental-STM oracle before any
> fix. Not marathon-tail work. So there is no actionable silent-fallback debt right now.

Live debt tracker for the "silent source-miss" anti-pattern surfaced in [[failures/pr22_post_mortem]]. Each entry is code that swallows a missing source signal into an invisible default. The governing rule is [[workflow/source_miss_visibility]].

This page is the counterpart to [[failures/gemini_review_patterns]] but for debt that is known-live-in-code, not just caught-in-review.

**Severity labels** use CLAUDE.md Standard #4 (`INFO` / `WARN` / `CRITICAL`):
- `CRITICAL` — data integrity at risk (silent data loss, a metric that is structurally wrong).
- `WARN` — unexpected but non-breaking (provenance loss, alert not routed to the right place).
- `INFO` — expected edge case.

---

## 1. `calendar_worker.py` ~line 1181 — silent `"Journal Entry"` default

**Status:** resolved-in-PR#25 (branch `claude/worker-source-miss-visibility`). Tag + alert + Origin column landed.

**Severity:** `CRITICAL` — data integrity at risk; root disease of the Section 9 metric illusion.

```python
time_val = "Journal Entry"
sort_time_24h = "23:59"
matched_api_key = find_api_schedule_match(...)
if matched_api_key:
    time_val = api_schedule_map[matched_api_key]["Time"]
# else: row silently keeps "Journal Entry"
```

**Problem:** When the Schedule API lookup misses, the row's time silently becomes `"Journal Entry"`. No tag, no alert, no provenance column. Later (~line 1269) the string gets renamed to `"📋 Ledger Updates"`, making source-miss rows indistinguishable from real admin entries. Every Section 9 bug flows through this path.

**Fix plan:** Replace with visible `"⏱️ [NO_SCHEDULE_MATCH]"` tag + `Bug_Logs` row (`TIMING_LAG`, severity `WARN`). Preserve provenance via an origin column.

**Blocked on:** User approval for the worker-instrumentation PR (see [[state/current_status#Next PR (proposed, not yet approved)|Next PR]]).

---

## 2. `calendar_worker.py` ~lines 1248-1261 — ephemeral filter silent drop

**Status:** resolved-in-PR#25. Counter + deduped `push_system_alert` added on the drop branch; `dropped_ephemeral` now surfaces in X-Ray Section 0.

**Severity:** `CRITICAL` — silent row loss on source miss.

```python
for ev in master_events:
    if bool(ephemeral_pattern.search(ev["Outcome"])) and ev["Time"] == "Journal Entry":
        ...
        if not was_scheduled:
            continue  # silently drops row
```

**Problem:** Rows with ephemeral language and no Schedule API match get `continue`-dropped with no counter, no log, no categorized alert. Pure data loss on source miss.

**Fix plan:** Replace `continue` with `alert_rows.append({...})` + increment a `dropped_ephemeral` counter displayed in X-Ray Section 0.

---

## 3. `calendar_worker.py` ~lines 1158-1167 — selective Memory Anchor tag

**Status:** resolved-in-PR#25. Admin-verb path now emits `📝 [Memory Anchor: admin]`; dynamic-verb path keeps `⚙️ [Memory Anchor]`. Both increment `unsourced_anchor`.

**Severity:** `WARN` — provenance loss on admin-verb Memory Anchor fallbacks.

```python
else:
    # Dynamic Nameless (Memory Anchor)
    event_location = bill_locations[bill_num]
    is_dynamic_verb = any(v in outcome_lower for v in DYNAMIC_VERBS)
    if is_dynamic_verb and "Floor" not in event_location:
        outcome_text = f"⚙️ [Memory Anchor] " + outcome_text
```

**Problem:** Memory Anchor fallback is only tagged when the action is a dynamic verb. For admin verbs resolved via Memory Anchor, the row silently inherits `bill_locations[bill_num]` with no tag. Can't distinguish Memory-Anchor-derived rows from structurally-resolved rows downstream.

**Fix plan:** Tag every Memory-Anchor-derived row regardless of verb class (different tag variants if needed: `[Memory Anchor — dynamic]` vs `[Memory Anchor — admin]`).

---

## 4. `calendar_worker.py` ~lines 1269-1275 — Journal → Ledger rename erases provenance

**Status:** resolved-in-PR#25. `Origin` column added to every `master_events` append; Ledger-Updates collapse now gates off `Origin.isin(['journal_default', 'floor_miss'])` instead of the renamed Time string, so provenance survives the rename.

**Severity:** `WARN` — provenance loss; enabler for #1's invisibility (borderline `CRITICAL` because without it #1 would already be surfaced).

```python
journal_mask = final_df['Time'] == 'Journal Entry'
if journal_mask.any():
    final_df.loc[journal_mask, 'Committee'] = '📋 Ledger Updates'
```

**Problem:** Traceability lost at this rename. Downstream X-Ray cannot distinguish "we couldn't time this meeting action" from "this is a legitimate admin entry." Both look identical.

**Fix plan:** Add an `Origin` column (values: `scheduled`, `no_match`, `ephemeral_drop`, `memory_anchor`, `admin_intended`) that survives the rename. X-Ray Section 9 filters on `Origin == "no_match"` instead of fuzzy text matching.

---

## 5. `calendar_worker.py` ~line 756 — `except Exception as e: print(...)` cache fallback

**Status:** resolved-in-PR#25. `print` retained for logs; categorized `push_system_alert(..., category="API_FAILURE", severity="WARN", dedup_key="cache_read_failure")` added alongside.

**Severity:** `WARN` — alert not routed to Bug_Logs (still visible in stdout, so not silent, but not categorized either). Same family as #1-4.

**Problem:** `print()` is not a categorized alert. If the cache sheet read fails in GitHub Actions, the failure appears only in stdout, not in `Bug_Logs`. Violates CLAUDE.md Standard #4 (self-describing errors).

**Fix plan:** Replace `print` with `push_system_alert(..., category="API_FAILURE", severity="WARN")`.

---

## 6. `calendar_worker.py` viewport slice silently dropped `SYSTEM_METRICS` row

**Status:** resolved-in-PR-B (branch `claude/pr-b-metrics-visibility-diagnostic`).

**Severity:** `CRITICAL` — the entire denominator was invisible in production despite the counters running correctly.

```python
# BEFORE PR-B
scrape_start_str = scrape_start.strftime('%Y-%m-%d')
scrape_end_str = scrape_end.strftime('%Y-%m-%d')
final_df = final_df[(final_df['Date'] >= scrape_start_str) & (final_df['Date'] <= scrape_end_str)]
```

**Problem:** PR-A stamped the `SYSTEM_METRICS` row with `Date=today` so it'd land in Sheet1 on every run. The viewport slice then filtered to the investigation window (Feb 9-13, 2026). The metrics row's date (2026-04-16) fell outside the window and was silently dropped before Sheet1 was written. X-Ray Section 0 rendered blank even though upstream instrumentation was correct. Classic "meta rows are not business rows" injection bug.

**Fix (PR-B):** Exempt `Origin in {system_alert, system_metrics}` from the window mask: `final_df = final_df[in_window | is_system]`. Also logged as [[failures/gemini_review_patterns]] #36.

---

## 7. Source-miss rows carried no diagnostic trail

**Status:** resolved-in-PR-B.

**Severity:** `WARN` — triage friction, not data loss.

**Problem:** PR-A tagged NO_SCHEDULE_MATCH rows visibly but stored nothing about what the matcher was looking for or what LIS *did* schedule that day. Every investigation of the 9 in-window bugs would have started with "add a print and re-run the worker."

**Fix (PR-B):** New column `DiagnosticHint` populated only on `journal_default` / `floor_miss` rows with `loc='<bill_locations[bill]>'; api_<date>=[<committee>@<time>; ...]` (nearest-3 same-chamber candidates). X-Ray Sections 4d, 9 sample rows, and the Ledger Health Check expander surface the column. Also logged as [[failures/gemini_review_patterns]] #37.

---

## 8. `⏱️ [NO_SCHEDULE_MATCH]` tag fires on admin-verb rows

**Status:** RESOLVED-by-PR-C7.1g (confirmed 2026-07-07). `route == "admin"` rows now route to the terminal
`admin_default` origin (deliberately timeless, no `find_api_schedule_match` miss-tag) — see
`calendar_worker.py` ~L3880-3917. Admin verbs no longer dilute the NO_SCHEDULE_MATCH signal; the structural
router's route-first classification made this fall out exactly as the fix-plan's option (a) predicted.

**Severity:** `INFO` — no data integrity impact; cosmetic/scope issue in instrumentation. Admin rows correctly land in Ledger Updates; the extra tag is noise, not a wrong classification.

**Problem:** The audit surfaced 423 Sheet1 rows in the crossover window with `Time='⏱️ [NO_SCHEDULE_MATCH]'` whose outcomes are unambiguously admin verbs (e.g. "Placed on Finance Agenda", "Placed on Appropriations Agenda"). These rows were never supposed to find a Schedule API match — the worker runs `find_api_schedule_match()` on every journal_default row regardless of verb class, and tags the miss the same way whether a meeting was expected or not. Side effect: in X-Ray, the NO_SCHEDULE_MATCH signal is diluted by 47× (423 non-bugs for every 9 bugs), reducing its usefulness as a triage filter.

**Fix plan:** Either (a) skip `find_api_schedule_match()` entirely when the outcome matches admin-verb patterns, or (b) classify the tag by verb class up-front so X-Ray can filter to meeting-verb misses only. Option (b) keeps more instrumentation data; option (a) is simpler. Defer until PR-C scoping is settled — might even fall out of Class 1/Class 2 fixes if they tighten the resolution path.

**Blocked on:** none; parked as deferred polish.

---

## 9. `calendar_worker.py` ~line 1272 — persist reads `e.get("EventID", "")` but API field is `LegislationEventID`

**Status:** resolved-in-PR-C7.0.6 (2026-05-31). Persist now reads `str(e.get("LegislationEventID") or e.get("EventID") or "")` — handles both event-dict shapes (raw API events from hydration carry `LegislationEventID`; reloaded events carry `EventID`). Shipped alongside the `EventCode` column addition. Old persisted rows backfill on the next TTL refresh.

**Severity:** `WARN` — every persisted event row in `LegEvent_Events` has an empty `EventID` column. No data loss in the time-recovery path (the resolver matches by `(bill, date, description)`, not EventID), but the schema field is structurally useless and would mask any future feature that depends on event-level identity.

**Problem:** The LIS LegislationEvent API returns events with the field name `LegislationEventID` (verified live 2026-05-11 against HB1: 30 events, every one with `LegislationEventID`). The worker's persist at `calendar_worker.py:1272` reads `str(e.get("EventID", ""))` — wrong key, returns empty string for every event.

```python
events_rows.append([
    bill, session,
    str(e.get("EventID", "")),         # ← wrong key; field is "LegislationEventID"
    str(e.get("EventDate", ""))[:25],
    str(e.get("ChamberCode", "")),
    str(e.get("Description", ""))[:1000],
])
```

**Fix plan:** part of PR-C7.0.6 (the schema extension that adds `EventCode` per event). At the same time, fix the key lookup to read `LegislationEventID`. Old persisted rows have `EventID=""`; a TTL refresh (~6h) backfills the corrected value.

**Blocked on:** PR-C7.1a math result. If the audit greenlights the derived classifier architecture, PR-C7.0.6 ships the full schema migration (adds `EventCode` + fixes `LegislationEventID`); otherwise this gets its own minor fix.

## 10. `run_sequential_turing_machine` — `or`-on-nullable-pandas patterns in the STM body (deferred from #147)

**Status:** OPEN, deferred to a separate follow-up (flagged by Gemini on PR #147 r2, 2026-06-16).

**Severity:** `WARN` (theoretical) — the patterns are in the **moved STM body that has been running in production and passing the accuracy sentinel** (Section 9 = 0). So either the field is never problematically null, or the existing behavior is intended. Not an active bug.

**Problem:** several `row.get(<col>) or <default>` (and similar) expressions on pandas row fields inside the extracted `run_sequential_turing_machine`. `float('nan')` is **truthy** in Python, so `nan or default` returns `nan`, not `default` — a latent surprise if a field can be NaN and the code expects the default. Gemini rated some HIGH.

**Why deferred:** PR #147 is a **proven behavior-preserving MOVE** (660-line body verified line-for-line identical). Fixing these here would (a) break the pure-move guarantee, (b) risk a behavior change in production-validated code, (c) muddy an extraction PR. They predate #147 (the move only made the diff visible).

**Fix plan:** a separate, focused PR — first DATA-CONFIRM whether each flagged field is ever actually NaN at that point (don't change classification on a hunch — Standard #7); fix only the ones that are real, each with a before/after on the live metric. Do this AFTER the incremental-STM differential oracle exists, so any change is provably output-identical.

---

## 13. Schedule-loop bill-extraction FETCH used the first-href heuristic (mined livestream/registration pages for bills)

**Severity:** `INFO` (accuracy/LIS-budget, not corruption). **Status:** RESOLVED-in-PR#217 (2026-07-12). The
first-href `agenda_url` heuristic is replaced by `_agenda_fetch_target(raw_desc)`, which selects the FETCH
target by anchor LABEL (mirroring the DISPLAY parser `_extract_meeting_links`): a real agenda/docket anchor
wins, else a committee-/subcommittee-info homepage (the rogue-nav fallback `extract_rogue_agenda` mines),
else nothing — a livestream/registration/notice page is never a bill source. **Measured before/after on live
data (session 20261, 3,533 rows):** the old heuristic sat on a video/registration host on **298** rows; the
new selector **retargets 82** rows (video/homepage → the real agenda PDF), **drops 15** (registration/
hearing-notice → no fetch), and loses **0** real committee agendas (the blob "drops" are budget-hearing
*bulletins*, correctly excluded — not dockets). `WORKER_OUTPUT_LOGIC_VERSION` bumped to `2026-07-12.3`
(bills-per-meeting changes on ~97 meetings); `_agenda_fetch_target` + `extract_rogue_agenda` registered in
the prepush audit's output-value anchors; 8 golden cases added (`test_meeting_links.py`, 29 total). Original
scoping: [[ideas/meeting_agenda_links]] §2.

---

## 14. `calendar_worker.py` schedule block — one broad `except Exception` labeled EVERY failure "LIS Schedule API failed"

**Status:** resolved-in-PR#214 (2026-07-12). The except is SPLIT: `requests.RequestException`/`json.JSONDecodeError` keep the OFFLINE degrade; any OTHER exception now alerts `CRITICAL`/`UNKNOWN` with the exception type + code line + "this is NOT an LIS outage… will NOT self-heal".

**Severity:** `CRITICAL` — not data loss, but a diagnosis-poisoning mislabel: the ~400-line schedule ingestion block funneled every exception (including a plain `UnboundLocalError` from a code bug) into `push_system_alert(..., status="OFFLINE")` with an "API failed" message. That costume drove THREE wrong diagnoses and three reverted merges on the `meeting_unsourced` 0→66 regression before the alert text itself (which literally named the unbound variable) was read as evidence. See [[failures/assumptions_audit#105]].

**The general rule it violated:** Standard #4's category system exists so a signal's CATEGORY carries causal information. A handler that catches `Exception` may only claim causes it can distinguish — everything else routes to `UNKNOWN` → human review.

---

## 15. `bill_tracker.py` DOCKET ingest — the real column names never match, so `upcoming` is always empty

**Status:** resolved-in-PR (the DOCKET-fix PR after #252, 2026-10-31) — `bill_no` + live `Com_no` resolution + counted
`DATA_ANOMALY`/`COMMITTEE_DRIFT` alerts; 0 → 1,162 bills with upcoming meetings on the frozen-clock replay
([[failures/assumptions_audit]] #152). Found 2026-10-31 while building the multi-state goldens.

**Severity:** `WARN` — a silent hole on the lobbyist path. Step 4 of `build_bill_records` looks for the bill column
among `billnumber/bill_number/bill_id/bill`; LIS's DOCKET.CSV (cached 20261 copy) names it `Bill_no`, with the
committee as a CODE in `Com_no`. `dbill` is None, the block is skipped with no alert, `docket_rows_total` reads 0
over 2,525 real rows, and every bill publishes `upcoming: []` — so the War Room's "next 7 days" grouping and the
bill card's Next-meeting fallback have nothing to show from this source. Older code (`shadow_v2.py:287`,
`backend_worker.py:234`) already knew `bill_no`.

**Fix plan:** accept `bill_no`; resolve `Com_no` through the structural committee map (count misses); alert when a
non-empty DOCKET has no recognised bill/date column; bump `WORKER_OUTPUT_LOGIC_VERSION`; re-capture
`goldens/va_bill_records_20261.json` and explain the diff. Context: [[architecture/multi_state_config]].

---

## 16. `accuracy_sentinel.yml` — the days-clean incident record never writes (no `gspread` on the runner)

**Status:** resolved (2026-12-15). Half 1 (2026-12-14): the sentinel job installs pinned `gspread==6.2.1` /
`google-auth==2.50.0`. Half 2 (2026-12-15): a failed ledger write is COUNTED (`tools/incident_log/log.py`
`WRITE_FAILURES`; a writer in Actions with no `GCP_CREDENTIALS` counts too), and the guard, sentinel, tripwire and
vote reconcile exit 1 with an `::error::` line naming it (`exit_code`). Counting found the same missing install in
`completeness_tripwire.yml` and `legevent_reconcile.yml` — fixed in the same PR ([[failures/assumptions_audit]] #166).
**Severity:** `CRITICAL` on the trust surface.

The sentinel is an authorised writer of the incident ledger (W1.4) and its workflow passes `GCP_CREDENTIALS`, but
it installs nothing: `tools/incident_log` imports `gspread`, the import fails, and the fail-open handler prints
`⚠️ [incident_log] record failed (non-fatal): No module named 'gspread'` every run. The guard's verdict is right
(red), but the VA §9 breach of 2026-12-09 never became an incident, so a days-clean count reads clean through it.
`test_incident_log_wiring.py` proves the import path, not that the runner has the package.

**Fix plan:** install the pinned `gspread`/`google-auth` in the sentinel job (as `incident_ledger.yml` does); make
the ledger write a counted failure the guard reports, so "could not record" cannot pass for "nothing to record".

---

## 17. New York (and CA/PA) job alerts — Slack never reached

**Status:** resolved (2026-12-14, the three-state fix PR): `ny_bill_tracker._alert` posts with `requests`
directly; the NY tests run in CI with only `requirements-ny.txt` (`structural_tests.yml` → `ny-tests`); the NY, CA
and PA workflows end with a stdlib-only "Tell Slack the job failed" step on any failed `main` run, and the NY write
step passes `SLACK_WEBHOOK_URL`. CA/PA in-job WARNs still go to their sheets' Health only (no Slack), by design.
**Severity:** `WARN`.

`ny_bill_tracker._alert` imports `notify_slack` from `calendar_worker`, which imports pandas; the NY job installs
only `requirements-ny.txt`, so every alert prints `Slack alert not delivered: No module named 'pandas'`. The NY, CA
and PA workflows also pass no `SLACK_WEBHOOK_URL`, so even a working import would stay silent. Their only signal
for 12 days of failure was GitHub's failure email.

**Fix plan:** a dependency-free Slack helper shared by every state job; pass `SLACK_WEBHOOK_URL` to the NY, CA and
PA workflows; a test that each state job's alert path imports with only its own requirements installed.

## 18. Two Sheets writes swallowed by a broad `except` (found by the new `sheets-write-swallowed` rule, 2026-12-15)

**Status:** resolved (2026-12-15, the PR after #291). One was real, one was a false positive of the rule.

- `tools/parity/endpoint_audit.py` `_maybe_alert` — **real, fixed.** A failed SYSTEM_ALERT write was only printed
  ("fail-open by design"), so the job went green and Health never heard. It now returns `False`, prints a
  `::error::` annotation, and `main()` exits 1. The weekly run turns red, which the trust-surface guard watches
  (`endpoint_parity_audit.yml` is on its list). Test: `test_endpoint_audit.py` check 4 (bad credentials →
  `False`; no credentials, i.e. a local run → `True`). The `try` carries `# nosemgrep` with that reason.
- The calendar worker's API_Cache append (~line 8259) — **false positive, first read wrong.** A non-cell-limit
  failure is RE-RAISED (`raise append_err`), and the outer `except` builds a CRITICAL `system_alert` row that
  publishes to Sheet1 with the cycle. The rule now treats an except that builds a
  `pd.DataFrame([{..., "Origin": "system_alert", ...}])` row as reporting (fixture-checked: 3 bad shapes still
  flagged; alert-row, nested re-raise, `nosemgrep` shapes not).
- **Small residual, `INFO`, not fixed:** if the compaction write fails AND its rollback fails, the cache is left
  cleared, but the published alert says only "N records lost" (the rollback failure is printed, not in the
  alert). The next cycles re-fetch, so it self-heals; changing the alert text is an output change (version
  bump), so it waits for the next worker PR.

## 19. The rollover archive overwrites `Session_<code>` with no quality check (found 2026-12-15)

**Status:** resolved 2026-12-16 — the gate (#295) stops a repeat; the restore (#296 tool) put the good copy back.
Probe measured every saved version: Dec 9 and Dec 11 saves both 38,120 rows / 5 unconfirmed; Dec 15 37,973 / 5,419.
Restored version 28 (Dec 11 23:02 UTC) → `Session_20261` now **38,120 rows, 5 unconfirmed** (re-probed). The bad copy
is kept as `Session_20261_20261216` for the owner to delete.
*Was:* open. **Severity:** `CRITICAL` (silent data-quality loss in the permanent record).

The calendar worker's rollover copies live Sheet1 to the archive tab `Session_<old>`, REPLACING any tab of that name
(`_copy_tab`: delete-old-then-rename). It checks the row count (verified) and capacity, never quality. On
2026-12-15 23:02 UTC the 20261 → 20271 rollover replaced the Dec 9 copy of `Session_20261` (Sheet1 with a full LegEvent
cache: **5 unconfirmed rows**) with the Dec 14 Sheet1, captured mid-refill after the Dec 9–11 session flip-flop
(**5,419 unconfirmed rows**; 1,500 of 3,645 bills re-hydrated). Both copies are 38,123 rows, so "verified" passed.
Measured per cycle (calendar logs, unconfirmed rows on the written sheet): Dec 7–8: 5 · Dec 9: 7,089 · Dec 11: 11,118 ·
Dec 13: 6,537 · Dec 14: 5,419. [[knowledge/session_rollover_2026_27]] had planned the re-archive for AFTER the refill
(~Dec 20) — the precondition lived in a doc, not in the code, and LIS flagging 20271 four weeks early skipped it.

**Recovery — now a workflow (2026-12-16):** run `🗄️ Session Archive — restore from version history` with
`probe` to measure every saved version, then `restore` with the best version id. **Manual fallback (Google Sheets UI):** open the VA·Archive workbook → File → Version history → a version from
Dec 9 23:31 to Dec 15 23:01 UTC → ⋮ → *Make a copy* → copy its `Session_20261` tab back (safer than restoring the
whole workbook). **Fix plan (code, measure first):** an archive write never replaces an existing `Session_<code>`
with a sheet whose unconfirmed RATE (unconfirmed ÷ rows) is higher, or that has fewer rows — write
`Session_<code>_<date>` beside it and alert `DATA_ANOMALY` WARN instead. A rate, not a count: a larger, better sheet
can hold more unconfirmed rows (Gemini on #294). The worker holds both numbers (state cell Y3 and the verified row
count); the archived tab's rate must be stored with it at write time to compare against later.
*As built:* no stored rate was needed — the gate reads the five columns of both sheets at rollover time and
measures them with the same rule (`_sheet_quality`, two batch reads per sheet; a rollover happens once a session).

## 20. The vote reconciliation is pinned to the 2026 session (found 2026-12-17)

**Status:** resolved-in-PR#332 (2026-12-20): the session comes from Sheet1!V1; no LIS call when there is nothing to
check; the book floor scales with our own rows. [[failures/assumptions_audit]] #191, [[log]] 2026-12-20.
**Severity:** `WARN` (a false alarm once 2027 votes exist; no wrong data reaches users).

`tools/reconciliation/reconcile_votes.py` defaults `--session 20261`, and `legevent_reconcile.yml` passes no
session. It compares whatever Sheet1 holds against that session's MinutesBook. Since the 20271 rollover, Sheet1
holds 2027 rows: today there are 0 recorded-vote reports, so #172 makes it report NOT JUDGED. Once 2027 committees
vote, every report is checked against 2026 minutes and reads as mis-attribution. That is a false accuracy incident,
the same shape as #172.
**Fix plan:** derive the session from the sheet (the calendar worker's session choice), refuse with NOT JUDGED when
the sheet's session and `--session` differ, and pass the derived code from the workflow. LIS authorization for 2027
(`assert_lis_authorized`) must be settled first: the MinutesBook API is LIS API surface.

---

## 21. Bill class covers only new bills after a rollover, with no Health counter (found 2026-12-17)

**Status:** partly resolved-in-PR#332 (2026-12-20): the Health counter exists ("Bills of this session LIS gave no
class", `class_missing`, carried bills counted apart in `class_missing_carried`), and scoping found a worse bug behind
it: the class list was read one page deep (1,000 of 3,645 in 2026, [[failures/assumptions_audit]] #192, fixed). **Still
open:** the 443 carried bills' class (LIS lists it under 20261; one paged call per run for a list that never changes
needs a cache first). **Severity:** `INFO` (fails open to one ungrouped list; no wrong label reaches users).

`bill_tracker.py` (~line 756) asks `LegislationSearch` for the session's classes. In 20271 it returns only the 58
bills introduced in 2027, so the 443 bills carried over from 2026 have a blank Class. The count is printed to the
job log ("58 of 501 classified") but no Health counter shows the coverage, so a partial class list looks the same
as a complete one. **Fix plan:** publish `class_coverage = classified / universe` in the run summary with a WARN
below a measured floor, and look up carried bills' class from the session they were introduced in (their own
history's first session). Details: [[ideas/carryover_session_display]].

---

## 22. Same-day VA actions depend on a history file that stopped updating (found 2026-12-19)
**Where:** `bill_tracker.py` (history) and `calendar_worker.py` (LegEvent cache Tier B, "HISTORY.CSV hash changed").
**What:** LIS's `HISTORY.CSV` froze on 2026-07-30 in every session ([[failures/assumptions_audit]] #181). The bill job
now fills from LIS's per-bill events, but it picks WHICH bills to fetch from `BILLS.CSV`, which refreshes nightly. In
session, an action posted at 2 pm reaches the bill card the next night, not the next 15-minute run. The calendar's
Tier-B refresh keys on a HISTORY.CSV hash that can no longer change (its 6-hour TTL still refetches).
**Worse than first written (measured 2026-12-28):** the calendar takes every bill action from this file and nothing else, and only counts what the file holds. The file has 0 rows after 2026-07-30, so from January 13 the
calendar would show meetings with no bill actions on them, and no alarm would ring. 594 actions since November 1 are missing from it now. **Fix built, waiting for the owner's yes:** the calendar adds the missing actions from the
`Bill_Events` tab the bill job already keeps, with no extra request to LIS, and rings when recent floor days have no bill action at all ([[testing/va_two_sources]]).
**Also needed before a finished session or a retired file:** the bill job stops loudly if the file is ever empty.
**Visible?** Yes, partly: `history_behind_lis` on Health catches anything `BILLS.CSV` has seen; same-day lag is not
counted. **Fix options (decide before Jan 13):** (a) during a meeting window, also fetch events for bills on that day's
dockets (the calendar knows them); (b) key the calendar's Tier B on `BILLS.CSV`'s `Last_actid`; (c) confirm with LIS
whether HISTORY.CSV is retired. **Linked from** [[state/current_status]].

## 23. LIS's per-bill events sometimes name a different committee than their own description (found 2026-12-19)
**Where:** `states/va_lis.fetch_bill_events` → `bill_tracker._derive_position` (last committee).
**What:** of 1,514 event rows with a committee refid, about 5 name a committee of the same chamber that their own
description does not ("Left in Courts of Justice" with S05 = Finance). Cross-chamber cases are caught structurally
([[failures/assumptions_audit]] #182); same-chamber ones can only be seen by reading the description, which may not
drive output. Today they can change a bill's "where it is" to the refid's committee.
**Visible?** No. **Fix options:** (a) an internal text cross-check that only COUNTS these on Health; (b) ask LIS which
field is right; (c) prefer the committee from HISTORY.CSV-era rows when an event's refid differs and the bill has no
referral event between them; (d) **best, found 2026-12-28:** the event's own `EventCode` names the committee and was right in every
case where the two differ ([[knowledge/lis_api_reference]]). It also settles SB102 and SB139 at once, with no second file and no reading of words. Measured on every action of all 538 bills: 5 wrong places on the site today, HB49, SB145 and SB468 among them ([[testing/va_two_sources]]). Needs the owner's yes. **Linked from** [[state/current_status]].

## 24. Alarms that could not switch themselves off, or could have gone quiet on a real problem (found 2026-12-28, rebuilt 2026-12-29)
**The owner's test, 2026-12-29:** "are we going to cover up a potentially important signal bc it's not most of the time or are we going to find a 100% solution". The first fix (2026-12-28) stopped stuck alarms by accepting what is
*usually* harmless, so a real failure of the same shape went quiet. For each, the case it would have hidden and what replaced it. Every "planted" failure is a test: `test_publish_breaker.py`, `test_session_gate.py`, `test_alarms_clear.py`,
`test_reconcile_votes.py`, `test_state_checks.py`, `test_pa_bill_tracker.py`.
1. **Bills missing from the source's list.** *Would have hidden:* a source that wrongly leaves out the same bills three times; they came off the site. *Now:* a published bill is never dropped inside its session. Its last row stays, the
   rest keeps updating, and Health stays red until the source lists it again. Nobody can tell a removal from a mistake in the feed, so the site doesn't decide.
2. **Columns after a shorter list.** *Would have hidden:* a column that broke by fewer cells than bills left. *Now:* bills no longer leave, so the allowance is gone, and so is "accept a shorter bill list after 3 publishes" in `shape_watch.py`.
3. **A site left on the old session.** *Would have hidden:* a new session never listed, listed but unreadable, or empty for good; only a job log said so. *Now:* each state's constitution gives the day its session convenes. From
   the day after, a site on the older session fails (`session_gate.due`), whatever the source says. All nine Pennsylvania sessions 2009-2025 had a first action by that day. Before it, "0 bills" counts as waiting only when the state's own file declares 0.
4. **A session wrongly named that has begun and holds bills.** Pennsylvania, California and New York have one regular session at a time by law, so a begun one is the current one. Virginia can have several (LIS opened special session 20262 on 2026-03-20,
   mid-session). *Now:* no other session replaces the regular one until its bills are finished (reconvened session + the governor's 30 days), and Health says the other is open and not shown.
5. **A vote mismatch open when its session ends.** *Would have hidden:* it was ended with a note. *Now:* each session has its own incident, which only a pass on that session closes.
6. **Pennsylvania's outside check** waited two days before calling the site stuck. *Now:* it fails once the bill job has looked on a later day than the new session's first action.
7. **A column the source stopped filling** keeps ringing, as before.
**Still can't do, and says so:** show two Virginia sessions at once; after the regular one is finished a special one still replaces it. A column already empty on a session's first day has nothing to be compared with.
**Linked from** [[state/current_status]].

## 25. Virginia's member pages lose 2027 once the 2028 session opens (found 2026-12-28)
**Where:** `legislators/va_job.closed_codes` and `legislators/va_history.closed_session`.
**What:** a finished session is read only if it is on the approved list in `lis_authorization.py`, which holds 2025 and 2026. When 2028 becomes the active session (about November 2027), 2027 is on neither side and silently disappears
from every member page. Adding it to the list is not enough: finished sessions are read from `HISTORY.CSV`, and 2027's copy is frozen at July 2026. **Fix plan:** the owner adds 2027 to the list, and finished sessions take
missing actions from the saved per-bill events, as the bill job does. **Those saved events don't outlive the session:** the bill job writes the `Bill_Events` tab for the active session only (`bill_events_fill.cache_rows`), so 2027's rows go the day 2028 opens. **Kept since 2026-12-28:** at a change of
session the job first copies them to a tab of their own (`Bill_Events_20271`), reads the copy back, and only then starts the new session's.
**Visible?** No. **Needed by:** November 2027. **Linked from** [[state/current_status]].

## 26. Members with no party are dropped from the member vote calls (found 2026-12-28)
Cause and general fix: [[failures/assumptions_audit]] #222. Not only Guzman: Hashmi, Morrissey, Brewer, Ronnie Campbell, Jay Jones and bare surnames too. **Still open, two steps:**
- **The calls on the site** come from the locked model with its old file, so they still leave Guzman out until the 2027 run goes live with `party_book.install()` ([[testing/first_vote]], last section). The 2027 run already
  takes a sitting member's party from Virginia itself, so its lists are not short; what it lacks is the past votes. Measured: keep the locked answer where there is one and use the fuller
  data only for who and what it cannot call.
- **The alarm waits for the owner's yes,** because it changes when alarms sound: a Health line at limit 0 on Pennsylvania and California (`members_party_missing`, `sponsor_party_unknown`), and Virginia's daily
  member job failing when a serving member has no party. The counts are already published and printed; all are 0 today (2026-12-28).

## 27. Counts of problems that reach nobody (found 2026-12-28)
**Where:** the numbers each bill job saves; the list is `UNSEEN` in `tools/unread_counts.py`.
**What:** 23 counts across Virginia (6), Pennsylvania (5) and California (12) say how many rows a job could not read or match, and no alarm and no Health line reads them. One, California's `calendar_floor_code_unknown`, is described in the code as a
Health check with a limit of 0, and is not one. **Today's values:** all 0 in Virginia's live numbers. In the saved samples of the other two, only California has any: 2 floor votes with no session listed and 1 sponsor with no party.
**Visible?** No. **Stopped from growing:** the tests of all three jobs refuse a new count nobody sees. **Fix plan:** one Health line per state, "Other rows the job could not read", with the names behind it; it changes Health, so it is a demo and
the owner's yes first. **Linked from** [[state/current_status]].

## 28. "The same three times, so it must be real" still settles two checks (found 2026-12-29)
**Where:** `tools/verification/shape_watch.py`: a column missing from the site's table, and a shorter roster or member list, stop failing after 3 identical checks. **What:** a real loss that stays the same goes quiet (#24, points 1 and 2, fixed
for bills only). **Fix plan:** compare the columns with the list in the code, and name the people who left and check them against the source. **Visible?** Only as a note. **Linked from** [[state/current_status]].

## How this page is kept current

- Every new silent-fallback discovered: add here with location + fix plan + severity.
- Every remediation PR that lands: **do not delete the entry** — mark it `status: resolved-in-<PR#>` and keep for history. This page's value is partly the ledger of debt paid down.
- Link every entry to: the commit that introduced it (if known), the commit that fixes it (when landed), and the [[log]] entry for the fix PR.
