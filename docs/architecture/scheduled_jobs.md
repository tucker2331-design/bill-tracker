---
tags: [architecture, jobs, alerting, health, operations]
updated: 2026-12-29
status: active
answers: what does each scheduled job do | a job failed, what do I do | what does this alarm mean | which jobs run by themselves | what does a red line on Health mean | when does each job run | is it safe to run a job by hand
---

# Every job that runs by itself: what it does, what red means, what to do

**When each one runs:** `python3 tools/scheduled_jobs.py` prints it from the job files. Times are not typed here, because they go stale. How often a state's jobs really do work, and why GitHub
starts them late, is in [[knowledge/lis_api_safety]]. A check fails if a job that starts by itself is missing from this page.

## Where an alarm shows
- **The state's Health tab.** Every six hours a watcher reads each job's last run: failed, overdue or never run. A red line there also stops that state's days-clean count ([[architecture/incident_counter]]).
- **Slack,** at once, for the jobs marked 🔔. It goes to our own Bill-Tracking workspace ([[architecture/alerting]]).
- **Email from GitHub,** for any failed run.
- A Claude run reads every Health tab four times a day and starts fixing anything new (the `health` skill, [[architecture/state_health]]).

## What to do with any red job
1. Open GitHub → Actions → the job's title → the newest red run → the red step. The last lines say what kind of trouble it is.
2. Match the word in capitals:

| Word | What it means | First thing to do |
|---|---|---|
| `TIMING_LAG` | the source hasn't caught up | wait one run |
| `API_FAILURE` | the source gave no usable answer | open the source's own page. If it is down, wait. If it is up, our reading of it broke |
| `DATA_ANOMALY` | an answer came and looks wrong | don't rerun first: compare the rows it names with the source |
| `COMMITTEE_DRIFT` | a committee we don't recognise | usually a new session's list. Find it on the source |
| `PARENT_CHILD` | a committee and its subcommittee were mixed up | find the bill on the source |
| `UNKNOWN` | none of these | a person reads the run |

3. The site keeps the last good data while a bill or calendar job is failing, so there is time to look. The page shows how old the data is.
4. Running a job again by hand is safe. Most ask for a mode and start on a trial run that writes nothing: pick `write` for a real one. Virginia's two ask for `manual`.
5. Fix the cause with the `health` skill's steps. **Never** raise a limit, skip a check or mark a row by hand to make red go away.

## Virginia: the data
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **VA · Calendar · Update** `calendar_worker.yml` | Reads the state's meetings, agendas and actions and writes the calendar 🔔 | One bad run holds the old calendar. Three held runs in a row fail loudly: the calendar is stuck | Read which limit was passed ([[architecture/alerting]]), then compare those rows with the state's site. [[architecture/calendar_pipeline]] |
| **VA · Bills · Update** `bill_tracker.yml` | Writes the bill list, sponsors, summaries and outcomes 🔔 | The list is getting old, or a run wanted to publish fewer bills than before and was held | Held: [[architecture/publish_breaker]]. Otherwise the table above |
| **VA · Legislators · Update** `va_legislators.yml` | Writes the member directory, committee members and each member's numbers 🔔 | Member pages keep yesterday's numbers | Look at which part failed: Open States' member list, or the state's committee list |
| **VA · War Room · Update** `war_room_calls.yml` | Each morning, forecasts how each member of a bill's committee will vote, and scores it once they have 🔔 | The lists stay as they were. The page says in red when they are too old | See which source it names. Nothing is written when one can't be read. How it works: [[architecture/war_room_lists]] |

## Virginia: the checks
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **VA · Calendar · Check — every meeting action has a time** `accuracy_sentinel.yml` | After every calendar run, re-reads the published calendar for missing times, unplaced actions and lost rows 🔔 | A visitor can see a wrong or missing entry now | Treat as urgent. The run names the rule and the rows. [[architecture/verification_durability]] |
| **VA · Calendar · Check — no meeting missing** `completeness_tripwire.yml` | Compares the state's own list of committee meetings with ours | A meeting the state lists isn't on our calendar. "EXTERNAL SOURCE CHANGE" means the state's list came back empty or changed | Look the named meetings up on the state's site. The worst kind of miss, so do it the same day |
| **VA · Votes · Check — committee votes match the minutes** `legevent_reconcile.yml` | Compares our committee votes with the official minutes, a second source | More than 1 in 100 votes sit under a different committee or date than the minutes say | Take the examples it prints and read the minutes for each |
| **VA · Calendar · Check — same result in any data order** `stm_order_invariance.yml` | Runs the calendar twice with the data in a different order 🔔 | A result depends on luck, so the calendar can't be trusted to repeat itself | A fault in our code. Start from the bills it lists |
| **VA · Source · Check — LIS feeds return what we expect** `endpoint_parity_audit.yml` | Looks for data feeds on the state's site that we don't use. A new one becomes a notice on Health, not a failure | The check couldn't run, or couldn't save its notice | Read the run. A new feed is a decision: use it, or list it with a reason in `tools/parity/consumed_endpoints.json` |
| **VA · Storage · Check — capacity, schema, retention** `sustainability_audit.yml` | Looks for trouble that is still coming: a sheet filling up, a changed column, a stuck run | Something is broken today. A warning in the run is not yet | The run names the check. Nearly full: see [[architecture/session_archive]] |

