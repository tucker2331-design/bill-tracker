---
tags: [testing, prediction, virginia, pennsylvania]
updated: 2026-12-29
status: active
answers: how do we know a forecast was made before the vote | how will the 2027 forecasts be scored | can someone change a forecast afterwards | how will we notice a forecast getting worse | when do Pennsylvania co-sponsors sign on | how do we know a day was saved whole
open_loop: Pennsylvania's daily job starts saving when the state lists its 2027 session; Virginia's half still waits for its yes and for PR 396; measure in January how many co-sponsors leave on an ordinary day
---

# The forecast record: saved before the vote, sealed, scored by itself

The forecasts locked for 2027 were written to be run once, after the session. Nothing would have shown that an answer came before the vote. This record does (`tools/forecast_log/`). **No page shows it.** The owner said yes to the daily job on 2026-12-29 ("yes"); it starts with Pennsylvania.

## What a daily run does
1. Stops if any locked file has changed, or if the saved record or its public seals don't agree.
2. Asks the locked forecasts about what is still open. Each question is asked once, the first run after it comes up. The War Room's first-vote lists are saved again whenever they change, and the last one before the vote counts.
3. Pennsylvania's co-sponsor lists, saved when they change (on since 2026-12-29). The state's file has no signing dates, so this is the only way to learn them, and they can't be had later.
4. Adds the forecasts to the `Forecast_Log` tab, reads them back, then sends one line per entry to this repo: its number, time and seal, no forecast. The seal is a fingerprint of that entry and of the one before it.
5. Scores every question that has been answered into `Forecast_Score`, and fails (Slack) if a warning below rings.

**Why it can't be changed afterwards:** changing, dropping or swapping an entry breaks its seal and all later ones; rewriting the whole tab breaks the match with the seals GitHub received and dated. **The limit:** whoever owns both the sheet and this repo
could still replace both. It guards against mistakes and doubt, not against us. A forecast counts only from the time its seal was public, and only for a vote on a later day (Eastern time).

## What is recorded

| Forecast | Asked | Scored when |
|---|---|---|
| Pennsylvania: out of its first committee (rounds 4, 5, 6) | the day after filing, once the committee is named | the bill is 90 days old: out by then or not |
| Virginia: first vote, each member | the War Room's daily list | that vote |
| Virginia: money committee | when the bill arrives there | nine in ten of its bills are settled |
| Virginia: next party vote, and its weekly version | after each approval | the bill's next vote |
| Virginia: next floor vote, each member | after a report that sends the bill to the floor | that vote |

Why 90 days: bills that come out do so on many dates, but bills that die only do so at the end. Scoring as answers arrive would make every forecast look too low.

**Not recorded:** the three rejected or superseded first-vote versions and the AI one (held). They can still be scored after the session, as their locks say. Virginia's carried-over bills need no record: that list has been in this repo since before the session.

## The rehearsal
Pennsylvania 2025-26 and Virginia 2026, each cut back to what was known on the day.

**Asked before the event, the locked forecasts say what they say afterwards:**

