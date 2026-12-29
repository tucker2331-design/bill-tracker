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

**Which committee (rehearsal, 2026-12-29).** The field LIS uses for the committee is sometimes blank on a referral and sometimes wrong. Read alone, it put 9 of 513 bills in the wrong room for some days before their first vote, and those would have shown the wrong committee's members. The action code and LIS's own number settle it: all 307 subcommittee assignments we hold now land in the right room (47 were wrong).

It runs daily (cadence: [[knowledge/lis_api_safety]]) and stops early when nothing it reads has changed. If a source fails, or an alarm trips, the last good lists stay and Slack is told.

## When a bill has no list
- **House:** until LIS assigns it to a subcommittee. In 2026 about 84% of House bills had at least a day between the assignment and the vote; 177 were voted on with no assignment shown at all.
- **Either chamber:** not yet in a committee, already in the other chamber, or a member of the room is missing from our directory (a short list would show a wrong "needs N").

Each reason is counted in the run's log.

## How right it is
Run on the 2026 session as if it were an earlier day, then compared with how members voted. **Calls made within 3 days of the vote were right 5,033 of 5,308 times (95%); calls made more than a week ahead, 5,942 of 6,670 (89%)** (Jan 20, Feb 2 and Feb 9 together; the same
bill can count on more than one of those days). The
lists are redone daily, so what a team reads just before a vote is the first kind.

| As if it were | Bills with a list | Calls right | of those, vote within 3 days | Voters not on the list |
|---|---|---|---|---|
| Jan 20 (run 52395055067) | 979 of 2,134 open | 7,147 of 7,947 (89.9%) | 1,525 of 1,634 (93.3%) | 533 of 11,188 |
| Jan 25 (run 52390569230) | 1,091 of 2,353 | 7,000 of 7,767 (90.1%) | not split out | 553 of 11,714 |
| Feb 2 (run 52395058404) | 817 of 2,362 | 4,061 of 4,268 (95.1%) | 2,077 of 2,172 (95.6%) | 297 of 7,519 |
| Feb 9 (run 52395061741) | 444 of 2,362 | 1,529 of 1,612 (94.9%) | 1,431 of 1,502 (95.3%) | 160 of 2,827 |

These tests guess each room's members from who had been voting there, because no dated list from January 2026 was kept; the live run has LIS's own list.

**On real 2027 bills (preview runs 52395051482 and 52397989781, Dec 28):** 48 lists out of 84 open bills; 35 have no committee yet and 1 waits for a subcommittee. All 48 name the committee the bill is in and its 15 voting
members, checked against our own committee and bill tabs. 313 of 720 members got a call; the rest say "can't call". The run asked LIS 15 questions.

The page's footer quotes a different test, the **2026 replay** (13,393 of 14,092, 95%), which knew the votes up to the evening before and who turned up. So the footer now says that, and that calls made further ahead are right less often.

## Why the lists don't use the fuller member history (tested 2026-12-28)
The model learns from a saved list that misses some members' past votes ([[state/open_anti_patterns]] #26). With those votes added, the calls were no more right, and the same 48 real 2027 bills got lists (309 members called instead of 313):

| As if it were | Calls right, as it runs now | With the fuller history |
|---|---|---|
| Jan 20 | 7,147 of 7,947 (89.9%) | 7,409 of 8,231 (90.0%) |
| Feb 2 | 4,061 of 4,268 (95.1%) | 4,430 of 4,655 (95.2%) |
| Feb 9 | 1,529 of 1,612 (94.9%) | 1,708 of 1,798 (95.0%) |

The extra calls in the test are lists the test itself had to leave out; the live run takes each member's party from Virginia, so it leaves nobody out. Only one sitting member has no past votes in the model, Delegate Guzman, who is called from party, bill and room alone. So the
model stays exactly as it was locked. On the same votes the fuller history was slightly worse ([[testing/first_vote]]).

## Assumptions, and what would notice
| Assumption | How it breaks | What notices |
|---|---|---|
| A vote's code names its room (`H14003V12`: committee 14, subcommittee 3) | LIS changes the pattern | committees not recognised are counted and alarmed |
| LIS's action code names the committee where its committee field is blank or wrong (`committee_ref`) | LIS renumbers its codes | a code not on LIS's own committee list is ignored, and the field is used as before |
| The roster is current | LIS is late after a reshuffle | voters not on the list are counted for every finished bill (`voters_not_listed`) |
| `HISTORY.CSV` joins votes to bills | It is frozen, as it has been for 2027 since July 30, 2026 | `votes_without_ballots`: lists stay, the recorded votes stay blank |
| Google's CSV of the tab starts with our header | A tab holding only text: Google folds rows into the header and the page finds no lists (seen on the preview tab, 2026-12-28) | counts are written as numbers (`test_serve_calls.py`) and the page now says the header is one row; a header that doesn't match reads "can't call" |
