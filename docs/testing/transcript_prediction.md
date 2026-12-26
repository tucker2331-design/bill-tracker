---
tags: [testing, calibration, prediction, transcripts, virginia]
updated: 2026-12-26
status: active
answers: do committee transcripts improve predictions | does what people say at a hearing predict whether a bill passes | does public testimony predict a bill's fate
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
