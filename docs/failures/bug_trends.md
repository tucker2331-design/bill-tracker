---
tags: [failures, trends, multi-state]
updated: 2026-12-28
status: active
answers: which kinds of bugs keep coming back | where do bugs from every state go | how do we label a bug | what stops a kind of bug
---

# Bug trends: every state's bugs, counted by kind

Owner, 2026-12-28: *"constantly logging bugs from different states in a central place trying to systematically make our system perfect by
looking at trends of bugs anticipating them"*.

Each bug is written once, in [[failures/assumptions_audit]] or New York's [[ny/failures/assumptions_register]], with one line under its
header: `Labels: state · part · kind · found by`. `tools/bug_trends.py` counts them here, and the pre-push check refuses a bug with no
labels. The words allowed are at the top of that tool. The first 216 were labelled on 2026-12-28 from each entry's own text, one main cause
each; "Not written down" means the entry does not say who found it.

<!-- COUNTS:START (written by tools/bug_trends.py) -->
206 bugs in 2 lists (27 more entries are findings, not bugs). The tables cover the main list; New York's own register adds 4.

| Kind | Newest 40 | The 162 before |
|---|---|---|
| The check or alarm itself was wrong, or could not clear (`alarm`) | 9 | 18 |
| The source was down, late or wrong (`source`) | 8 | 9 |
| Something failed and nobody was told (`silent`) | 6 | 10 |
| We assumed something about a source or a setting that was not true (`assumed`) | 5 | 32 |
| Plain coding or process mistake (`slip`) | 4 | 44 |
| A new session or the off season broke it (`season`) | 3 | 3 |
| One state's way of working was used for another (`state`) | 2 | 5 |
| The right data, shown in a confusing or faulty way (`look`) | 2 | 4 |
| A screen or copy kept showing something old (`stale`) | 1 | 7 |
| We read the wording of a text instead of a code (`words`) | 0 | 18 |
| Saving cut off, overwrote or lost data (`lost`) | 0 | 12 |

| Part of the system | Newest 40 | The 162 before |
|---|---|---|
| Health and its checks (`health`) | 12 | 28 |
| Bill data (`bills`) | 9 | 12 |
| Site screens (`site`) | 7 | 14 |
| Legislator pages (`people`) | 7 | 4 |
| Sign-in, team and alerts (`team`) | 3 | 5 |
| How we work (`process`) | 2 | 10 |
| Calendar data (`calendar`) | 0 | 83 |
| Research (`research`) | 0 | 6 |

| State | Newest 40 | The 162 before |
|---|---|---|
| Shared by every state (`ALL`) | 19 | 22 |
| VA (`VA`) | 14 | 129 |
| PA (`PA`) | 5 | 8 |
| CA (`CA`) | 2 | 2 |
| NY (`NY`) | 0 | 1 |

| Found by | Newest 40 | The 162 before |
|---|---|---|
| Us, by checking on purpose (`looking`) | 22 | 54 |
| The owner (`owner`) | 9 | 43 |
| An alarm or automatic check (`alarm`) | 8 | 15 |
| A reviewer, before or after merging (`review`) | 1 | 31 |
| Not written down (`unknown`) | 0 | 19 |

**The newest of each kind that came up more than once lately:**

- `alarm`: #221, #217, #216, #214, #210, #209, #207, #205, #204
- `source`: #227, #223, #222, #220, #219, #218, #215, #206
- `silent`: #229, #228, #225, #212, #198, #195
- `assumed`: #201, #197, #196, #192, #190
- `slip`: #208, #203, #200, #199
- `season`: #226, #224, #191
- `look`: #202, #193
- `state`: #213, #194
<!-- COUNTS:END -->

## What stops each kind, in every state
Read on 2026-12-28. "Gap" is what is still open.

| Kind | What catches it now | Gap |
|---|---|---|
| `alarm` | every alarm with a memory is broken and repaired in a test, and must clear (`test_alarms_clear.py`); the scheduled read traces each new red line | five cases that cannot clear, none seen live yet ([[state/open_anti_patterns]] #24) |
| `slip` | undefined names, types, the approved-design pixel check, reviewers | none new |
| `assumed` | every source's assumptions are registered ([[architecture/state_source_register]]) | a new setting inside our own code has only the reviewers |
| `source` | retries, later tries the same day (#215), each source's own clock | an outage longer than a day still shows red, as it should |
| `silent` | the pre-push check refuses a swallowed error; each job leaves a heartbeat | 23 counts nobody reads yet ([[state/open_anti_patterns]] #27); the jobs' tests refuse a new one (`tools/unread_counts.py`) |
| `look` | every kind of page opened at two widths four times a day; approved pages pixel by pixel | a page that is right but confusing |
| `state` | [[architecture/shared_and_tuned]]; every state's site is opened, not only Virginia's | wording tested with one state's names only |
| `stale` | open tabs check for a new release and retry failed reads (#183, #211) | none known |
| `lost` | one-step table replacement; the stop on a sudden shrink | none known |
| `season` | a session typed into any job is refused (`tools/typed_sessions.py`); every kept list names its session (#223, #224); every test runs on dates up to two years ahead (`tools/future_dates.py`) | the first weeks of each new session are still watched by eye |
| `words` | the rule against reading wording; none lately | older word lists remain |

**Swept 2026-12-28, every state's code, for causes that repeat:** problems nobody sees (23 found, #27); saved data from the wrong session (2 found and fixed, #224); a source's list read only one page deep, as in #192 (none left: the
one paged list in Virginia and both in New York read to the end; GitHub's list of our jobs is one page of 100 with 46 on it, and a job missing from it is still judged); "nothing to check" passed as 0%, as in #172 (none left that decides an alarm, and a test already refuses it there).

**Caught before it happened, 2026-12-28:** New York's job had 2025 typed in and would have kept reading the finished session from January on
([[ny/failures/assumptions_register]] #4).

