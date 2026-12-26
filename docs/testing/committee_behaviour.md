---
tags: [testing, committee, transcripts, votes, virginia]
updated: 2026-12-26
status: active
answers: which committees are bipartisan | which committee gives opponents time to speak | does this committee treat minority party bills differently | who gets called on in committee | how do committees differ from each other | how long will I get to testify | what else can transcripts tell us | what did the Senate subcommittee recommend | does the full committee follow its subcommittee | is the second chamber easier | does being last on the agenda hurt
open_loop: Senate subcommittee recommendations lift the forecast from 79% to 91% but we have no source that is fast enough and allowed; the owner decides whether to ask the Senate Clerk
---

# How committees behave: who gets heard, and whose bills move

Owner: *"think about what else in general transcripts grants us what about bipartisanship what about which committees operate differently then others maybe this committee gives
the opposition no time to speak or certain voices are prioritized in certain committees or deprioritized ... there are likely tons of stuff u can find that would turn out
surprisingly useful remember we need to excel past the base line of our competition"*

## What we found (2026-12-26)
Recordings: 3,503 hearings, 270 meetings, 3,256 of them from 2026. Votes: every committee, 2022 to 2026. All of it is counting; no AI read anything.

| Finding | Numbers | What a team does with it |
|---|---|---|
| **In the House, testify at the subcommittee.** The full committee rarely hears anyone and rarely changes the result | Public heard on 313 of 389 bills in subcommittees (80%), 79 of 1,152 in full committees (7%). A subcommittee's vote to stop a bill stood on 1,444 of 1,454; its vote to report stood on 4,017 of 4,121 | Be at the subcommittee |
| **In Senate Finance and Senate Education and Health, the full committee is also nearly silent** | Heard on 45 of 976 (5%); median 1 minute a bill. Other Senate committees 612 of 986 (62%), 4.3 minutes | Go to their subcommittees |
| **The second chamber is quicker and easier while one party runs both** | Senate committees outside those two: Senate bills 7.1 minutes, public heard on 74%, 19% stopped; House bills 2.6 minutes, 51%, 4%. All bills: second-chamber committees stopped 5 to 12% in 2024 to 2026, 13 to 22% in 2022 and 2023, when the chambers were split | Do the persuading in the first chamber |
| **A bill someone speaks against is stopped more often** | 28% of 199 against 10% of 850; in the same room +20 points, z 6.3. This is not proof that speaking causes it: weak bills draw opponents | Fix the objection before the meeting |
| **Time limits are a habit of the room** | Mentioned on 62% of bills with comment in Senate Labor and Commerce, 55% in Senate Privileges and Elections, 7 to 32% elsewhere | Have a one-minute version ready |
| **Senate Courts asks for opponents more than supporters** | Opponents on 94% of bills with comment, supporters on 47% | Supporters: sign up, don't wait to be asked |
| **Being late on the agenda does not hurt** | Second half of a meeting against the first, 93 meetings: minutes 10.6 and 9.1 (z 1.7); public heard 78% and 65% (z 4.2) | Don't worry about the order |
| **Whose bills move differs a lot by committee** | Minority-party bills reported 2024 to 2026: 88% of 57 in Senate Transportation, 13% of 135 in House Finance, 2% of 49 in House Rules | Choose patrons with this in mind |
| **Bipartisan rooms** | Most of both parties voted yes on 89% of 477 votes to report in House Health and Human Services, 40% of 241 in House Public Safety. Split on party lines: 7% and 58% | |

**Do they repeat?** One year against the next (all committees): bills reported r 0.78, minority bills 0.75, party-line splits 0.76, both parties yes 0.69. Half the meeting days against the other half: public
heard 0.97 over 19 committees, minutes 0.94. Opponents asked (0.64), supporters asked (0.80) and time limits (0.74) rest on only 7 committees, so treat them as likely, not settled.
**Reading check:** 40 random hearings read by hand; "was the public heard" right on 39.

**Tried and not usable**
- *Is the minority's bill given less time?* A little: 0.4 minutes less in the same room (z -4.0), though Senate General Laws gives them more (7.9 against 4.3), and they are about as likely to be heard (z -1.6). Too small to act on.
- *Which party's members get called on?* Captions misspell surnames too often. Allowing for misspellings moved Senate Courts from 22% to 49%, and the result repeats at only 0.50 (0.6 was needed).
- *Bills left without a vote or put off:* differs by committee, but one year does not predict the next (r 0.22 and 0.43).
- *How the room sounds, in the forecast:* run again after the fix in [[failures/gemini_review_patterns]] #90. Still no gain (z -2.9 to 1.0).

