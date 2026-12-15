---
tags: [architecture, trust, health, multi-state, parity, pennsylvania, california, new-york]
updated: 2026-12-15
status: active
open_loop: Backend built (outside checks + per-state guard + per-state ledger). Next — measure the first live runs, then switch the PA and CA Health pages to full (jobs strip, days clean, outside checks), add a publish breaker for every state's bill job (VA's bill job has none either), and decide NY's site.
---

# Full Health for every state

> Owner, 2026-12-15: *"start doing the full health checks for all states … dont stop until they all are on the equal
> playing field, and dont make va any worse so make the others at least come up to va standards and if u go beyond
> update va with them."*

## What Virginia's "full" Health is made of (measured from the code, 2026-12-15)

| Part | Virginia | Where it lives |
|---|---|---|
| Watched jobs: every scheduled job's last 10 runs, overdue, failing | ✅ | `trust_surface_guard.py` → `Guard_Status` tab |
| Outside checks: a job that is not the data job re-checks the output | ✅ accuracy sentinel, completeness tripwire, sustainability audit | separate workflows, judged in `Guard_Status` |
| Incident ledger + days clean + 90-day strip | ✅ | `Incident_Log` tab, `tools/incident_log/log.py`, monthly fire drill |
| Circuit breaker | ✅ calendar worker (`Sheet1!W1`); **the bill job has none** | `calendar_worker.py` |
| The job's own checks (instruments) | ✅ | completeness payload + `Metrics_History` |

PA and CA had only the last row ("intake" Health). NY had the last row and no site.

## What this adds (2026-12-15)

1. **Outside checks per state** — `tools/verification/state_checks.py`, workflow `state_checks.yml` (daily 20:23 UTC).
   Re-reads the source **with its own parser** (transports shared: they carry the fetching rules) and compares the
   PUBLISHED sheet: accuracy (title, chief sponsor, every history line, the latest action), completeness (every bill,
   every action), stability (header contract, duplicates, payload, cell ceiling). A bill the source changed after the
   sheet's own as-of time is **pending**, counted, never a failure. Writes `Check_Results` in the state's sheet.
2. **Per-state trust surface** — `trust_surface_guard.py --state PA|CA|NY`: that state's jobs + the shared
   machinery (`state_checks.yml`, the guard, the ledger drill) + its bill payload + its three outside checks → its own
   `Guard_Status` and `Incident_Log`. Virginia's run is unchanged (no `--state`); `state_checks.yml` joins
   `OTHER_STATE_JOBS` so it never touches Virginia's days clean.
3. **Per-state ledger** — `python3 -m tools.incident_log.log --state XX status|drill`; the monthly fire drill now
   runs for PA, CA and NY too. A state with no sheet id refuses; it never falls back to Virginia's ledger.

Sheet ids: `<STATE>_SPREADSHEET_ID` if set, else the state's `wrangler.<st>.toml` (`state_checks.sheet_id`).

## Verified before merge
Proof that the check is independent AND agrees with each adapter when both are right: [[testing/state_outside_checks]].

## Still to do (the open loop)
- Health pages: PA and CA from "intake" to full, once the first live runs are measured.
- A publish breaker for every bill job (in-session shrink), calibrated on `Metrics_History` first — Virginia's bill
  job gets it too (the owner's "if you go beyond, update VA").
- New York has no site; its Health lives in its sheet until one exists.
- Actions minutes: measure the new jobs ([[ideas/going_private]] budget).
