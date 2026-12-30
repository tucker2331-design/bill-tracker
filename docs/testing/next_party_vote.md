---
tags: [testing, calibration, prediction, party, committee]
updated: 2026-12-30
status: active
answers: how will the other party vote on my bill next | which bills are hard to predict and can we do better | does it matter who voted yes in committee | does amending a bill win over the other party | will Republicans turn on my bill | will Democrats turn on my bill | which members should I call after the committee vote | does a member who voted no in committee vote no on the floor | does learning from older sessions help | does updating the forecast during the session help
open_loop: works, not on the site; demo waiting for the owner (tools/design_mocks/desktop/war_room_next_stop.html); going live needs it rebuilt on LIS codes, not action wording; and `next_party_vote.py score2027` scores the locked forecast after the 2027 session
---

# How will each party vote the next time? (2026-12-26)

> **Corrected 2026-12-30: the gain is real but smaller than the tables below say.** Our bill list was copied after each session, so its titles, twins and co-sponsors held a little of the result ([[testing/first_vote]], "The corrected scores"). On bills as filed (`filed_only.py`):
>
> | Hard bills, other party | Below | As filed |
> |---|---|---|
> | Side called right, today's vote only, then ours | 70.1% to 73.5% (z 5.7) | **69.6% to 72.8% (z 4.5)** |
> | 2024, 2025, 2026 (z) | 2.8, 2.9, 4.2 | 3.7, 1.3, 2.6 |
> | At 70% sure | 86% of 883 | 85% of 795 |
> | Learning again each week | 73.8% to 74.8% (z 5.1) | 72.9% to 73.1% (z 4.1): better chances, hardly more sides right |
> | A member's next vote, 2025 and 2026 | 93.3%, 93.6% | 93.3%, 93.6% (floor calls 97.0%, 96.8%) |
>
> The lift no longer passes in 2025 alone. After the 2027 session, `filed_only.py score2027` scores both locked forecasts on bills as filed.

Owner: *"im thinking of the bills that r really hard for us to predict rn"* and *"keep trying stuff"*. The transcript studies learned from about 1,500
hearings with captions. This one learns from **every committee approval since 2023: 12,771**, with no AI and no transcripts.

