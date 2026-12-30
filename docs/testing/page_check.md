---
tags: [testing, health, alarm, multi-state]
updated: 2026-12-29
status: active
answers: does anything open every page of the sites | how would we know a page is broken | what does the page check message in Slack mean | what if the page check does not run | what does the page check not cover
open_loop: ask the owner whether Health should show this job for each state
---

# The daily page check: every page of every site, opened

On 2026-12-29, 61 legislator pages were found showing an error, and no alarm had rung: every alarm watched the data or the jobs, and none looked at a page ([[failures/assumptions_audit]] #226). This job does.

## What it does
Once a day (`page_check.yml`) it builds each state's site from `main`, signs in as a pretend person on its own machine, reads the live sheets, and opens every bill page, every War Room bill page and every member page by clicking through (`tools/page_check/open_all.mjs`), and the main pages at computer and phone width (`tools/verify_site/run.mjs`). A new state joins when it has a settings file; a test fails until the job lists it.

**The list of pages comes from the sheets,** never from what the site shows, and is checked against the sheet's own count. So a page the site lost is a problem too.

**A page is broken when** it is empty, never shows its bill number or member's name, is still loading after 20 seconds, says one of the site's own error lines, shows a value that never filled in ("undefined"), raises a script error or warning, has a failed request, or links to a bill or member we have no page for.

## What it says
- One Slack message for each problem, not for each page, with the number of pages and three examples. The run lists every page. It repeats each day until the problem is gone.
- A state with no result, a short count, or a kind of page nobody opened is a problem of its own. None of them can read as "all fine".
- Health does not show this job yet: a line there is new words on screen, which waits for the owner's yes.
- **The check itself didn't happen:** `page_watch.yml` starts whenever Virginia's calendar job ends, so it doesn't depend on GitHub's schedule. It tells Slack when no check has finished for 36 hours, or when one finished without managing to say what it found.

## Proof (2026-12-29)
| Tried | Result |
|---|---|
| Every page, live data | Virginia 552 bills (two pages each) and 177 member ids; Pennsylvania 5,290 and 288; California 305 and 145. None broken. About 1, 5 and 1 minutes |
| Ten kinds of broken page, each planted on a bill, a War Room and a member page of a pretend site | each reported once, on the right page, and nothing else (`open_all.regression.mjs`, on every pull request) |
| One bill removed from what the real Virginia site receives | its two pages were reported, and only those |
| The run killed after 5 seconds | no result is left behind, which is told as "stopped partway" |
| Missing, cut-off, short and wrong-state results; never ran, late, stopped, Slack refusing | each one is told (`test_page_check.py`) |

## What it does not cover
- The copy Cloudflare serves, which needs a real sign-in. It opens the same code with the same data, so a site that is down or was never updated is not noticed here.
- Whether what a page says is right: the accuracy and completeness checks do that ([[architecture/state_health]]).
- New York, which has no site.
