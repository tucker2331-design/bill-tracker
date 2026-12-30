---
tags: [testing, calibration, prediction, committee, fiscal]
updated: 2026-12-30
status: active
answers: will the money committee kill my bill | will my bill pass the other chamber | will the governor veto my bill | if my bill is on the agenda will it be heard | what time will my bill come up | why did my bill die in Finance after everyone voted yes | which bills does Senate Finance shelve
open_loop: works, not on the site; a demo is the next step, and `money_committee.py score2027` scores the locked forecast after the 2027 session
---

# Will the money committee shelve it? (plan written 2026-12-26, before any result)

Why: on the bills our model finds hard, 47 of the 134 surprises were Senate Finance shelving a bill the policy committee had
approved ([[testing/transcript_prediction]] "Third study"). Nothing here needs a transcript until the last step, and no AI reads anything.

- **Who:** every bill a policy committee approved and sent on to Senate Finance and Appropriations, House Appropriations or House Finance, 2020 to 2026.
- **Question:** did that money committee report it, or not (continued, passed by indefinitely, tabled, or left there)?
- **Known at that moment only:** the policy committee's vote, patron, co-patrons at filing, day of the session, whether the twin bill has already been reported or
  shelved by a money committee, the patron's and the committee's record in earlier years, title words, and (2025 and 2026 only) the state's cost
  estimate if it was published by that day.
- **Score:** learn from earlier years, score the next (2022 to 2026). Gain in log loss over the plain rate for that committee, session
  length, patron's standing and own or other chamber's bill. (Changed after review to the toughest of five plain rates: committee, standing, has a twin.) A gain counts at z of 3 or more. 2026 has been looked at for the 28% figure, so it is not a clean year.
- **Last step:** does the policy hearing's talk (cost words, who spoke) add to the best version? 2026 only, five folds.

## Result: yes, this one can be forecast (2026-12-26)

> **Run again 2026-12-30 on bills as filed** ([[testing/first_vote]], "The corrected scores"): gain +0.045 instead of +0.053, z 7.4 instead of 8.1, ranks right 0.71 instead of 0.75. It stands, a little weaker. Senate Finance alone z 6.8, House Appropriations 3.1.
> "50 to 70%" came out at 56%. The cost estimate still adds nothing provable (z 1.0 and 1.2). The tables below are the first run.

`tools/calibration/money_committee.py`. 2,936 bills, 2020 to 2026; 2,299 scored, each from earlier years only.
Source: Open States action records for Virginia ([[knowledge/openstates_bulk_va]]).

| Forecast | Gain over the plain rate | z | Ranks right (0.5 is a coin) |
|---|---|---|---|
| The bill's record | +0.028 | 5.1 | 0.65 to 0.71 |
| and its title words | +0.041 | 6.5 | 0.74 |
| **and progress so far** (this committee's record this session, the twin bill's) | **+0.053** | **8.1** | **0.75** |
| ... Senate Finance only | +0.062 | 7.0 | 0.64 to 0.76 |
| ... House Appropriations only | +0.038 | 4.0 | 0.63 to 0.71 |

| It said the bill would be reported | Bills | Were reported |
|---|---|---|
| 0 to 30% | 9 | 22% |
| 30 to 50% | 137 | 35% |
| 50 to 70% | 470 | 52% |
| 70 to 85% | 641 | 73% |
| 85 to 100% | 1,042 | 88% |

It runs a little hopeful in the middle: "50 to 70%" came out at 52%. Every year gains (z 2.3 to 4.4); "progress so far" was chosen after seeing these years, and most of
its extra comes from 2025, when Senate Finance shelved 33% against 20% the year before.

**What a person can read off it, 2022 to 2026 (counts, not causes):**

