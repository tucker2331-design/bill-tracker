---
tags: [architecture, trust, health, multi-state, parity, pennsylvania, california, new-york]
updated: 2026-12-19
status: active
open_loop: Shipped (#285, #286) and live-verified 2026-12-15. Left — a publish breaker for every state's bill job (VA's bill job has none either), measure the new jobs' Actions minutes, and NY's site (owner decision).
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
| **Shape watch** (forward-looking: fails when the published tab stops looking like itself) | ✅ every state, VA included (2026-12-19) | [[architecture/shape_watch]] → `check:shape` in `Guard_Status` |

PA and CA had only the last row ("intake" Health). NY had the last row and no site.

## What this adds (2026-12-15)

1. **Outside checks per state** — `tools/verification/state_checks.py`, workflow `state_checks.yml` (daily 20:23 UTC).
   Re-reads the source **with its own parser** (transports shared: they carry the fetching rules) and compares the
   PUBLISHED sheet: accuracy (title, chief sponsor, every history line, the latest action), completeness (every bill,
   every action), stability (header contract, duplicates, payload, cell ceiling). A bill the source changed after the
   sheet's own as-of time is **pending**, counted, never a failure. Writes `Check_Results` in the state's sheet.
2. **Per-state trust surface** — `trust_surface_guard.py --state PA|CA|NY`, workflow `state_guard.yml` (every 6 h at
   :49): that state's jobs + the shared machinery (`state_checks.yml`, `state_guard.yml`, `state_incident_ledger.yml`)
   + its bill payload + its three outside checks → its own `Guard_Status` and `Incident_Log`. Virginia's run is
   unchanged (no `--state`, `trust_surface_guard.yml`); all three shared workflows are in `OTHER_STATE_JOBS`.
   **Isolation (Codex #285):** each shared workflow is a matrix with one job per state ("guard (PA)"), and a state
   judges only its own job's conclusion (`state_job_runs`) — so PA's outage reddens neither CA's rows nor any
   workflow Virginia watches. Virginia's own guard and ledger workflows hold no other state's step (a test pins it).
3. **Per-state ledger** — `python3 -m tools.incident_log.log --state XX status|drill`, workflow
   `state_incident_ledger.yml` (monthly, 06:29 UTC on the 1st). A state with no sheet id refuses; it never falls back
   to Virginia's ledger. A failed ledger write is counted and turns the run red (open_anti_patterns #16).
4. **Sheets read quota** — one service account, 60 reads a minute: the guard and ledger retry a 429 and open each
   sheet once per run; the state jobs run one state at a time (`max-parallel: 1`) and twelve minutes after
   Virginia's ([[failures/assumptions_audit]] #166).

Sheet ids: `<STATE>_SPREADSHEET_ID` if set, else the state's `wrangler.<st>.toml` (`state_checks.sheet_id`).

## Verified before merge
Proof that the check is independent AND agrees with each adapter when both are right: [[testing/state_outside_checks]].

## First live runs (2026-12-15, after #286 = a37f09a)
| Run | Result |
|---|---|
| VA guard 49628892613 | success · 14 checks, 1 not OK = `accuracy_sentinel.yml` (the known §9 breach, incident already open) |
| state_checks 49628895704 | checks (PA), (CA), (NY) all success |
| state_guard 49629315274 | each state 8 checks, 0 not OK — PA 5,290/5,290 · CA 147 source / 140 published, 14 pending · NY 25,557/25,557 |
| state_incident_ledger (drill) | all three success; drill rows written and read back |
| CA site | bundle `index-DDmOeKja.js` live 19:46 UTC with the full Health page |

## Still to do (the open loop)
- ~~Health pages: PA and CA from "intake" to full~~ — done in #286 (`health: "full"`, outside checks per state).
- **Detection half done 2026-12-19:** [[architecture/shape_watch]] fails any in-session shrink within one guard run, for
  every state. The PREVENTION half below (block the write) is still open.
- A publish breaker for every bill job (in-session shrink), calibrated on `Metrics_History` first — Virginia's bill
  job gets it too (the owner's "if you go beyond, update VA").
  **Scoped 2026-12-15, not built — measure-first blocks it for now.** PA already fails closed on a partial universe
  (`pa_adapter.run_intake`). VA, CA and NY have no shrink guard. The calibration data is not there yet:
  `Metrics_History` keeps ~45 days, and every state's session is adjourned or just opened, so no in-session
  shrink can be observed. Design when it is built: shared pure `should_block(prior, current)` → block only within
  one `session_code`, and **un-stick on its own** — the same lower count seen on 3 consecutive cycles is a real
  upstream change, not a truncated download (pre-push #11: a gate that can stay true must not be the only path to
  recovery). Measure against the first in-session weeks (VA from 2027-01-13).
- New York has no site; its Health lives in its sheet until one exists.
- Actions minutes: measure the new jobs ([[ideas/going_private]] budget).
