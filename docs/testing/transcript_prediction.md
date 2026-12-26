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
