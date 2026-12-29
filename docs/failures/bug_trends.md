---
tags: [failures, trends, multi-state]
updated: 2026-12-28
status: active
answers: which kinds of bugs keep coming back | where do bugs from every state go | how do we label a bug | what stops a kind of bug
---

# Bug trends: every state's bugs, counted by kind

Owner, 2026-12-28: *"constantly logging bugs from different states in a central place trying to systematically make our system perfect by
looking at trends of bugs anticipating them"*.

Each bug is written once, in its own file in `docs/failures/bugs/` (older ones are numbered in [[failures/assumptions_audit]]) or New York's [[ny/failures/assumptions_register]], with one line under its
header: `Labels: state · part · kind · found by`. `tools/bug_trends.py` counts them, and the pre-push check refuses a bug with no
labels. The words allowed are at the top of that tool. The first 216 were labelled on 2026-12-28 from each entry's own text, one main cause
each; "Not written down" means the entry does not say who found it.

**The counts:** run `python3 tools/bug_trends.py`. They are printed fresh each time, by kind, part, state and who found them, and not saved here, because a saved copy changed with
every bug and made any two fixes collide.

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

