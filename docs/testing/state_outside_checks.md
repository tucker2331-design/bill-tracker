---
tags: [testing, trust, health, multi-state, pennsylvania, california, new-york]
updated: 2026-12-29
status: active
answers: are the Pennsylvania and California numbers right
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
