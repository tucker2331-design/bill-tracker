---
tags: [architecture, war-room, predictions]
updated: 2026-12-30
status: active
answers: how does the Members list fill for a new session | why does a bill say "can't call" | why does a bill have no member list | what happens to the lists when their job stops | how often do the member lists update | how accurate are the live member calls | when does a House bill get its list
open_loop: the check for inputs that give results away rings on ordinary weeks and must be split before this goes live; two gaps reach no alarm yet (an unreadable row, a missing reasons cell); accuracy figures here are too high until the forecast fix is merged; approved 2026-12-29 on condition it meets the standards; goes live after the calendar and committee-code changes, by Jan 13. Watch the first real vote of 2027
---

# The War Room's Members list, during a session

Virginia only. `tools/calibration/live_calls.py`, job "VA · War Room · Update", writes one row per bill to the private tab `War_Room_Calls`. The model and the rule for
making a call are the pinned ones (`tools/calibration/frozen/prereg_2027_even_inputs.json`); this script only gives them the new session's bills, and changes neither.

## What a run does
1. Reads the session, committees and subcommittees from LIS, and who sits in each room that has an open bill. A member who has left a room is dropped ([[failures/assumptions_audit]] #218).
2. Finds the room that takes each bill's **first** vote, from LIS's own codes: the House votes in the subcommittee first and the Senate in the full committee (measured each run from earlier sessions, not typed in).
3. Calls each member of that room, from votes before today. No call is made between 19% and 81%: it says "can't call".
4. When the bill is voted on, the list stops changing and the real votes are added beside the calls.

**Which committee (rehearsal, 2026-12-29).** The field LIS uses for the committee is sometimes blank on a referral and sometimes wrong. Read alone, it put 9 of 513 bills in the wrong room for some days before their first vote, and those would have shown the wrong committee's members. The action code and LIS's own number settle it: all 307 subcommittee assignments we hold now land in the right room (47 were wrong).

It runs daily (cadence: [[knowledge/lis_api_safety]]) and stops early when nothing it reads has changed. If a source fails, or an alarm trips, the last good lists stay and Slack is told.

**Does an input know the result?** Every run compares each input between bills that passed and failed (`even_inputs.hints`), because two such inputs made the calls look better than they were until 2026-12-30 ([[testing/first_vote]]). One that leans too far stops the run and tells Slack. A session is judged once 100 bills have passed and 100 have failed; until then it is listed as too early (`sessions_too_early_to_judge`), not as passed.
**Not ready for the live job:** it stops the run on ordinary weeks. Played on 2026, it rang on Jan 28 and Feb 2 (`k_mroom` .15 against a limit of .12), not on Feb 9 or Mar 1. Those inputs count votes cast before the bill's own, so they should not be able to know its result. Cutting earlier sessions to the same date changed nothing (.146). It also missed the third hint. Asked of the forecast work: stop on inputs read off the bill's own record, only count the rest, and check whether a text changed after the vote.

**Practised on PR 454, not merged (2026-12-30).** That split exists there. One stop still rang, on Feb 2 (`rm_party` .122); the forecast thread decides which side it belongs on.
**The live job must trim summaries too.** It read them straight from the `Bill_Summaries` tab, so sentences the state adds after the result ("identical to SB 12", only on bills that passed) would have come back in January. The backtest can't show this, because it reads the trimmed files. The fix waits for 454's `as_filed()`, with the switch to the forecast without its booster: `war-room-lists/after-454-on-421.patch` in the project files.

## When a bill has no list
- **House:** until LIS assigns it to a subcommittee. In 2026 about 84% of House bills had at least a day between the assignment and the vote; 177 were voted on with no assignment shown at all.
- **Either chamber:** not yet in a committee, already in the other chamber, or a member of the room is missing from our directory (a short list would show a wrong "needs N").

**The page says which (owner's test, 2026-12-29: "are we going to cover up a potentially important signal bc it's not most of the time or are we going to find a 100% solution").** Until then every one of these read "no member calls for this bill". Now the job writes
one more cell beside the lists (`tools/calibration/list_status.py`): a reason for every open bill without a list, and when the lists were last checked. The 95 open bills that day: 48 lists, 35 not in a committee yet, 1 waiting for a subcommittee, 11 resolutions, none unexplained.

| What happens | What the War Room says |
|---|---|
| The bill isn't there yet (no committee, no subcommittee, other chamber, a resolution, new since the last run) | the reason, in grey |
| Trouble at our end with one bill (committee not on the state's list, room with nobody listed, a new kind of member, a member we can't match or have no party for, no answer from the model) | "No forecast for this bill". Slack hears which and why, once per bill |
| We could not read the lists, one row, or the reasons | no Members line: "none" would be a guess. An earlier good read stays up |
| The job has not finished for two days | the date the lists were last checked, in grey. The job's own alarm rings |
| Voted on, names not out | says so. To Slack after 3 days |
| Voted on something else (to strike, combine or send it on, or fewer than five voters: 73 of the 2,094 bills voted on in 2026) | says so |
| Voted since this morning's run, or moved to another committee | says so, from the bill's own row |

**No line here says our side failed** (owner, 2026-12-29: "why are you crafting messages to tell us the site is broken? how about it doesnt break in the first place"). Until then trouble was described on the page in red.

One bill's trouble no longer stops the others: the good lists are written and the run still ends red. The whole run writes nothing when calls stop being right, when voters are not the people listed, or when most of the open lists vanish at once. All 23 cases were planted in a real browser on 2026-12-29.

## How right it is
**Every figure in this section is too high and withdrawn (2026-12-30).** Three inputs gave results away ([[testing/first_vote]]). With two of them fixed, the same three days gave 4,370 of 4,759 calls right within 3 days of the vote (91.8%): Jan 20 1,471 of 1,542, Feb 2 1,858 of 2,032, Feb 9 1,041 of 1,185 (runs 52682144244, 52682146531, 52682148802). More than a week ahead, 5,382 of 6,254 (86.1%). The third is being fixed, and then this section is rewritten. Quote no figure until then.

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
| LIS's vote number joins votes to bills. `HISTORY.CSV` has been frozen since July 30, 2026; the per-bill action list carries the number too (all 829 recorded votes on our tab, 2026-12-29, were in LIS's vote file; 828 had the same count) | LIS drops the number, or its vote file stops as well | the bill reads "voted on; who voted how isn't out yet", and Slack is told after 3 days |
| Google's CSV of the tab starts with our header | A tab holding only text: Google folds rows into the header and the page finds no lists (seen on the preview tab, 2026-12-28) | counts are written as numbers (`test_serve_calls.py`) and the page now says the header is one row; a header that doesn't match is not used |