| | Senate Finance shelved | House Appropriations shelved |
|---|---|---|
| All | 23% of 1,422 | 35% of 873 |
| Unanimous in the committee before / not | 22% / 23% | 33% / 36% |
| Twin bill already reported by a money committee | 2 of 144 | 3 of 33 |
| Twin bill already shelved by one | 22 of 26 | 6 of 7 |
| Patron in the majority / minority | 18% / 33% | 30% / 46% |
| Five or more co-patrons of the patron's own party / fewer | 16% / 23% | 22% / 39% |

**A unanimous vote in the first committee says nothing about the money committee.** That is the surprise behind most of our hard bills.

**Locked for 2027:** `frozen/prereg_2027_money_committee.json` (locked again the same day, after same-day twin actions were ruled out, before any 2027 result). Pass is z of 3 or more on every such bill in 2027.

### Tried on top, and dropped

| Added | z | |
|---|---|---|
| Patron or co-patrons sit on the money committee; its chair is one | 1.0 | |
| How its members already voted on the bill elsewhere | 0.5 | years with member votes only |
| The state's cost estimate | 1.8 and 0.7 | learned 2025 scored 2026, and the reverse |
| A member's budget request names the bill | -1.3 | |
| What it did with similar earlier bills | 0.6 | |
| The bill's path; what kind of title it has | 0.7; -0.4 | |
| The official summary's words | -0.2 | see the trap below |
| **Transcripts, 300 hearings:** minutes; cost words; who spoke and for which side; budget talk; every word | -1.4; -0.2; -3.1; -2.0; -2.4 | nothing to gain here |

Feeding this forecast into the party-vote model: z 2.7 over all hearings, 1.3 on hard ones, 0.6 when learned early and scored later. Not
enough. Show it as its own answer, not inside the vote forecast.

### Two traps
- **A missing summary gives the ending away.** Open States keeps "as introduced" text for only 42% (2025) and 28% (2026) of these bills, mostly the ones that died early.
  With it, summaries scored z 3.4; with Virginia's complete files, -0.2. Check who is missing before trusting any text.
- **"Continued to 2021 Sp. Sess. 1" is a pause, not an ending,** and Open States repeats last year's actions in a carried bill's next file (179 rows). Both read as shelved at first.

## The later gates (`tools/calibration/next_gate.py`)

Same method, bills that left their own chamber, scored 2022 to 2026.

| Gate | Cleared it in 2026 | z | Ranks right | Every year better? |
|---|---|---|---|---|
| Other chamber's policy committee | 93% of 1,290 | 13.4 | 0.60 to 0.82 | yes |
| Other chamber's money committee | 73% of 391 | 4.7 | 0.57 to 0.70 | yes, weakest in 2023 (z 0.8) |
| From crossing over to law | 71% of 1,375 | 20.5 | 0.54 to 0.80 | yes, least in 2026 (z 2.3) |
| Governor does not veto | 99% of 1,156 | 8.7 | 0.53 to 0.84 | **no: worse in 2026** |

**The governor forecast must not be used in a new governor's first year.** It carried the last governor's vetoes into 2026 and did harm (z -8.9).
Transcripts on top, 2026: other policy committee z 0.3 (619 bills), law 0.2 (681). Where opposition was heard in the first chamber, 48% of 52 bills
became law against 58% forecast: a lead too small to count.

## Will it be heard, and when? (2025 and 2026)
- **On a Senate committee's agenda, it is dealt with that day:** 87% of 2,025 (2025), 92% of 2,525 (2026), LIS docket against LIS history. By committee in 2026: 79% to 98%.
  Senate subcommittees leave no record, so nothing can be said there. House agendas are dated before the meeting, so they need the meeting's own date first.
- **The time cannot be forecast from the agenda.** 209 captioned meetings, 3,422 bills: House bills run loosely in number order (+0.39), Senate not (+0.06), though one senator's bills are taken together
  (15% of the time against 4% by chance). Knowing the agenda moves the miss from 19.8 to 19.8 minutes in the House and 36 to 35 in the Senate. Only live marks could do this ([[testing/committee_transcripts]]).

Related: [[testing/bill_fate]], [[testing/continuance]], [[testing/influence_and_sources]], [[testing/second_chamber]].