| Forecast | Asked early and later answered | Same side as when asked afterwards | Right, asked early | Right, asked afterwards |
|---|---|---|---|---|
| Pennsylvania, round 4 (ever out, by the session's end) | 3,727 bills on 16 dates | 99.4% | 80.8% | 80.8% |
| Pennsylvania, round 5 | same | 99.5% | 81.1% | 81.2% |
| Pennsylvania, round 6 | same | 99.4% | 81.6% | 81.4% |
| Virginia, money committee | 544 on 11 dates | 99.1% | 73.4% | 73.5% |
| Virginia, next party vote | 3,324 | 99.9% | 87.0% | 87.0% |
| Virginia, weekly version | 3,427 | 99.9% | 86.9% | 87.0% |
| Virginia, next floor vote (share of a bill's members, not each one) | 1,910 votes | 99.9% | 97.0% | 97.0% |

**The whole run, day after day** (fetch, forecast, save, read back, seal, score) also worked: four days of Pennsylvania's session and two of Virginia's. On June 2, 2025 it had scored 539 Pennsylvania bills. When one saved time was then edited, the next run refused to add anything.

**What a rehearsal can't show:** Pennsylvania's titles and co-sponsor lists can't be turned back to the day, so there the past forecasts saw a few late signers. The sheet and GitHub were stand-ins there; the first real run is below.

## The first real runs (2026-12-29)
- **Trial on the 2025-26 session, real sheet and real GitHub seal:** 2,981 forecasts saved, read back the same, and sealed about two minutes later with GitHub's own time and signature (`refs/seals/pa-trial`). A second trial read them again, found them unchanged against the seal, and added nothing.
- **A real run:** the state still lists only 2025-26, so it ended without saving anything, as it should.
- **Not proven yet:** a second day's forecasts added below the first on the real sheet, scoring a real answer, and the Slack message. The first 2027 bills will show the first two.

## Run it at night, not in the morning
Virginia often votes on a bill the day after approving it. A run after the day's votes and before midnight would have been in time for all 3,857 next votes in 2026 (2,868 in 2025); a next-morning run for 93% (92%). Money committee: 98% against 93%
in 2026. **GitHub's own schedule can't promise that:** it starts daily jobs 4.5 to 9 hours late as a rule ([[knowledge/lis_api_safety]]), so Virginia's half needs Cloudflare's clock.
So Cloudflare's clock starts the jobs (below). Pennsylvania is not in a hurry: 46 of the 1,213 bills that got out in 2025-26 did so within a day of filing.

## The early warnings
- **Worse than testing.** Each answer is held against how often past forecasts that sure came true (`expected.json`, every number year-ahead), one value per bill. It rings at 3 standard errors beyond a normal session's drift, on 60 bills or more.
- **Drift is in there because the first version was wrong:** without it, 5 of 15 ordinary past Virginia sessions would have rung. The allowance (0.05) was chosen by looking at those same sessions, so its real false-alarm rate will only be known in use.
- **Replayed day by day in 2024 to 2026 for the three next-vote forecasts:** it rang on 1 of 263 days looked at (members, one day in March 2026).
- **How fast it catches damage:** with 30% of a vote forecast's answers scrambled it always rang, typically after 60 to 112 bills. With 15% it usually did, after about 90 to 820.
- **It is weak for the money committee** (350 to 610 bills, a forecast that is right three times in four): scrambled answers went unnoticed in most sessions. That one has to be judged by its final score.
- **Gone vague.** A forecast that says "maybe" to everything is honest, so the first warning can't see it. A second one rings when a forecast is sure (81% or more) less than half as often as in its worst tested session. It needs no votes, so it works in the first week.

- **Pennsylvania is slower to show damage.** No false ring in any of its four past sessions, with a smaller allowance (0.025). With 30% scrambled it rang after 630 to 2,500 bills, and with 15% mostly not at all. So there it catches a break, not a gentle slide.
- **A third stop, for Virginia:** if more recorded votes have no bill than have one, the run stops. In 2026 the state's action file froze, and then new questions would simply not have appeared.

## Found on the way
- **Three locked Virginia forecasts would not have run on our job's software.** Money committee, next party vote and its weekly version use an option that scikit-learn 1.7.2 (our pinned version) doesn't have. They were made with 1.10.0, which needs
  Python 3.12. `constraints.txt` now gives 1.10.0 to jobs on Python 3.12, and 1.7.2 to the older ones. The locked files are unchanged.
- Pennsylvania's forecasts read 400 MB of past vote files for one fact, who sat on each committee. That is now a 17 KB file (`pa_seats.json.gz`), checked to give the same answers.
- Virginia's own action file and the source the forecasts learned from agree on 609 of 610 money-committee bills in 2026.

## Started on time, and only once a day
The owner said yes to this and to the missed-day message on 2026-12-29.
- **Two clocks.** Cloudflare's starts the job at 5:45 in the morning Eastern (`worker/daily.js`, with the key it already uses for Virginia's jobs). GitHub's own schedule stays as the backup, hours later.
- **Before starting it,** Cloudflare asks GitHub whether today's run was already started. It asks every 15 minutes until 9:00, so a lost start, or one cancelled in line, is made good.
- **Before working,** the job asks again (`once.py`): if a real run already succeeded today, it stops. Only one can work at a time, so two starts in the same second can't both save. If GitHub's list can't be read it goes ahead, because a second run only adds new bills and a skipped day is lost.
- **A failed run** has told Slack; the later clock gives it one more try. A person's own `write` run always runs.
- **Virginia's** needs its own workflow and one line in `DAILY_JOBS`, for example 22:30 to 23:45 Eastern. The window must end before midnight.
- **Checked:** whole simulated days, winter and summer time, and both checks against GitHub's real run list. The real start itself can only be seen once this is on `main`.

## What is on and what isn't
- **On:** Pennsylvania's daily job (`forecast_log.yml`; its time is in [[knowledge/lis_api_safety]]). It reads the export through the bill job's hourly cache. It saves forecasts and co-sponsor lists once the state lists 2027-28; until then only the `day` entry.
- **Off:** Virginia. Its run is in `run_va.py`, which no job starts. It reads what the War Room's 2027 job reads (PR 396), which has no yes yet.
- **A trial run** (`trial` in the job's menu) does everything for real on whatever session is current, in tabs ending `_Trial` and seals named `pa-trial`, so the record itself stays clean.
- **Why Virginia has a file of its own:** the source check follows every import of a scheduled job, and one shared file made Pennsylvania's job look as if it read Virginia's files. It still sees one false link (a function named `features` in a locked Pennsylvania file, taken for the Virginia file of that name), so `VA.closed_session_files` is in the source register. The job itself reads none of those.
- **Watched from outside** (`forecast_watch.yml`, `watch.py`), whenever Virginia's calendar job finishes, which Cloudflare's clock starts. See the next section. It is kept off the sites' Health pages, because those are for what visitors see.

## A short save can't pass for a quiet day
The owner's test, 2026-12-29: "are we going to cover up a potentially important signal bc it's not most of the time or are we going to find a 100% solution". The first version fell short of it in eight ways, all fixed the same day.
**Every run now ends with a sealed `day` entry**: when the state's file was made, how many lists were read, what changed, and what could not be read or found. "No new co-sponsors" can only be read from a day that says every list was read. A day with no entry was not saved.

| What could go wrong quietly | Before | Now |
|---|---|---|
| Nothing changed, or nothing saved? | Looked the same | A `day` entry every run, also before the 2027 session is listed |
| The state's file is cut short | Up to a tenth of the bills could be missing unnoticed | The file states its own total. If that is off by one, nothing is saved, Slack is told, and the later clock tries again |
| One co-sponsor list can't be read | Saved as the shorter list | A bill's sponsors are numbered; a gap, repeat or blank makes the list unknown, never "unchanged" |
| A bill on record disappears | Same tenth | Saved as gone, and told. More than a tenth (and more than five): nothing is saved |
| A bill never gets a forecast (no committee, no filing date, no usable answer) | A count in a log nobody reads, and left out of the score | Told by name, and counted as "never asked" in the score. All bills must add up, or nothing is saved |
| The file is old, or the state never lists its session | Looked quiet | Told after 4 days, and 3 days after the session opens |
| Slack doesn't take a message | A note in the log | The run fails, GitHub emails, and the message goes out at the next run or check that gets through |
| The job says it worked and saved no day; or never ran | Only "never ran" was noticed | The watch looks for the day's seal on GitHub, not the job's word. The job in turn checks that the watch runs |

- **Not noise:** a problem is told when it is new. One about the whole file or job is told again weekly while it lasts; one bill's is told once and then counted, in every `day` entry and every later message.
- **Measured first** on nine past sessions: the file's own total was right in all nine; sponsors were numbered without a gap on every bill since 2013 (about 27,000); at most 29 bills a session waited over a week for a committee.
- **Planted and caught:** each row above, in `test_forecast_log.py`. Also in whole runs on March 2025's bills (1,094, simulated): the untouched file saved every list and accounted for every bill. With one sponsor cut from HB17 and HB18's committee hidden, both were named and
  the other 1,093 lists saved. With the state's word for "referred" changed, 995 bills were told as having no committee. With one bill missing, or the file cut in half, nothing was saved.
- **Left open, and visible:**
  - A list cut off exactly at its end looks like members leaving. Who left is on record, and 20 such bills in one day are told. How many leave on a normal day isn't known yet; 20 is a first setting, to be measured in January.
  - Someone who signs and leaves between two saves is never seen. A signing day is known to within the gap between two `day` entries.
  - A missed day is told about 12 hours into the next. If Slack stays down, GitHub's email about the failed run is the only word. If both clocks stop, so does the watch.
