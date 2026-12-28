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
193 bugs in 2 lists (27 more entries are findings, not bugs). The tables cover the main list; New York's own register adds 4.

| Kind | Newest 40 | The 149 before |
|---|---|---|
| The check or alarm itself was wrong, or could not clear (`alarm`) | 8 | 17 |
| Plain coding or process mistake (`slip`) | 7 | 41 |
| We assumed something about a source or a setting that was not true (`assumed`) | 6 | 31 |
| The source was down, late or wrong (`source`) | 5 | 6 |
| Something failed and nobody was told (`silent`) | 4 | 9 |
| One state's way of working was used for another (`state`) | 3 | 4 |
| The right data, shown in a confusing or faulty way (`look`) | 3 | 3 |
| A screen or copy kept showing something old (`stale`) | 2 | 6 |
| Saving cut off, overwrote or lost data (`lost`) | 1 | 11 |
| A new session or the off season broke it (`season`) | 1 | 3 |
| We read the wording of a text instead of a code (`words`) | 0 | 18 |

| Part of the system | Newest 40 | The 149 before |
|---|---|---|
| Health and its checks (`health`) | 10 | 28 |
| Site screens (`site`) | 10 | 11 |
| Bill data (`bills`) | 9 | 7 |
| Legislator pages (`people`) | 6 | 0 |
| Sign-in, team and alerts (`team`) | 3 | 5 |
| How we work (`process`) | 2 | 9 |
| Calendar data (`calendar`) | 0 | 83 |
| Research (`research`) | 0 | 6 |

| State | Newest 40 | The 149 before |
|---|---|---|
| Shared by every state (`ALL`) | 18 | 17 |
| VA (`VA`) | 13 | 124 |
| PA (`PA`) | 7 | 5 |
| CA (`CA`) | 2 | 2 |
| NY (`NY`) | 0 | 1 |

| Found by | Newest 40 | The 149 before |
|---|---|---|
| Us, by checking on purpose (`looking`) | 16 | 49 |
| The owner (`owner`) | 11 | 39 |
| An alarm or automatic check (`alarm`) | 11 | 12 |
| A reviewer, before or after merging (`review`) | 2 | 30 |
| Not written down (`unknown`) | 0 | 19 |

**The newest of each kind that came up more than once lately:**

- `alarm`: #216, #214, #210, #209, #207, #205, #204, #186
- `slip`: #208, #203, #200, #199, #189, #185, #180
- `assumed`: #201, #197, #196, #192, #190, #188
- `source`: #215, #206, #187, #182, #181
- `silent`: #212, #198, #195, #178
- `look`: #202, #193, #177
- `state`: #213, #194, #184
- `stale`: #211, #183
<!-- COUNTS:END -->

## What stops each kind, in every state
Read on 2026-12-28. "Gap" is what is still open.

| Kind | What catches it now | Gap |
|---|---|---|
| `alarm` | every watched job must be able to clear by a good re-run (#216); the scheduled read traces each new red line | nothing proves that every other alarm can clear. The biggest kind lately, so it is next |
| `slip` | undefined names, types, the approved-design pixel check, reviewers | none new |
| `assumed` | every source's assumptions are registered ([[architecture/state_source_register]]) | a new setting inside our own code has only the reviewers |
| `source` | retries, later tries the same day (#215), each source's own clock | an outage longer than a day still shows red, as it should |
| `silent` | the pre-push check refuses a swallowed error; each job leaves a heartbeat | a field nobody reads (#212) |
| `look` | every kind of page opened at two widths four times a day; approved pages pixel by pixel | a page that is right but confusing |
| `state` | [[architecture/shared_and_tuned]]; every state's site is opened, not only Virginia's | wording tested with one state's names only |
| `stale` | open tabs check for a new release and retry failed reads (#183, #211) | none known |
| `lost` | one-step table replacement; the stop on a sudden shrink | none known |
| `season` | a session typed into any job is refused (`tools/typed_sessions.py`, new) | the first weeks of each new session are still watched by eye |
| `words` | the rule against reading wording; none lately | older word lists remain |

**Caught before it happened, 2026-12-28:** New York's job had 2025 typed in and would have kept reading the finished session from January on
([[ny/failures/assumptions_register]] #4).