- **Question:** a committee has just approved the bill. What share of the other party (not the patron's) votes yes at its next recorded vote, on a later day?
- **Hard:** today's vote alone puts that share between 0.2 and 0.8. That is 1,891 of the 10,255 scored, on 1,307 bills.
- **Score:** learn from earlier years, score 2024, 2025 and 2026; one value per bill; a gain counts at z of 3 or more. Pieces were chosen on these same years,
  so the clean test is 2027.

Source: Virginia committee and floor roll calls (`committee_votes.py`: legacylis files for 2023 and 2024, LIS for 2025 and 2026).

## Result: the first real gain on the hard bills

| Hard bills, other party | Today's vote only | Now | z |
|---|---|---|---|
| Side called right, all three years | 70.1% | **73.5%** | 5.7 |
| 2024 | 71.6% | 75.8% | 2.8 |
| 2025 | 70.6% | 73.0% | 2.9 |
| 2026 | 68.5% | 71.8% | 4.2 |

Over every bill it moves from 87.6% to 88.3% (z 8.9).

**It knows when it knows.** On the hard bills:

| How sure it is of a side | Bills it can say that about | Right |
|---|---|---|
| 60% or more | 1,364 of 1,891 | 80% |
| 70% or more | 883 of 1,891 | 86% |
| 80% or more | 376 of 1,891 | 89% |

So nearly half the pile we would have called "can't say" can be called, and is right about 6 times in 7. The rest should still say "too close to call".

**What does the work** (change on hard bills when it is taken out):

| Piece | z without it |
|---|---|
| **Who** in the other party voted yes or no today, each judged by how often they backed this side's bills before | -3.8 |
| How the party voted on the most alike earlier bills | -2.0 |
| Earlier votes on this bill and on its twin in the other chamber | -1.6 |
| The patron's and room's track record; title words | -1.0; 0.8 (carry nothing alone; kept only because the locked version has them) |

**Dropped:** how the party voted in that room over the last 10 days (z 1.6).

**Transcripts on top, 1,624 hearings, 287 hard bills:** minutes z 0.6; who spoke and for which side -1.1; how partisan the talk sounds -1.3; all three -1.6. A
fourth study with the same answer: the votes already hold what the talk would tell us.

**Where it still fails:** the 6% of hard cases where the next vote is to stop the bill. It calls the side right on only 27% of them. That is what
[[testing/money_committee]] is for, so the two belong side by side.

**The patron's own party:** same side as today 95.7% of the time. Only 210 hard cases, z 2.3, not enough.

## Does rewriting the bill win them over? No (`next_party_moves.py`)
12,771 approvals, 2023 to 2026, counts of what happened, not proof of cause:

| Other party in committee | Approvals | Its yes share next time | ... bill changed in that committee | ... not changed |
|---|---|---|---|---|
| All yes | 7,772 | 89% | 89% | 89% |
| Split | 2,602 | 49% (54% that day) | 48% | 49% |
| All no | 2,397 | 5.5% | 6% | 5% |

On split bills, a change moves the other party by nothing beyond what was expected (z 0.5). **A unanimous no in committee almost never turns:** about one member in twenty.

## Naming the members (`next_member_vote.py`)
The party forecast plus each member's own record: how often they back this side's bills, how often they break from their own party on them, and their
latest vote on this bill. 393,110 member votes, scored on 2025 and 2026.

| Other party's members, when that party is split | 2025 | 2026 |
|---|---|---|
| Right from the party forecast alone | 67.9% of 13,780 | 66.3% of 14,906 |
| Right from the member's own record and today's vote | 74.1% | 70.2% |
| **Right from both** | **75.0%** | **73.7%** |
| ... when at least 80% sure of the member | 87.3% of 5,146 | 85.2% of 6,109 |
| ... when at least 90% sure | 88.8% of 1,876 | 91.8% of 1,895 |

Both together beat the party forecast in each year (z 6.1 and 4.1) and the member's record alone (2.3 and 9.8; 2025 is short of 3). [[testing/first_vote]] covers a bill's first vote; this covers every vote after a committee has acted. Being "90% sure"
and right 89 to 92% of the time is honest.

### A no in committee usually stays a no (counts, `sticks()`)
Members who voted on the bill in committee, at its next floor vote:

| In committee | Voted no on the floor, 2024 | 2025 | 2026 |
|---|---|---|---|
| Patron's party, voted **no** while the party said yes | 109 of 167 (65%) | 104 of 186 (56%) | 130 of 186 (70%) |
| Patron's party, voted yes with it | 205 of 15,038 (1%) | 59 of 13,049 (0.5%) | 78 of 22,877 (0.3%) |
| Other party, voted **no** while its members said yes | 546 of 727 (75%) | 506 of 730 (69%) | 574 of 805 (71%) |
| Other party, voted yes with it | 443 of 6,301 (7%) | 266 of 5,550 (5%) | 510 of 6,600 (8%) |
| Other party, voted **yes** while its members said no | 236 of 541 (44%) | 95 of 312 (30%) | 157 of 387 (41%) |

What a lobbyist can take from it: a member who broke with the party to vote no in committee is still a no about two times in three, so call them first. The one member of the
other party who said yes alone is soft: about four in ten are gone by the floor. As an extra input it did not help the forecast in both years (z 0.5 and 2.7), so it is a fact to
show, not a change to the model.

### Sure calls can all be wrong together (2026-12-26)
Members of one committee are not separate guesses. When a money committee shelves a bill, every "yes" on it is wrong at once. Calls at 81 in 100 or more, either way:

| Where the committee's report sends it | Calls right, 2025 | Calls right, 2026 | Votes where most calls were wrong, 2025 | 2026 |
|---|---|---|---|---|
| Floor | 97.1% of 69,837 | 96.9% of 109,053 | 26 of 1,556 | 36 of 2,112 |
| Money committee | 92.0% of 7,066 | 89.7% of 9,412 | 61 of 578 | **127 of 845** |
| Other committee | 97.1% of 16,704 | 97.3% of 23,227 | 4 of 712 | 3 of 879 |

"Sends it" is read from that day's report. The first version was told where the next vote really was, which is only known later. The next recorded vote after a floor report is sometimes the other
chamber's committee, because many bills pass the floor in a block with no vote of their own. Bills that never got another vote are not in this table.

So: **name members for a floor vote; for a money committee show only the committee's own chance** ([[testing/money_committee]]). An average hides this, so any member forecast
must also be counted by vote. Giving the member model the money committee's chance helped but did not cure it.

**The calls already on the site** (a bill's first vote, `serve_calls.py`, 2026 replay run again 2026-12-26 without writing): right on 13,365 of 14,070 (95.0%; **corrected 2026-12-30 to 12,125 of 13,064, 92.8%**, [[testing/first_vote]]), and most calls wrong on 78 of 1,767
votes (4.4%). Sound, so nothing changes there; the count is now in every run. The replay is 26 calls off its locked numbers (14,096), 4 off in October. The locked code is the same; the likely
cause is the numpy version fixed this month (not proven).

**Demo waiting for the owner** (https://claude.ai/artifact/M47gbFCAtNkXpHuPUt7qbr, put at a link 2026-12-28): `tools/design_mocks/desktop/war_room_next_stop.html`, the live War Room bill page with a "Next stop" row and the floor's member calls. Adds no
new style. Two changes from the approved list: the members we can't call come first, because those are the ones to phone, and money committees name nobody.

**Does being called on by name in the hearing say how a member will vote?** No (z -1.2 on 20,661 member votes with captions). Members of the other party
called by name voted yes 59% of the time, against 57% forecast (182 votes).

**Locked for 2027:** `frozen/prereg_2027_next_party_vote.json` (party) and `frozen/prereg_2027_next_member_vote.json` (members, floor only: right 95% or more, and most calls wrong on no more than 3% of votes).

## Second round: six new ideas (2026-12-28)
Owner: *"constantly looint to improve the accuracy of our prediction modeling by any means necessary"*. The locked versions are untouched. 26 versions of six
ideas, all on the same 1,891 hard approvals (1,307 bills), each year forecast from what came before it. Gains are over the locked forecast.

| Idea | Hard bills, side right | z | 2024 / 2025 / 2026 z | Verdict |
|---|---|---|---|---|
| **Learn again each week from this session's settled bills** | 73.8% to 74.7% | 4.5 | 4.9 / 0.5 / 0.9 | kept |
| **Count the members the locked version misses** (below) | 73.8% to 74.4% | 1.8 | 2.0 / 0.4 / 0.4 | kept: it is a correction |
| **Both** (`next_party_vote_weekly.py`) | **73.8% to 74.8%** | **5.1** | 5.3 / 0.5 / 1.7 | **locked as a candidate** |
| Teach it 2019 to 2022 too, 12,000 more approvals (`va_rolls.py`) | 73.8% to 74.4% | -0.5 | 2.5 / -2.1 / -3.0 | dropped: old years mislead 2025 and 2026, also when they weigh less or 2021 is left out |
| Place each bill by who has voted for it, every member on one map | 73.5% to 73.7% | 3.0 | 1.7 / 2.2 / 1.5 | dropped: z 1.3 once the weekly learning is in |
| Average 12 smaller models | 73.5% to 73.3% | 0.1 | 1.7 / 0.9 / -1.9 | dropped |
| Ask again the evening before the vote, with the twin bill's newest votes | 74.8% to 75.0% | -1.4 | none gains | dropped: what the twin does in between adds nothing |

(The locked forecast reads 73.5% in the first table and 73.8% here because the true votes now include the missing members.)

**Read it soberly.** Nearly all the gain is 2024, when the locked version had only one earlier year to learn from. In 2025 and 2026 it is too small to count. The clean test is
2027: `frozen/prereg_2027_next_party_vote_weekly.json`, scored on the same bills as the locked version.

**Members the locked version leaves out.** The shared name lookup has no party for Hashmi, R. Lee Ware, both Fowlers, Guzman, Brewer and Morrissey, so 31,835 of 972,250 member
votes (3.3%) from 2023 to 2026 were missing from its party counts, and bills they sponsored could not be scored (261 more now can). `va_rolls.py` works out their party from whom
they vote with; the same method gets 468 of 468 name spellings with a known party right. The locked files keep the gap so that their test stays the one we registered.

**What still goes wrong** (hard bills, the kept candidate): votes that stop the bill, 30% right in committee; bills where today's other party split about evenly, 66%.
Bills in the second chamber are easier (82%) than in the first (70%).

**Not checked:** Virginia titles, like Pennsylvania's ([[testing/pa_replication]] round 4), may change when a bill is rewritten. Only the "similar bills" piece reads them.

Related: [[testing/transcript_prediction]], [[testing/first_vote]], [[testing/second_chamber]].
