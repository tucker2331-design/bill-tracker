---
tags: [testing, calibration, prediction, transcripts, virginia]
updated: 2026-12-26
status: active
answers: can transcripts tell us how a party will vote | do committee transcripts improve predictions | does what people say at a hearing predict whether a bill passes | does public testimony predict a bill's fate
open_loop: no gain on 2026; rerun the same code once a second full session has transcripts
---

# Do committee transcripts improve our predictions? (started 2026-12-26)

Owner, 2026-12-26: *"one of the biggest things i'd hope to get out of this is improving prediction modeling accuracy bc we
have all of the info about how ppl feel about the bill etc. see how it works out if it doesn't work on the first try keep
working and trying"*

October's look ([[testing/influence_and_sources]]): stated opposition and long debate went with later failure, p = 0.07 to
0.17 on 467 bills, never tested as a model input. This is the proper test, on about twice the meetings.

## The plan, written before any result
- **Question:** a bill has just survived a hearing. Knowing everything we know without the transcript, does the transcript
  improve the forecast of what happens next?
- **Row:** a bill at a meeting with captions and a recorded vote that day which it survived. Outcomes: (1) it goes on to pass
  that chamber; (2) it passes both chambers. A veto is not the committee's story, so it is not the outcome.
- **Baseline it must beat:** that day's vote (share of yes, and by party), patron's party against who runs each chamber, chamber,
  stage (subcommittee or committee, own chamber or second), referral to the money committee, co-patrons by party, year, days
  into session.
- **Hearing information:** minutes, words, turns, questions, public speakers, stated support and opposition; then the words
  themselves.
- **Scoring:** log loss per bill, and how well it ranks (AUC). A gain counts at z of 3 or more, this project's usual bar.
- **Locked away:** one bill in three, picked by a hash of its session and number, before any result. Every idea is tried on the
  other two thirds only. The best one is scored on the locked third **once**.
- **Second check:** train on sessions before 2026, score 2026.
- **How to run it:** the commands are at the top of `tools/calibration/transcript_predict.py`; scikit-learn 1.10.0 was used.
- **Every try is listed below,** including the failures.

## Result: no gain yet

**None of the tries reached z 3 in favour, so the locked third was not scored and nothing goes into the live forecasts.**
2,819 rows, 1,589 bills, 262 meetings; 2,616 of the rows are 2026. Unlocked two thirds only. Gain is log loss per bill
against the same-strength baseline; higher is better.

| Try | Own chamber → passes it (777 bills) | → passes both (777) | Second chamber (709) | Easy yes today, 10%+ no next (664) |
|---|---|---|---|---|
| Counts of talk (minutes, questions, "in support", "concern"…) | −0.0000, z −0.0 | −0.0000, z −0.0 | −0.0061, z −1.0 | −0.0115, z −1.8 |
| All the words | +0.0002, z 0.1 | −0.0005, z −0.2 | −0.0006, z −0.2 | +0.0044, z 1.3 |
| Who speaks for and against, 13 measures | −0.0034, z −1.1 | +0.0025, z 0.5 | −0.0062, z −1.6 | −0.0060, z −1.2 |
| Two signals only: stated opposition, money talk | +0.0022, z 0.8 | +0.0014, z 0.3 | −0.0030, z −1.5 | −0.0030, z −0.9 |
| Money talk only | +0.0032, z 1.3 | +0.0032, z 0.7 | −0.0027, z −2.9 | −0.0036, z −1.2 |

Tried on the first 2,741 rows and not repeated, all below z 1.1: the bill's title, title with words, sides with words,
opposition alone, six signals.

**What this does not show.** It is one session, so the planned second check (train on earlier years, score 2026) could not
run: 2023 to 2025 give 203 rows. A gain smaller than about 0.008 (passes its chamber) or 0.014 (passes both) would be missed
at this size. The money lead would need about five times the bills to prove, if it is real.

The first run showed z 3.7 for the words on the last column. It disappeared once the baseline was made as strong as the
transcript model and duplicate recordings were removed: a weak baseline, not a finding.

**What the reading showed** (14 unlocked bills read by hand):
- "Anyone in opposition?" is said on nearly every bill, so counting those words measures ritual. October's test did that.
- People's own words do go with failure: where someone says "we oppose", 56% of bills went on to pass both chambers against
  75% (72 and 928 rows). Heavy money talk: 60% (161 rows) against 77% (732 rows with the least).
- But a bill people fight also gets a split vote that day, and the baseline already has the vote.

**Why older sessions add so little** (984 archive items from 2019 to 2026 checked, 2026-12-26):
- 253 have no usable captions: 102 of 151 from 2025, 66 of 131 from 2024, 69 of 123 from 2023. Their caption files are empty
  or absent. A spare machine transcript helped in 1 case, so an earlier note here that most had one was wrong.
- House meetings with captions exist for 2026 only.
- 2019 to 2022 have captions, but our member-by-member committee votes start in 2023, so they cannot be scored.
- Captions often split a bill number ("Senate Bill 11 65"). The first reader took that as bill 11; fixed, 16 rows gained.


## Second study: how will each PARTY vote? (plan written 2026-12-26, before any result)

Owner, 2026-12-26: *"i remember a wehile ago u saying that the biggest gap is knowing how a party will vote on something andf
you havent brought it up since. actually do some solid defendable research before ruling it out"*. Fair: the first study
asked whether a bill passes. That is not the gap.

