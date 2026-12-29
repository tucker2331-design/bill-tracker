---
tags: [architecture, multistate, standard-6, config]
updated: 2026-12-28
status: active
open_loop: The bill pipeline and the SPA are split; the calendar worker (calendar_worker.py, ~8.8k lines) still carries its VA assumptions inline, and the Timeline's two-lane drawing is crossover-shaped (a state with no crossover needs its own drawing before its screens ship).
answers: where are a state's settings | what files does a new state need
---

# Multi-state config — every state assumption in one place (Standard #6)

**Built 2026-10-31.** The product's bill path (`bill_tracker.py` → `Bill_Tracker` tab → `web/`) no longer names
Virginia anywhere except its state config. Adding a state = one config module + one registry line on each side.

## The two halves

| | Python (backend) | TypeScript (SPA) |
|---|---|---|
| Contract | `states/base.py` `StateConfig` | `web/src/states/types.ts` `StateConfig` |
| Virginia | `states/va.py` `VA` | `web/src/states/va.ts` `VA` |
| Registry | `states.get_state(code)` — unknown code **raises** (fail closed) | `web/src/states/index.ts` `STATE` |
| Source machinery | `StateConfig.adapter` → `states/va_lis.py` (LIS session discovery, auth gate, guarded blob fetch, committee resolver — shared with the calendar worker) | n/a (the SPA reads the sheet) |

**What the config holds:** code, name, publisher name ("LIS"), timezone, chamber prefix map, the stage list
(VA includes a `crossover` *marker* stage), `session_years` (1 for VA, 2 for PA), the bill-page URL template,
source endpoints by role, the source's own status vocabulary (keyword-fallback outcome), floor-event phrases,
which bill prefixes pass both chambers, and the summary-type rank. SPA-only: product name, legislature name,
crossover dates per session, the bill-id pattern.

**What it deliberately does NOT hold:** anything the source can tell us at runtime — the session code, the
committee list, the members (Standard #5). The config names *where to ask*, never the answer.

**Selection:** backend `BILL_STATE` env (default `VA`); SPA `STATE` in `web/src/states/index.ts` (one line —
becomes a profile lookup when a deployment serves more than one state).

## Proof of no behaviour change (VA)

- `test_state_va_goldens.py` runs the REAL `build_bill_records` on the cached 2026 LIS blobs
  (`tools/historical_cache/va/20261/`: HISTORY, DOCKET, Sponsors — 3,645 bills) and compares a SHA-256 of every
  record + the completeness payload + every URL requested against `goldens/va_bill_records_20261.json`, captured
  from the code **before** the split. Universe + BILLS.CSV are not cached for 20261, so they are synthesized
  deterministically from the real HISTORY rows; the golden checks that OUTPUT did not move, not LIS facts.
- `web/src/states/__tests__/va.regression.mjs` (39 checks): every former SPA literal reproduced exactly; the
  chamber-of-a-bill rule matches each caller's old inline code on odd inputs (`""`, `X1`, lower case — the old
  callers disagreed on the default, and each keeps its own); the bill-id regex matches the old one.
- `test_states.py`: registry fails closed; the Python and TS configs agree on code, publisher, stage ids, link.

## Pennsylvania (added 2026-10-31)
`states/pa.py` (config: two-year session, no crossover, concurrence stage, adopted for resolutions),
`states/pa_adapter.py` (export + schedule RSS → the same bill contract + `stage`), `states/pa_fetch.py` (bulk feeds
only, hourly cap, honest UA, stop on 403). PA does NOT use `bill_tracker.py`'s LIS-shaped pipeline — its source
contract differs. Source facts: [[knowledge/pa_bill_history_xml]]. Scheduled job, sheet tab and screens come later.

