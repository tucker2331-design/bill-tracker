---
tags: [testing, trust, health, multi-state, pennsylvania, california, new-york]
updated: 2026-12-30
status: active
answers: are the Pennsylvania and California numbers right | does anything check the Pennsylvania and California calendars
open_loop: no outside check compares Pennsylvania's or California's calendar with its source
---

# Outside checks for PA, CA, NY — measurements

The checks: [[architecture/state_health]]. Code: `tools/verification/state_checks.py`; goldens `test_state_checks.py`; `test_outside_check_agrees.py` runs each state's job and its check on one file, on every change (2026-12-29).

## 1. Agreement with each adapter on the same source version (2026-12-15, local)
Each state's own bill builder was run on today's source, its records turned into the exact sheet rows it publishes
(`bill_rows.bill_tracker_rows`), and those rows checked against the independent re-read of the same file.

| State | Source | Bills (source / published) | Accuracy problems | Completeness problems | Stability |
|---|---|---|---|---|---|
| PA | 2025_0 export, `exportDate` December 15, 2026 1:30:13 PM EST | 5,290 / 5,290 | 0 | 0 | clean |
| CA | `pubinfo_daily_Tue.zip`, published 2026-12-15 12:20:09 UTC, session 20272028 | 147 / 147 | 0 | 0 | clean |

So the independent parser and the adapter agree on every title, chief sponsor, history line and latest action when
both read the same file — the check raises nothing on a correct sheet. NY could not be run locally (OpenLeg needs the
key and is not reachable from the sandbox); its first measurement is the first live run.

## 2. Live runs
Pending: first dispatch on main after merge (results go here).

## 3. In session, and what is not covered (2026-12-30, code read)
- **California bills changing while we read:** the state writes the whole file within seconds (04:20:02 to 04:20:10 Pacific on Dec 30), and of 4,503 history rows in the 2025-26 sample only 55 carry a time within half an hour before a file; the gap itself is about ten seconds, so a bill changed after our copy is counted as waiting, not wrong.
- **Not covered:** these checks read bills, sponsors and actions. Nothing outside the bill job compares Pennsylvania's or California's calendar (meetings, times, bills to be heard) with the source; the job only counts its own rows. California could compare exactly, since the file our copy came from stays online for days. Pennsylvania's meeting list is live, so a check must wait for our next run before calling a meeting missing. A new line on the Health page would need the owner's yes.
