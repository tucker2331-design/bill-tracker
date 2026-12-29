---
tags: [state, release, plan]
updated: 2026-12-29
status: active
open_loop: approved 2026-12-29, each to go live only once it meets the owner's standards; the dates are on the status page
answers: what order do the waiting changes go live in | how do we turn a change off again | do the waiting changes work together | what was rehearsed before the 2027 session
---

# Release order for the waiting changes

Rehearsed 2026-12-29 in a copy, on `main` at `63e198ed`. The owner's yes covers every row, on condition each truly meets the standards (2026-12-29).

| Order | Change | By | Where it is | Undo |
|---|---|---|---|---|
| done | Alarm fixes (Pennsylvania cannot publish an empty 2027 list) | Jan 5 | live 2026-12-29 (PRs 411 and 424) | revert the merge |
| 2 | Virginia calendar takes missing bill actions from our own saved copy | Jan 8 | PR 428; rehearsed as project files `audit/held-2026-12-29b/` (`held-calendar`) | revert commit `46ab95f7` only, never the merge |
| 3 | Virginia committee from LIS's action code | Jan 13 | same folder (`held-committee`) | revert commit `4efecc96` only, never the merge |
| 4 | Virginia Members lists | Jan 13 | draft pull request on branch `claude/project-thread-x9d87v`; after merging, run "VA · War Room · Update" with `write` | revert the merge, then run the old job once so the tab holds last session's replay again; no 2027 bill then shows a list |
| done | Unfinished parts of the pages | none | live 2026-12-29 (PR 418) | revert the merge |
| last | Pennsylvania Members lists | after its 2027 committees are named | same pull request, off | set `features.predictions` back to false in `web/src/states/pa.ts` and remove the schedule |

Turning Pennsylvania's lists on is a separate small change (that setting, plus a daily schedule).

**Why this order.** The alarm fixes have the first date and touch every state's bill job, so they go alone and get a day of runs. 2 and 3 share one commit and merge in either order; the calendar goes first because without it the session opens with no bill actions. Use merge commits, never a squash. 4 follows 3 so that a bill's page and its Members list name the same committee:
with both on they agreed on all 2,177 bill-days before a first vote that we hold. Let each of 1 to 4 finish a full day of runs, with Health read, before the next.
**After an undo** the bill and calendar tabs correct themselves on the job's next full run; the site rebuilds itself on a merge.

## What was checked
- After each step, and with each of 1 to 4 undone from the full set: every offline test in the two test workflows passed, except `test_brain.py`, which fails in this container on plain `main` too and passes on GitHub.
- The pages, with everything on, Pennsylvania's lists included: signed out (Virginia, Pennsylvania, California), signed in (Virginia, Pennsylvania), 1440 and 390 pixels wide. No script errors signed in, no sideways scrolling, no broken words. Signed out shows only the sign-in page and every data request is refused.
- Everything together, on five later dates from January 12, 2027 to January 2029: 465 of 465 test runs passed.
- The legislator page still matches its design file exactly (0 pixels).

## What it turned up
- **Our Members lists read only LIS's committee field**, which is sometimes blank or wrong. 9 of 513 bills would have shown the wrong committee's members for some days. Fixed in PR 396 ([[architecture/war_room_lists]]).
- **2 and 3 each carried their own copy of a shared commit,** so they conflicted, and undoing all of 2 broke the bill job's committee lookup. Repackaged the same day on one shared commit; the full set built from the new packages is identical, file for file, to the one tested.

## Not checked
- The jobs were not run against the live sources: the calendar and committee changes were tested on saved rows. The first live run of each is the real check.
- Pennsylvania's lists were shown with example data from last session.
