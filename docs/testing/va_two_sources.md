---
tags: [testing, virginia, calendar, history, committee]
updated: 2026-12-29
status: active
answers: can the calendar use the bill job's actions | is LIS's action code right about the committee | what happens when an action has no code | does the frozen history file affect the calendar
---

# Virginia: per-bill events against the history file, and the action code against the committee field

`HISTORY.CSV` has not changed since 2026-07-30 ([[state/open_anti_patterns]] #22). Two held changes rest on these numbers (#22 and #23 there). All measured 2026-12-28 on saved copies and the `Bill_Events` tab, with no extra request to LIS.

## The action code names the committee
| Checked | Rows | Result |
|---|---|---|
| Last action of every bill, 2026 and 2027 (`BILLS.CSV`) | 1,714 | 1,671 name a committee in words: the code matched all 1,671, the committee field 1,633. The other 43 name none (39 are "Committee Referral Pending", which has no committee yet). The other 4 were checked against LIS's committee field instead: it agrees on all 4. So no code is left unconfirmed |
| Every action of all 538 bills holding both fields | 2,168 | 2,163 agree. The 5 that differ are "Left in…" rows of 2026-11-17 (HB49, SB102, SB139, SB145, SB468), and the words side with the code in all 5 |
| Against the 2026 history file while it was still right | 658 | 658 agree |

- **No code, or a number we don't know:** the row is judged by the committee field as today, so a chamber contradiction still alarms. An unknown number is also counted and raises a warning. No row has been like that yet.
- **If LIS renumbered its codes,** code and field would part on many rows at once: more than 20 rows and more than 10% is a critical alarm. Today it is 5 of 2,168.

## The calendar on days the file was still right
The 2026 file cut at January 20 and refilled from the per-bill events (443 bills):
- 2,756 of 2,756 real actions are there. Not there, on purpose or by the source: 668 "Placed on agenda" rows, and 191 second rows the file writes for one referral. Seven "Floor Offered" rows are extra.
- 2,745 of 2,756 sit in the same committee. The 11 others were read one by one on 2026-12-29 and the new place is right in all 11, by LIS's own action code: 6 "Referred from A and referred to B" now sit in A, where the vote was; 1 subcommittee vote (HB1372, code `H0243`) sat in Agriculture and was Appropriations'; 4 "substitute printed" rows came after the bill had already gone to Appropriations.
- **The 668 "Placed on agenda" rows are not replaceable from LIS's lists,** and they were the only place a House agenda showed: [[state/open_anti_patterns]] #29.

## A bill sent on by a committee
LIS says where an action sent a bill, in the event's reference. Using it needs the committee's recorded vote, or LIS's own "refer onward" action. On 199 onward actions: 191 right, 0 wrong, 1 whose words name none, 7 not found (6 of them handled by the committee number, 1 stays unknown: HB1465).
Day by day, the old rule puts a bill where the file does on 2,665 of 2,666 bill-days, this one on 2,343: it moves a bill to its next committee at once, where the file waited. That changes what counts as right, so it is part of the owner's question.
A first version moved a bill on a motion that failed (SB228), which is why a recorded vote is required.

## Alarms: what could go wrong and still look fine (rebuilt 2026-12-29)
The first version had these gaps. Each real failure below is planted in `test_calendar_fill.py` and seen to ring.

| Real failure | First version | Now |
|---|---|---|
| The list stops in mid-session, after good days | silent until the good days were 10 days old | rings on the first floor day missing, two days later |
| Only one chamber's actions stop | silent | each chamber is judged alone |
| A bill is too long to save in `Bill_Events`, or the tab is empty | silent: the check read that same tab | every bill is compared with its own page, which Health checks against LIS |
| The check itself can't run | "0 behind of 0" | a critical alarm that says why |
| LIS doesn't say where a bill went, or uses a committee number we don't know | silent | counted and named (0 of 544 bills today) |
| The committee list fails to load for one run | the wrong place could be kept by the faster engine | the list is part of what saved rows depend on |

**One empty floor day is enough to ring, measured:** 65 chamber-days in 2025 (fewest actions 90) and 91 in 2026 (fewest 14), none empty. Days outside the session's own sitting days don't count: April 23, 2026 was empty for the Senate because it sat as the special
session. Real run on 2026-12-29's tabs: 1,083 actions added, 544 of 544 bills level with their page; with SB102 taken out, SB102 was named.