**The gap in numbers** ([[testing/first_vote]]): we call a member's first vote right about 86 times in 100. If each party's
position on the bill were known, it would be 96 to 97. On the locked 2026 test the party's position was right 82.6%. Nearly
all that is left to gain is "which way does this party go on this bill".

**When a transcript can help at all.** It exists only once a hearing has happened, so it can never inform that hearing's own
vote. That leaves two moments:
- **A. The same bill's next recorded vote,** on a later day, in a later room. Two rows per hearing: the patron's party, the other party.
- **B. The twin bill in the other chamber:** its first vote, after the first twin's hearing.

**What is predicted:** the share of that party voting yes at that next vote; also shown as right or wrong on which way the
party's majority goes. The other party is the main result, because the patron's own party almost always votes yes.

**Baseline it must beat:** how each party voted at this hearing, plus everything in the first study's baseline.

**What the transcript gives, four tries fixed now:**
1. *How partisan it sounded.* A model learns, from other bills' hearings, which words go with the other party voting no at
   that same hearing. Applied to this hearing it says how partisan the talk was, whatever the vote said. The idea: talk that
   sounds more partisan than the vote warns that the party will turn.
2. *Who spoke for and against* (the 13 measures of the first study).
3. *The words themselves,* aimed directly at the next vote.
4. *1 and 2 together.*

**Scoring:** as before: gain in log loss per bill, five folds that keep a bill together, a gain counts at z of 3 or more, the
locked third untouched unless a try passes. **Second check,** since other years are thin: learn from the hearings of the
first part of 2026, score the later part.

**Added after seeing which votes come next, before any transcript was scored:** 1 next vote in 16 is a vote to shelve the bill,
usually unanimous ("continued to next session"). That is money or timing, not a party taking a side. So the same tries are
also scored on **votes to move the bill on** alone. That is the cleaner test of the party question.

**Also reported, whatever happens:** how often a party changes sides between the two votes (the most any method could win),
and the smallest gain this much data could detect.

### Results (2026-12-26): no gain that holds
Tool: `tools/calibration/transcript_party.py`. The locked third was not opened, because no try passed.

**Corrected the same day.** The first run counted a yes on a bill that lost ("Failed to report", "defeated") as a no on the
bill, and left those votes out of the cleaner test ([[failures/gemini_review_patterns]] #84). Every figure here is from the rerun.

**How much there was to win.** The other party's majority stays on the same side as at this hearing 85.8% of the time at the
next vote, 90.5% on votes to move the bill on, and 82.5% on the twin bill in the other chamber. The patron's party: 92.8%, 99.0%, 96.2%.

The other party, gain per bill (z; 3 is needed):

| Try | A. Every next vote (923 bills) | later 2026 only | A. Votes to move the bill on (850) | later 2026 only | B. Twin bill (357) | later 2026 only |
|---|---|---|---|---|---|---|
| How partisan it sounded | +0.0004 (0.3) | +0.0027 (2.2) | +0.0025 (1.7) | -0.0047 (-3.4) | +0.0051 (1.1) | -0.0078 (-1.9) |
| Who spoke for and against | -0.0015 (-0.9) | +0.0015 (0.8) | -0.0022 (-1.3) | +0.0018 (0.8) | -0.0035 (-1.0) | +0.0029 (0.9) |
| The words | +0.0035 (1.9) | +0.0023 (2.2) | +0.0056 (2.5) | -0.0031 (-2.7) | -0.0042 (-0.9) | -0.0019 (-0.6) |
| 1 and 2 together | -0.0013 (-0.7) | +0.0024 (1.1) | +0.0016 (0.7) | -0.0008 (-0.4) | +0.0059 (1.0) | -0.0011 (-0.2) |

The patron's party: no try reached 3 for the better (best z 2.2, twin bills); on every next vote, "who spoke" made it worse (-3.0).

**Reading it honestly.** The words are the only try with any sign of life: 1.9 and 2.2 on every next vote, 2.5 on votes to
move the bill on. But on that last one, taught on the early weeks and tried on the later ones, the way it would really be used,
they made calls worse (-2.7). Twenty-four scores were taken for this party, so a 2.5 by luck is not surprising.

**What this does and does not rule out.** At 2026's amount of data, moment A could only have shown a gain of roughly 0.003 to
0.007, so anything that size or bigger is unlikely, and a smaller one is still possible. Nearly all rows are one session. For
twin bills the test could only have seen 0.010 to 0.018, so that answer is weak. It also cannot help the first vote a party casts, which
is where most of the gap is, because no hearing has happened yet.

**What published work says.** Read in full: Thomas, Pang and Lee 2006 (what a speaker says predicts that speaker's own vote
in that debate: 66%, 71% with who agrees with whom, against 58% for always guessing the common answer; they left party out and said it
would dominate). Eidelman, Kornilova and Argyle 2018 (state bills reaching the floor: bill text adds 1.3 points over sponsor
and committee facts). Read without its appendices: Davoodi and Goldwasser 2024 (interest-group ratings add 2.1 points).
**Not read:** Budhwar's Cal Poly thesis, the closest study (committee talk to votes, California). Its file is refused to us.
The pattern fits ours: talk helps when nothing else is known, and little once party and the last vote are.

**Next:** run it again, unchanged, when the 2027 session has transcripts. The better road to the party's position before the first vote is
not transcripts.