## Pennsylvania site (built 2026-11-01) — a separate site, same code
- **Build-time state:** `VITE_STATE=PA` (`npm run build:pa` → `dist-pa/`); unset = Virginia. No switcher; a screen is
  shown or hidden only by `STATE.features` (PA: Search, bill card, Today's What's new + Tracking, intake Health,
  War Room without predictions, Calendar, and the chamber subway (2026-11-01/02). Health is ONE screen for both states (2026-11-01): PA's is Virginia's design fed by PA's own job checks (`STATE.intakeChecks`, each with a ring category) + completeness + both data ages + the same Metrics_History heartbeat; Virginia-only parts (guard jobs, incident ledger, breaker, calendar-subsystem counters) are not read and not drawn. `HealthIntake.tsx` retired.
- **Deploys itself (2026-11-01):** Cloudflare Workers Builds on `bill-tracker-pa`, branch `main`, build `npm run build:pa`, deploy `npx wrangler deploy --config wrangler.pa.toml`, preview builds OFF (the default preview command would read VA's `wrangler.toml`). Cloudflare offers to "fix" `wrangler.toml`'s name to `bill-tracker-pa` — never accept: that file is Virginia's.
- **Its own Worker:** `wrangler.pa.toml` — name `bill-tracker-pa`, its own D1 (`bill-tracker-pa-db`), its own secrets,
  its own `SPREADSHEET_ID`. Same `worker/index.js`.
- **Its own job:** `pa_bill_tracker.yml` (hourly, weekdays) runs `pa_bill_tracker.py` on the existing fetch rules and
  writes PA's own sheet (`PA_SPREADSHEET_ID`) in Virginia's Bill_Tracker layout (`bill_rows.py`, shared), so the site
  reads PA exactly as it reads VA. It is NOT on Virginia's trust surface (`trust_surface_guard.OTHER_STATE_JOBS`).
- **Proof:** `test_pa_bill_tracker.py` (real sample → fake sheet: same header, widths, AA1 payload, heartbeat),
  `pa.regression.mjs`, `test_states.py` (Python↔SPA agree for PA), CI builds both sites. Virginia: the record golden
  is unchanged and VA's config values are pinned; the VA *bundle bytes* do change (new code ships in it), but each
  build bakes its own state in at compile time (checked: `m="VA"` vs `m="PA"`).
- **Owner steps** (passwords/accounts): see the PR and [[log]] 2026-11-01 — create the PA sheet + share it with the
  service account; `PA_SPREADSHEET_ID` repo secret; `wrangler d1 create`, paste the id into `wrangler.pa.toml`, apply
  migrations; `wrangler secret put` TEAM_EMAILS / GCP_SA_JSON for `bill-tracker-pa`; deploy; add the PA site's
  address to the Google OAuth client's authorised origins.

## California (built 2026-11-18/19) — same code, `VITE_STATE=CA`
- Source and rules: [[knowledge/ca_pubinfo]] (public domain by statute; bulk files only). Job `ca_bill_tracker.py`
  (daily) reads the newest daily export and writes the CA sheet: `Bill_Tracker` (+ AA1 payload), `Sheet1` (calendar —
  `states/ca_calendar.py`), `Committee_Roster` (`states/ca_roster.py`, Open States CC0 data), `Metrics_History`.
- Display labels: `chamberLabels` shows the lower chamber as "Assembly" (subway, Search chips, calendar meeting
  chamber, committee members); logic keeps House/Senate. `rosterSourceName` credits Open States on the bill page.
- War Room without predictions, with committee members (100% of bills in a committee joined); Calendar with every
  committee hearing's bills and votes; intake Health with CA's own checks (each key pinned to the payload by
  `test_ca_intake.py`). Goldens: `test_ca_intake.py`, `test_ca_bill_tracker.py`, `ca.regression.mjs`; CI builds VA,
  PA and CA.
- **The red `Workers Builds: bill-tracker-ca` check (measured 2026-12-16).** Not a broken site. Every MAIN build of
  `bill-tracker-ca` succeeded and deployed (each ends with a "Version ID"); the red one is a SECOND build of the same
  commit, from a non-main branch push (our working branch is reset to the merged commit and pushed after each merge,
  and every PR push builds too). GitHub's default check listing shows only the latest run per name, so the later
  branch-build failure hides the earlier main success — list with `check-runs?filter=all` to see both. Branch builds of
  CA fail 100% (PR heads 57b7631, 46ad712; post-merge 927fc3f, 3a1522b, f22131d), main builds never (15 of 15
  that ran on main since 2026-12-14 succeeded; 3 merges got no CA build). Most likely cause (logs need a Cloudflare login): branch builds use the default non-production command,
  which reads VA's `wrangler.toml` — the reason PA has them OFF. Live check: the CA site serves the same bundle
  (`index-D0XqNt_a.js`) as a local CA build of main. **Owner fix:** `bill-tracker-ca` → Settings → Build → turn off
  non-production branch builds (as on PA). Also seen: merges 929b8b2, 58b012f and 6f82762 got no CA main build at
  all, likely superseded in Cloudflare's build queue by the next main commit, which did deploy them. Harmless while a
  later merge follows; if the LAST merge of a day is skipped, that site lags until the next one.
  **Checked again 2026-12-28,** after a thread read the red mark as "the California site is out of date": of the last 24
  merges, 20 had a California build, all 20 `main` builds passed, and 10 also had a failed branch build. The live site ran main's
  code (its stamp: c13f2a8, minutes old). Nothing is broken; the owner fix above only removes the false red mark. The same count
  finds no branch builds for VA or PA. **Done 2026-12-29:** California's branch builds are off ([[workflow/deploy_cloudflare_pages]]).
- **VA's branch builds DEPLOY (measured 2026-12-19).** `bill-tracker`'s non-main builds produce a production version: PR
  #320's code was live before merge. Owner fix and the guard row that now watches it: [[architecture/site_probe]] (case law #180).

## PA War Room (built 2026-11-01) — the VA War Room with PA data, no vote predictions
- `features.predictions` (VA on, PA off): the War Room list hides the member bar, its key and the call-based order
  (every group is bill-number order; calls are never fetched); the bill page hides the member calls.
- `features.committeeRoster` (PA on, VA off): the bill page shows the current committee (`lastCommittee`) and its
  members — name, party, district, the source's role — from the `Committee_Roster` tab that `pa_bill_tracker.py` writes
  from PA's committee-assignments + members RSS (`states/pa_roster.py`; join rule in [[knowledge/pa_bill_history_xml]]).
  A broken roster feed never holds back the bills (`roster_status` published, old tab kept); a 403 still stops the run.
- Position and contact log: the same components, PA's own D1 (`bill-tracker-pa-db`), rows keyed `state = 'PA'`.
- A state with no summaries and no per-bill link hides the bill page's "More" box instead of leaving it empty.
- Goldens: `test_pa_roster.py` (real feeds), `roster.regression.mjs`, `pa.regression.mjs`, `test_pa_bill_tracker.py`.

## PA Calendar (built 2026-11-01) — the VA Calendar screen, fed by a small PA job
- `states/pa_calendar.py`, called by `pa_bill_tracker.py` (no split of `calendar_worker.py`), writes PA's `Sheet1` in the
  calendar subsystem's own 17-column layout + the freshness stamp at AA1, so `web/src/data/calendar.ts` reads it unchanged.
- **Committee meetings** from the schedule RSS (the intake's parse is reused — no new request). Bills come only from the
  `Bills` field; a meeting with none is written once with `DiagnosticHint=no_bills_listed`, and the card says
  "<source> lists no bills for this meeting (yet)" — on both sites (owner rule: never an unexplained empty card).
  Committee names via the roster key (exact); agencies keep their own names. Agency meetings listed in both feeds: once.
- **Session days (past only)** from the export: a (chamber, date) with floor business (`FLOOR_CLASSES`), written as
  "<Chamber> Convened" (the screen's floor marker) with each bill's own `<fullAction>`. Rule 71 / Senate Rule 9 automatic
  tablings are excluded — measured: 13 House "days" had nothing else, one a Sunday. Sample: 214 days (House 119,
  Senate 95). No future session day is invented (none is published; `calendarNote` says so under the Calendar).
- Goldens: `test_pa_calendar.py` (real sample), `agenda.regression.mjs` (now in CI), `pa.regression.mjs`,
  `test_pa_bill_tracker.py`.

## What's new — one line per bill, both sites (built 2026-11-01)
- Form (owner): `SB509 (In the House) Referred to Transportation` — the bill's latest action that day, where it happened,
  sentence case, no date. Full history stays on the bill card.
- **Data: a separate, additive `Action_Where` tab** (`action_where.py`; Bill | Where | Short), one code per history row
  (H / S / G / `-`). Chosen over a new Bill_Tracker field: Virginia's Bill_Tracker stays byte-identical (golden passes
  with the side output on), and the site reads one small tab.
- **Virginia: 100% coverage (owner 2026-11-01: "100% accuracy, consistency, and coverage").** Per row: the action's own
  committee refid (structural) first — 10,011 rows; else LIS's own fixed-position chamber code (the description's first
  character, H/S — a closed code, not prose) — 51,237 rows; else LIS lists no chamber (Governor's actions, Acts of
  Assembly, conference reports) — 4,166 rows, shown as "(No chamber)". 0 unknown. Every run re-checks refid vs code
  where both exist (2026: 10,011/10,011 agree); a disagreement is counted and alerted (DATA_ANOMALY) and the refid wins.
  Carrying the committee position forward was measured and rejected (wrong on 12,454 of 61,248 rows).
- **Pennsylvania:** `@actionChamber` (0 unknown) + a short line from verb + committee (roster name) + tally; verbs whose
  number sits in the prose ("Act No.", "Journal Page", "Prior Printer's No.") keep the source line (1,672 rows).
- Display: VA's "H "/"S " code column is removed for display only (`StateConfig.actionCodePrefix`), never read for where.
- Goldens: `test_action_where.py`, `action_where.regression.mjs`.

## The chamber subway — one map, state settings (built 2026-11-02 on PA; Virginia moved on 2026-11-16)
- Owner: "every subway map", not a PA-only drawing. `components/ChamberSubway.tsx` draws any state from
  `STATE.pipelineMap` (`data/pipeline_rules.ts`): its stations, which stages happen in the second chamber (the line
  moves track there, and back for a later first-chamber stage — PA's concurrence), which ids are bills on the map,
  the idle threshold, and the Governor outcomes the source carries. A deadline line is drawn only for a state with one.
- Each bill is counted at most once, most final first: **out** (an outcome at the Governor) > **ended** (an outcome the
  state lists as ended, or defeated on that chamber's floor — drawn "✕ N", NOT in the station count) > **parked** (an
  outcome the state lists as parked, or the source's own tabled / re-committed mark) > **idle** (no action for the
  threshold). The station count is every bill still on the line there (moving + idle + parked); totals are plain sums
  and the totals row opens every bill in that sub-state. Bills off the map are COUNTED and said under it: `notDrawn`
  (ids off the pattern — resolutions) and `skipped` (no stage, or an outcome the map has no place for).
- Settings per state: `stations`, `otherChamber`, `mapBills`, `idleDays`, `governorOutcomes`, `endedOutcomes`,
  `parkedOutcomes`, `stageSource` ("pipeline" = the job writes it; "derived" = the SPA derives it), `swapLabel` (the
  first track change: VA "Crossover", its deadline; PA "to the other chamber"), `endedWord`, `parkedWord`.
- **PA:** the job publishes `{stage, parked}` in Bill_Tracker column V ("Pipeline (JSON)"); parked = the latest
  CLASSIFIED verb is "Laid on the table…" or "Re-committed to" (388 bills on 2025_0); ended = floor defeated; idle 365 d.
- **Virginia (2026-11-16):** stage derived from LIS's own floor/crossover fields (`data/derive.ts furthestStage`, the
  rule its old v9 drawing used — retired); ended = outcome "dead" (LIS's Failed flag, or a status of tabled / left in
  committee / passed by indefinitely — `states/va.py outcome_vocab`); parked = "carried_over"; Governor forks three ways.
  Idle = 31 days: in 2026, 99 in 100 bills that went on to reach the Governor never sat quiet that long (median longest
  gap 15 d, max 40 d; 1,123 HB/SB, `tools/historical_cache/va/20261/HISTORY.CSV`). After adjournment a bill still
  in progress reads idle — which it is; carried-over bills read parked. HJ/SJ/HR/SR are not drawn (counted under the
  map). Goldens: `pipeline.regression.mjs` (20), `pa.regression.mjs` (VA and PA settings).

## Not split yet (the open loop)

- **`calendar_worker.py`** — the calendar subsystem merges into the product only at 100% accuracy; its VA
  logic (refid shapes, Schedule API, agenda PDFs) is inline. Split it when the calendar↔product merge happens,
  with the same golden-first method (capture, move, prove identical).
- ~~**The Timeline drawing**~~ RESOLVED 2026-11-16: one chamber subway for every state (section above).
- ~~**The `Bill_Tracker` column header "Status (LIS)"**~~ RESOLVED 2026-11-01: the site reads columns by position, so
  PA's sheet labels column C "Status (PA General Assembly)" (`bill_rows.bill_tracker_rows(status_label=…)`); Virginia's
  header is unchanged. Original note: a sheet contract; renaming it is a coordinated
  backend+SPA migration, not part of a no-behaviour-change split.
- Found while building the goldens (not caused by the split): DOCKET.CSV's `Bill_no` column was never matched,
  so `upcoming` was always empty — FIXED right after the split ([[failures/assumptions_audit]] #152); the golden was
  re-captured then, and the only change is `upcoming` + four docket counters.

See also [[audits/fable_2026-07/50_state_scaling_architecture]], [[audits/fable_2026-07/multistate_ingestion_pa]].