### Senate subcommittees: the first real gain from recordings
Virginia publishes nothing about what a Senate subcommittee recommends. The chair says it aloud, and a fixed word rule reads it (`senate_subcommittees.py`). The first rule was wrong on about 10 of 40; the
second was right on 39 of a fresh 40.

| Heard at the subcommittee | Full committee then moved the bill on |
|---|---|
| Report | 253 of 267 (95%) |
| Put off | 11 of 69 (16%) |
| Stop | 2 of 19 (11%) |

| Forecast of the full committee's decision, 420 bills | Right side | Sure calls | Sure calls right |
|---|---|---|---|
| Without the recommendation | 79.0% | 201 | 191 |
| With it | **91.2%** | 319 | 300 |

z 6.6 over 397 bills. Counting only bills the committee took up on a later day (278): 86.3% to 90.6%, z 3.1. The "without" forecast is a simple one (committee, party, chamber, last vote).

**Against our best forecast** (`senate_subcommittees_vs_best.py`; the locked money-committee model of [[testing/money_committee]], learned on earlier years): 99 Senate Finance bills of 2026, right side
71.7% to **88.9%**, sure calls 37 (32 right) to 66 (62 right). The locked forecast re-tuned on 2026 without the recommendation gets 68.7%; against that fair
control the gain is z 4.9. **But 81 of the 99 went to the full committee the same day**, so there the gain is worth hours, not days. On the 18 taken up later it was
72.2% to 83.3%, z 2.7: short of the 3 needed.

**Why it can't be used yet.** The full committee votes a middle of 2 days later; the Archive posted these recordings a middle of 285 days later. LIS's "Senate subcommittee offered" rows say nothing (bills
go on at the same rate with or without one, 2025 and 2026). No published list was found: two web searches and the Assembly's own page index (`vga.virginia.gov/llms.txt`). The Senate's own video is closed
to automated reading, so it stays off. What is left: **ask the Senate Clerk** whether recommendations are, or could be, published, or whether captions may be read.

**Limits:** Virginia only; almost all 2026; a recording exists only for the meetings the Archive holds; words, not source codes, so none of the caption findings may go on the site as they are (rule 3). The
vote-based ones could be, once rebuilt on codes. Code: `committee_behaviour.py` (votes), `committee_hearings.py` (captions).

---
# The plan, as written before any result

**No AI reads anything.** Two sources: committee votes (every committee, 2023 to 2026, from LIS codes and roll calls) and captions (Internet Archive, 262 meetings, mostly 2026).

## What is measured, for each committee
| From votes (all committees) | From captions (recorded meetings only) |
|---|---|
| How often most of both parties vote yes together | Is anyone asked to speak against? Is anyone asked to speak for? |
| How often it splits on party lines | Words spoken after each call, and the number of people who gave a name or group |
| Minority party's bills reported, against the majority's | How often the chair sets a time limit or asks for name and group only |
| How a bill dies there: a recorded vote, or left with no vote | Minutes on a bill, for the majority's bills and the minority's |
| How often it changes a bill | How often a member speaks or asks something before the vote, and from which party |
| | Does the vote change when someone speaks against? |

## What counts as a real difference between committees
1. **It repeats.** Split each committee's meetings into two halves (every other meeting day) and compare: correlation of 0.6 or more across committees with at least 20 hearings in each half. For votes: one
   year against the next, 0.6 or more.
2. **It is big enough to act on:** the top and bottom committees differ by more than their own margins of error.
3. **The word patterns are right:** 40 hearings picked at random are read by hand; 36 or more must agree.
4. Floor of 20 hearings before any committee gets a number. Every number says out of how many. Counts of what happened, never a reason why.

Not reported: anything about a named member of the public; a member of the legislature only where the count is large and the words are the chair's.

## Second question, found on the way (plan written 2026-12-26, before any result): Senate subcommittees
Virginia publishes no vote or recommendation for a Senate subcommittee. 46 of their 2026 meetings are in the Internet Archive with captions, and the chair says the outcome aloud.
- **Read:** the last motion on the bill (report, carry over, pass by indefinitely, send on without a recommendation), by a fixed word rule. No AI. Hand check of 40 picked at random; 36 must be right, or stop.
- **Measure:** how often the full committee then does the same. Compare the forecast with and without it: without = committee, patron's party and own or other chamber. Gain counts at z 3 or more, one value
  per bill, learned on one half of the bills and scored on the other, five ways.
- **Say plainly:** how many days there were between the two meetings, against how long the Archive takes to post a recording, because a late recording is no use to anyone.
