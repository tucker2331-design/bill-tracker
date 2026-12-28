---
tags: [architecture, trust, health, multi-state, parity, pennsylvania, california, new-york]
updated: 2026-12-28
status: active
open_loop: Shipped (#285, #286) and live-verified 2026-12-15; publish breaker built 2026-12-19 for all four bill jobs. Left — read the breaker back after VA's first in-session weeks (from 2027-01-13), measure the new jobs' Actions minutes, and NY's site (owner decision). Also: five alarms that cannot clear by themselves ([[state/open_anti_patterns]] #24) wait for the owner; the rule for the two Virginia lines is tested and waits for the owner.
answers: what does the Health page measure and how | how is each state's accuracy checked | is the site healthy or clean | how is Health checked on a schedule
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

1. **Outside checks per state** — `tools/verification/state_checks.py`, workflow `state_checks.yml` (daily 20:23 UTC, then two later tries that run only if a check has no answer).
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
  every state. The PREVENTION half (block the write) is [[architecture/publish_breaker]].
- ~~A publish breaker for every bill job (in-session shrink)~~ — **built 2026-12-19, all four bill jobs (VA, PA, CA,
  NY):** [[architecture/publish_breaker]]. Measured first: ~200 publishes, no in-session shrink ever; the three drops
  on record were session changes (one a fault, #163). Holds a shrink within a session, un-sticks after 3 identical
  runs, never un-sticks a backwards session. **Left:** read it back after VA's first in-session weeks (from
  2027-01-13) — a hold on healthy operation is a calibration bug (pre-push #14).
- New York has no site; its Health lives in its sheet until one exists.
- Actions minutes: measure the new jobs ([[ideas/going_private]] budget).

## The scheduled check (2026-12-27)
The jobs above check the data and write the Health tab. Nothing read the tab and acted, so a false "never" sat there unnoticed. A scheduled Claude run now does, four times a day (02:23, 08:23, 14:23, 20:23
Eastern). It reads only our own sheets, never a state's site. The routine is the `health` skill; the reader is `tools/verify_site/health.py` (22 seconds for three tabs, measured 2026-12-27).
- **New or known.** A line is known only while `states/health_known.json` gives its cause, and only until its recheck date. The same alert about different rows, or a worse state, is new. This changes no alarm and
  nothing on screen.
- **Anything red counts,** including kinds nobody listed. On its first run it found a "No result" that a careful read by hand had missed.
- **Cost.** With nothing new, a run is one command and one line. No paid service. Whether the account can ever spend extra credit is the owner's own setting; a run cannot see or change it.
- **Limit:** if plan usage has run out, that check does not happen. The guards and the tab itself keep working without it, and the line is still new at the next run.

## The lines still open, and what each really is (2026-12-26, read from the dashboards themselves)
**Never call Health clear from Guard_Status or Incident_Log.** The dashboard also draws checks from the bill payload and the
calendar, and a failed read, none of which reach those tabs. Open it signed in: `tools/verify_site/run.mjs --pages /health`.

| Site | Line | What it is | To decide |
|---|---|---|---|
| Virginia, 2 lines | rows where LIS's chamber and the committee disagree: 2, limit 0 (SB102, SB139, committee code H10) | one LIS mistake on two old rows, seen every run; we show LIS's own label, nothing published is wrong (audit #182) | marking rows by hand was refused by the owner 2026-12-28; a rule using the state's other record is tested below |
| Pennsylvania, 1 line | bills whose committee has no published member list: no result | the feeds moved to the 2027-2028 term and list nobody yet; the guard already calls this "not due yet" (audit #207) | the dashboard says "not due yet" too. New wording on screen, so it needs a picture and a yes |
| Virginia, 3 "?" marks | upstream watchers: governor action codes, refid namespaces, reference types (seen 2026-12-27) | each needs new bill actions to read, and says "?" rather than a false tick when it had none; most likely because no session is on. The top of the page does not count them | nothing now. Still "?" once the 2027 session has actions: a real fault, look at `calendar_worker.py` `canary_*` |

## Preventing the next one (approved by the owner 2026-12-28)
Owner: *"constantly logging bugs from different states in a central place trying to systematically make our system perfect by looking at
trends of bugs anticipating them"*, with the goal of an alert on any Health page less than once a year.
1. **One bug log with trends:** [[failures/bug_trends]]. New York's own list is counted in it.
2. **Every kind of page is opened on every scheduled read** (four times a day): the main pages, Team, one real bill in the War Room and in Search,
   and one real member page, at computer and phone width, for every site (`tools/verify_site/run.mjs`). An earlier note said opening pages was
   by hand; the scheduled read already opened the six main ones.
3. **Shared and tuned parts:** [[architecture/shared_and_tuned]].

## The two Virginia lines: settled by the state's other record (tested 2026-12-28, not built; the owner decides)
The owner refused to have SB102 and SB139 marked by hand, then refused a first rule that had a gap: *"if your asking me to compromise dont
waste ur time"* ([[workflow/rules_register]]). That rule looked at the rest of the same list, so a real move on a bill's first step in a new
chamber would have waited for its next action. Dropped.
- **What Virginia's files say.** The action list has both bills "Left in" a committee on 11/17/2026, chamber Senate, committee H10 (House Finance).
  The nightly bills file, which the job already downloads every run, has the same action for both (code S0594, 11/17/2026) with committee **S05**,
  Senate Finance, and nothing at all in the House. So H10 is the slip, and the state's own second file proves it.
- **The rule:** when a row contradicts itself, look the bill up in the state's other record. It is settled only if (a) that record's last action
  in the row's chamber is this exact action (same date, same code), with a committee of that chamber and nothing in the other chamber that
  day, or (b) it already covers a later day and shows nothing in the other chamber, ever. Anything else alarms at once, including a missing or older record.
- **Tested** (`tools/reconciliation/chamber_conflict.py`) on all 11,841 committee rows of three past sessions (2023, 2024 and a 2024 special one). Planted
  real error, the bill truly in the other chamber: **0 of 11,841 settled by mistake**, checked against the record after every action. Planted harmless
  slip: settled the same night for 8,350 (71%), by some later night for 10,752 (91%). The rest keep alarming. SIMULATED: old files carry no action code per
  row, so the action's own words stand in for it, and each night's record is rebuilt from the history. The two files agree on whether a bill ever acted in a
  chamber for every bill of those sessions.
- **What it cannot see:** the same mistake made in both of Virginia's files.
- **To build:** keep the action code with each cached event; keep a settled answer once found, since the bills file only holds the last action; count
  settled rows where a person can see them. A state with no second record keeps the alarm.
- **Hand-kept lists found in the same search, none removed:** `states/health_known.json` (8 lines, 2 about these bills). It changes nothing on
  the site; it only stops the scheduled read from chasing the same line four times a day, and each entry expires.
