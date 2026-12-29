---
tags: [testing, pa, predictions, war_room]
updated: 2026-12-28
status: active
answers: how right are Pennsylvania's member vote calls | why does Pennsylvania never call a no | what happens to calls when a chamber changes hands | is Pennsylvania's Members list on | how do we match a Pennsylvania vote with no member id
open_loop: built and tested, not switched on; the owner says yes or no. The first live lists need the 2027 committees to be named
---

# Pennsylvania's Members lists: how right they are

**Short answer:** the calls it makes are right about 95 to 97 times in 100, and it calls about three in four members. It says "yes" or "can't call", never "no". Nothing of this is on the site.

A call means: *if this committee takes the bill up, this member votes yes.* It does not say the committee will. About 7 in 10 bills never get a committee vote.

## The tests
Each quarter's votes are called from earlier records only (`tools/calibration/pa/pa_member_replay.py`, results in `results_member_calls.json`).

| Session | Yes calls right | Members called |
|---|---|---|
| 2025-26 | 23,810 of 24,604 (96.8%) | 24,604 of 32,316 (76%) |
| 2023-24 | 21,266 of 22,408 (94.9%) | in the results file |
| 2021-22 | 8,134 of 8,363 (97.3%) | in the results file |

- **How good is that really?** Saying "yes" for everybody would be right 87.5% of the time in 2025-26. So the useful half is who it will *not* call: they hold 3,234 of the 4,028 no votes (80%). Read "can't call" as "talk to this person".
- **The other party's members:** calls right 7,696 of 8,018 (96%).
- **Why never "no":** those calls would have been right 139 of 240 times (58%).
- **When it goes badly:** on 26 of 1,490 votes in 2025-26, most of the calls were wrong together.
- **The live run on a past day** (`pa_live_backtest.py`): as of March 10, 2025, 1,011 lists, 3,812 of 3,962 calls right (96.2%); as of February 1, 2026, 2,746 lists, 4,117 of 4,267 right (96.5%), votes more than a month ahead included.
  Voters who were not on the list: 98 of 5,430 and 215 of 5,700.
- **A little flattering:** the co-sponsor lists in the tests are the final ones, because their dates are not in the file.

## When a chamber changes hands
The members' records come from years when the other party ran the room. In the 2023 House, right after it changed, calls for the other party's members were right on 97 of 125 in the first 25 votes (78%), then about 92% for votes 26 to 150, but only 55% in one stretch in mid-June.
Our members tab has the Senate at 26 Democrats and 24 Republicans for 2027, so this looks set to happen again in January. **The rule:** after a change, the other party's members read "can't call" until that chamber has held 25 votes. The bad June stretch would
still have got through; the log's count of calls scored is what would show it.

## Members without an id
Open States gives no id for some votes. In the test runs they were all by one member, Tom Jones, who moved from the House to the Senate in December. The rule, for anyone: use the id when there is one; otherwise the one person in the directory with that name who held a seat in that
chamber on that day. A member who changes chamber can lose their old seat in that directory, so if nobody else has the name, their official Pennsylvania page for that chamber counts as the seat. No match, or two: the vote is kept, marked unmatched, counted, and an alarm rings.
The first version of the rule failed on the real directory (905 votes unmatched, run 52407691446) after passing on a simulated one; the second finds them. With the id taken away, all 260 seats held in 2025-26 are matched by name.

## Assumptions, and what would notice
| Assumption | What notices |
|---|---|
| The assignment feed is this session's | a feed for another session is refused; bills wait under "committees not named yet" |
| Open States keeps up | floor votes in PA's own feed that we lack are counted and alarmed (`floor_gaps`) |
| Every serving member has a party | counted, and the room gets no list |

Sources and the committee-vote check: [[knowledge/pa_votes_sources]]. Virginia's version: [[architecture/war_room_lists]]. Earlier tests: [[testing/pa_replication]].
