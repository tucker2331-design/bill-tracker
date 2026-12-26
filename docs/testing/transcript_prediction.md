---
tags: [testing, calibration, prediction, transcripts, virginia]
updated: 2026-12-26
status: active
answers: do committee transcripts improve predictions | does what people say at a hearing predict whether a bill passes | does public testimony predict a bill's fate
open_loop: test running; results go below the plan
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
- **Every try is listed below,** including the failures.

## Tries so far (unlocked two thirds, mostly 2026; the locked third is untouched)

Gain is log loss per bill against the same-strength baseline; z of 3 is the bar. 2,741 rows, 1,515 bills, 254 meetings.

| Try | Own chamber → passes it | → passes both | Second chamber | Easy yes today, 10%+ no next |
|---|---|---|---|---|
| Counts of talk (minutes, questions, "in support", "concern"…) | +0.0004, z 0.1 | +0.0019, z 0.3 | −0.0137, z −2.8 | −0.0153, z −2.2 |
| All the words | −0.0002, z −0.1 | −0.0009, z −0.4 | +0.0014, z 0.5 | +0.0041, z 1.1 |
| Who speaks for and against, 13 measures | −0.0037, z −1.2 | +0.0040, z 0.8 | −0.0067, z −1.8 | −0.0070, z −1.3 |
| Two signals only: stated opposition, money talk | +0.0022, z 0.8 | +0.0015, z 0.3 | −0.0026, z −1.4 | −0.0036, z −1.0 |
| Money talk only | +0.0032, z 1.3 | +0.0034, z 0.8 | −0.0023, z −2.8 | −0.0040, z −1.3 |

The first run showed z 3.7 for the words on the last column. It disappeared once the baseline was made as strong as the
transcript model and duplicate recordings were removed: a weak baseline, not a finding.

**What the reading showed** (14 unlocked bills read by hand):
- "Anyone in opposition?" is said on nearly every bill, so counting those words measures ritual. October's test did that.
- People's own words do go with failure: where someone says "we oppose", 56% of bills went on to pass both chambers against
  75% (72 and 928 rows). Heavy money talk: 60% (161 rows) against 77% (732 rows with the least).
- But a bill people fight also gets a split vote that day, and the baseline already has the vote.

Data trap: about 160 archive items have an empty caption file beside a good machine transcript (`.asr.srt`). A reader that
takes the first file finds a session silently missing; 2025 looked like 14 rows until this was seen.
