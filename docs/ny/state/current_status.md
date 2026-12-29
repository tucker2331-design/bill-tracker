---
tags: [ny, state, live]
updated: 2026-12-29
status: active
answers: is New York working | is there a New York site | what is next for New York
---

# New York Current Status

**Goal:** retune the Virginia bill-tracker engine for New York while keeping the
state-specific source contracts clearly separated in the brain and code.

## Now (2026-12-29)

- **The bill job works and runs daily.** The last full count written down is 25,557 bills (2026-12-15).
- It was down from 2026-12-02 to 2026-12-15, because OpenLeg stopped returning full bills in its lists. It now reads the
  list, then each new or changed bill on its own ([[ny/log]] 2026-12-14 and 2026-12-15).
- A short list can't replace a good one ([[architecture/publish_breaker]]), and the session comes from OpenLeg on every
  run ([[ny/failures/assumptions_register]] #4).
- **There is no New York site and no New York calendar.** The site comes after Pennsylvania's January rollover
  ([[state/current_status]]).

The rest of this page is as written in June 2026, apart from "Next steps".

## Active focus (June 2026)

First pass is the New York bill-record engine plus a read-only calendar source
probe, not the UI. The bill engine has now
passed full-session dry-run, first live-write validation, branch-level
production read-back verification, bot review, merge, and post-merge main
validation. The once-daily workflow schedule is live on `main` as of PR #170
(`7cd08c8`):

- `ny_bill_tracker.py` is a new file and does not mutate the Virginia `bill_tracker.py` path.
- Output defaults to a separate `NY_Bill_Tracker` sheet tab.
- Source is New York OpenLegislation (`legislation.nysenate.gov/api/3`).
- Required runtime secret is `NY_OPENLEG_API_KEY`.
- The session is read from OpenLeg on every run (2026-12-28); `NY_OPENLEG_SESSION_YEAR` only picks an older one by hand.

## What exists now

- Full bill-universe pagination through `/api/3/bills/{sessionYear}`.
- Record flattening into the same product columns used by Virginia's `Bill_Tracker` tab:
  Bill, Title, Status, Outcome, Patron, Chamber, Crossed Over, Last Committee,
  Referrals, Last Action, Latest Vote JSON, Upcoming JSON, History JSON,
  Data As Of, Source.
- The shared `Chamber` column emits product-compatible `House` / `Senate`; NY
  native `Assembly` / `Senate` chamber values are preserved in NY-only JSON
  provenance fields.
- Completeness JSON at `R1`, including action-history coverage, sponsor coverage,
  vote coverage, summary coverage, agenda-reference count, outcome-source counts,
  unknown structural outcome rate, unrecognized chamber counters, missing source
  URL counters, a run-level `health` object, and a New York calendar-scope note.
- Post-write read-back verification is live on `main` so the workflow checks the
  actual Google Sheet artifact after writing, not only the in-memory payload.
- GitHub Actions workflow: `New York Bill Tracker` with manual
  `check-config`, `dry-run`, and `write` modes plus a once-daily production
  write schedule.
- Read-only calendar probe scaffold: `ny_calendar_probe.py` parses OpenLeg
  Senate agenda-meeting JSON and official Assembly agenda/floor-calendar link
  structures into audit rows and health counters without writing sheets.
- Manual GitHub Actions workflow: `New York Calendar Probe` runs the read-only
  probe with `NY_OPENLEG_API_KEY` and uploads the JSON report as an artifact.
  It has no Google Sheets credentials and no schedule.
- Live secret-backed combined calendar probe passed on `main` in GitHub Actions
  run `28182914032`: 390 rows across OpenLeg Senate agenda meetings plus
  Assembly agenda/floor sources, zero source errors, zero health findings, and
  zero time-bucket denominator drift.
- Live Assembly probe validation passed on 2026-06-25: 365 rows across agenda
  index, floor index, agenda-detail sample, and floor-detail sample sources;
  zero source errors; zero health findings; zero time-bucket denominator drift.

## Important source caveat

The first NY engine deliberately does not claim full meeting/calendar coverage.
OpenLeg's public docs state that Assembly calendar data is not currently sent
to OpenLeg, and the committee docs say Assembly committee data is not currently
sent and `chamber` must be `senate`. So bill records are the first reliable
NY layer; full meeting parity needs a separate source-validation pass.

Terminal outcome classification is also intentionally source-honest. The engine
uses structural `signed` and `vetoMessages` fields; bills without a proven
structural terminal marker are labeled `unknown_structural` and counted in
health metrics instead of being inferred from status text.

Calendar scoping has a dedicated architecture page:
[[ny/architecture/calendar_source_options]]. The recommended path is Senate
OpenLeg agenda/calendar APIs first, Assembly official agenda/floor calendar
DOM probes second, and public hearing/session/standing-schedule documents as
witness or anchor sources until validated.

## Next steps

1. Design the first NY calendar worker from the validated probe contract before promoting any non-empty `Upcoming JSON`.
2. Decide whether `openleg_agenda_meetings` rows with `no_clock_source`
   become review-only committee agenda anchors or require a second Senate
   calendar endpoint probe for clocked events.
3. Scope durable terminal-outcome parity for bills currently counted as `unknown_structural`, without status-text inference.
4. ✅ Done 2026-12-28: the job asks OpenLeg which session is current. Left: watch the first run that finds the 2027 session.
5. Revisit cadence after frontend and incremental-update scoping.
6. **C-8 Part 2 oracle — RE-SCOPE (2026-07-27):** it was scoped around a LegiScan key, which is now off the
   plan ([[knowledge/legiscan_terms]] — the free key demands a non-commercial/internal-use attestation that
   conflicts with monetization). Re-scope the independent oracle against **Open States bulk NY data**
   (public domain, no registration) — still genuinely independent of OpenLeg, which is the whole point.
7. **Native TEXT SCANNER (standing per-state rule, owner 2026-07-25):** every state's onboarding includes a
   native bill-text ingest that retires that state's AGGREGATOR corpus slice ([[architecture/text_similarity]]).
   NY's source is OpenLeg's bill-text payloads (same API we already consume). Independent of #6 now that the
   shared-key assumption is gone.