## Virginia: the housekeeping
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **VA · Calendar · Cleanup — trim schedule change record** `witness_retention.yml` | Deletes schedule-change rows older than 90 days | Nothing was deleted. It stops if the dates don't look right | Look at the first column of the tab it names. No hurry: the sheet has room |
| **VA · Health · Cleanup — trim alert history** `metrics_history_retention.yml` | Deletes alert history older than 45 days | The same | The same |
| **VA · Archive · Cleanup — compact old sessions** `compact_archive.yml` | Removes empty columns from saved sessions | It found data where it expected none, and left that tab alone | Look at the tab it names. Nothing was lost |
| **VA · Health · Incident record — monthly test and status** `incident_ledger.yml` | A fire drill: writes a test incident to the real record and reads it back | A real incident might not be recorded, so days clean can't be trusted | Fix before anything else on Health. [[architecture/incident_counter]] |
| **VA · Health · Watch — every job ran on time** `trust_surface_guard.yml` | Watches every job, the live site and the shape of the data, and rewrites Health | Health itself is old. A job it finds failing shows as a line, not as a failed run | Fix first: until it runs, green on Health proves nothing |

## Pennsylvania
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **PA · Bills · Update** `pa_bill_tracker.yml` | Reads the state's bulk file and writes bills, calendar, committees and members 🔔 | The site keeps the last good list | A held list: [[architecture/publish_breaker]]. The state's site refusing us (403): stop, don't retry by hand |
| **PA · Legislators · Update** `pa_legislators.yml` | Writes each member's numbers, from the state's files and Open States' vote files 🔔 | Member pages keep yesterday's numbers | From January, a missing 2027 vote link is not a failure: the page says it has no votes. See January, below |
| **PA · Legislators · Update — election results** `pa_elections.yml` | Writes past election results for each district 🔔 | The elections part of member pages is old. Results rarely change | No hurry |
| **PA · Votes · Update — forecast record** `forecast_log.yml` | Saves each forecast before the vote, seals it, saves co-sponsor lists, and scores what has been answered 🔔 | A day's record is missing or incomplete. **A missed day can't be made up later** | Same day: run it again with `write`. [[testing/forecast_log]] |
| **PA · Votes · Watch — the daily forecast record ran** `forecast_watch.yml` | Sends a Slack message if no day was saved for a day and a half 🔔 | The watcher itself broke | Check by hand that today's forecast record ran |

## California and New York
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **CA · Bills · Update** `ca_bill_tracker.yml` | Reads the state's daily bulk file and writes bills, calendar, committees and members 🔔 | The site keeps the last good list | A missing table in the state's file has happened between sessions ([[knowledge/session_rollover_2026_27]]) |
| **NY · Bills · Update** `ny_bill_tracker.yml` | Reads New York's bill service and writes its sheet. No site shows it 🔔 | New York's data is getting old. No visitor sees it | [[ny/state/current_status]] |

## Shared by Pennsylvania, California and New York
One run does each state separately, so one state's trouble never marks another.

| Job | What it does | What red means | What to do |
|---|---|---|---|
| **ALL · Bills · Check — outside checks per state** `state_checks.yml` | Reads each state's source again, on its own, and compares it with what we published | A mismatch shows as a line on that state's Health. A red run means the check couldn't be done | A mismatch: look at the bills it names on the source. It tries again twice by itself |
| **ALL · Health · Watch — every job ran on time, per state** `state_guard.yml` | The same watcher as Virginia's, for the other three | That state's Health is old | Fix first, as for Virginia |
| **ALL · Health · Incident record — monthly test and status, per state** `state_incident_ledger.yml` | The same fire drill as Virginia's | The same | The same |

## Every site, Virginia included
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **ALL · Health · Check — every page opens** `page_check.yml` | Opens every bill, war room and member page of each site on today's data and looks for blank, broken or wrong ones 🔔 | Some pages are broken, or the run couldn't open them all. The Slack message names the pages | Open one of the named pages on the live site. [[testing/page_check]] |
| **ALL · Health · Watch — the daily page check ran** `page_watch.yml` | Sends a Slack message if the page check didn't run or stopped partway 🔔 | The watcher itself broke | Check by hand that today's page check ran |

## How we work
| Job | What it does | What red means | What to do |
|---|---|---|---|
| **ALL · Code · Check — merge lock** `merge_lock.yml` | Judges each pull request, and after a merge checks that it really passed and that GitHub still enforces the rules 🔔 | A red run on main: a change got past the lock, or the lock was taken off. No page is affected by itself | Open the run: it names the pull request and what was missing. [[workflow/merge_lock]] |

## January 2027: red or odd, but expected
- **Pennsylvania, from January 5:** the state may name its new session before it has bills. The job then keeps the old list and says so. If the site is still on the old session on January 6, Health turns red: that one is real. Committees show no members until each chamber names them.
- **Pennsylvania member pages** show no 2027 votes until the owner fetches the new Open States link, which goes in `legislators/pa_job.py` (`OPENSTATES_FILES`). The numbers' own notes say no file is set.
- **Virginia, January 13:** the first weekly checks with real meetings run the Monday after, January 18. A check that says "nothing due" that day is wrong: look at it.
- **New York, about January 1:** it moves to 2027 by itself once its new list has a bill.
- What each state's change-over does, and what went wrong last time: [[knowledge/session_rollover_2026_27]]. What goes live before then: [[state/current_status]].
