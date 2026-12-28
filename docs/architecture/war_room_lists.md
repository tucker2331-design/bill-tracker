---
tags: [architecture, war-room, predictions]
updated: 2026-12-28
status: active
answers: how does the Members list fill for a new session | why does a bill say "can't call" | how often do the member lists update | how accurate are the live member calls | when does a House bill get its list
open_loop: the owner has not seen or approved the 2027 lists yet; nothing is scheduled until the pull request merges
---

# The War Room's Members list, during a session

Virginia only. `tools/calibration/live_calls.py`, job "VA · War Room · Update", writes one row per bill to the private tab `War_Room_Calls`. The model and the rule for
making a call are the pinned ones (`tools/calibration/frozen/prereg_2027_venuefix.json`); this script only gives them the new session's bills, and changes neither.

## What a run does
1. Reads the session, committees and subcommittees from LIS, and who sits in each room that has an open bill. A member who has left a room is dropped ([[failures/assumptions_audit]] #218).
2. Finds the room that takes each bill's **first** vote, from LIS's own codes: the House votes in the subcommittee first and the Senate in the full committee (measured each run from earlier sessions, not typed in).
3. Calls each member of that room, from votes before today. No call is made between 19% and 81%: it says "can't call".
4. When the bill is voted on, the list stops changing and the real votes are added beside the calls.

It runs daily (cadence: [[knowledge/lis_api_safety]]) and stops early when nothing it reads has changed. If a source fails, or an alarm trips, the last good lists stay and Slack is told.

## When a bill has no list
- **House:** until LIS assigns it to a subcommittee. In 2026 about 84% of House bills had at least a day between the assignment and the vote; 177 were voted on with no assignment shown at all.
- **Either chamber:** not yet in a committee, already in the other chamber, or a member of the room is missing from our directory (a short list would show a wrong "needs N").

Each reason is counted in the run's log.

## How right it is
As if it were **January 25, 2026**, against how members then voted (backtest run 52390569230): 1,091 of 2,353 open bills had a list, 803 were waiting for a subcommittee.

| Chamber | Bills later voted on | Calls right | Voters who were not on the list |
|---|---|---|---|
| House | 368 | 1,810 of 1,971 (91.8%) | 86 of 3,149 |
| Senate | 601 | 5,190 of 5,796 (89.5%) | 467 of 8,565 |

The backtest guesses each room's members from who voted there, because no dated list from January 2026 was kept; the live run has LIS's own list.

The page's footer quotes a different test, the **2026 replay** (13,393 of 14,092, 95%), which knew the votes up to the evening before and who turned up. The live lists face the harder case.

## Assumptions, and what would notice
| Assumption | How it breaks | What notices |
|---|---|---|
| A vote's code names its room (`H14003V12`: committee 14, subcommittee 3) | LIS changes the pattern | committees not recognised are counted and alarmed |
| The roster is current | LIS is late after a reshuffle | voters not on the list are counted for every finished bill (`voters_not_listed`) |
| `HISTORY.CSV` joins votes to bills | It is frozen, as it has been for 2027 since July 30, 2026 | `votes_without_ballots`: lists stay, the recorded votes stay blank |
