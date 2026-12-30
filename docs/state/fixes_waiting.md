---
tags: [state, live]
updated: 2026-12-30
status: active
answers: what fixes are built and not live yet | which bugs were found but are still waiting to be released | what order do the bug hunt fixes go in
open_loop: eight sets of fixes are built and tested, and not live yet
---

# Fixes built and waiting

Found by reading code nobody had gone back over since it shipped. Each is a patch in the project's files, under `bug-hunt/`, with its own bug page and log entry inside. A line leaves this page when its fix is live.

| Patch | What a visitor would have seen | When |
|---|---|---|
| `invite_links.patch` | An old invite link that explains nothing. A removed teammate getting back in with the link they joined with | Dec 31, after the Virginia calendar change is clean (Jan 1 at the latest); not waiting for PR 437; released by the review thread |
| `search_and_california.reviewed.patch` (the review thread's version, with its additions) | Names with accents not found in Search. California: the wrong latest vote on a day with several, and a hearing listed twice. The calendar's week arrows dead when next week's meetings fall early in it. A Pennsylvania committee listed twice for one day losing its second agenda. A bill or legislator's contact log cut at 200 entries. The Team page losing a new invite link, and Today keeping yesterday's date, after one failed read or one night. A member's year-only start date stopping a bill job. A yes to a position question left open on one bill saving on another. No sign-in button after one missed read, until a reload. A Virginia bill's summary never updating in an open tab | Jan 2, after Pennsylvania's Jan 1 job change has a clean run; taken back out that evening if not clean; same thread |
| `pa_members_jan1.patch` (now inside the Pennsylvania release, branch jan1 at e57b8ff4, which also keeps the member's saved row in an hour when the state's list can't be read) | Pennsylvania's new member for House District 187 has no page. A new session's majority party counted from whoever signed a bill first | Jan 1, inside the Pennsylvania release |
| `quiet_failures.patch` (goes on top of jan1 at e57b8ff4) | Nothing on screen. After 60 days with no work on the code, GitHub would have switched off every state's jobs and their guard. A missing Virginia subcommittee meeting would not have raised the alarm. One empty Pennsylvania seat would have stopped the election results job every day. A report under the wrong Virginia committee could pass the minutes check. In `worker/index.js` its step and the hourly start each need their own try block, each keeping its `errors.push(err)` | Jan 9, on its own (or Jan 7 or 10 if the hearings fixes slip), so the Jan 11 missing-meetings check runs on it |
| `virginia_member_list_shape.patch` (applies on jan1 by itself) | Nothing a visitor sees. The daily job prints the field names and status words of LIS's member list, which nobody has saved a real answer of; no extra request | any day before Jan 9, so the next fix can be checked against it |
| `virginia_new_members.patch` (goes on top of `quiet_failures.patch` and `virginia_member_list_shape.patch`; read the job's `member_list` line first) | Not happening today (all 140 seats have a page). A newly elected Virginia member would have no page until volunteers added them, and nothing would say so. The state's own list now fills the gap | Jan 9 as its own pull request once `quiet_failures.patch` is in and clean; if the day is tight, after Jan 13 |
| `california_committees.patch` (goes on top of the Pennsylvania release, whose page change it needs) | **Live now:** California shows last session's committee members as this session's (472 seats, three senators still on Assembly committees). Open States has not entered the new lists. Until it does, the page would show the committee's name alone | Jan 2 as its own pull request, after PR 453 has had a clean California run; if that day runs late, Jan 10; its first daily run is the check on Open States' own files, which the bug hunt thread can't read |
| `california_seats.patch` (goes on top of `california_committees.patch`) | **Live now:** Assembly 32's election winner is listed as serving, but the state's own table and floor roll show the seat empty. California's own list of all 120 seats now checks the member pages every day, and a new member Open States lacks turns the heartbeat to WARN | asked for Jan 10 with the California release, or Jan 2 if there is room |
| `california_roll_calls.patch` (goes on top of `california_seats.patch`) | California's committee members come from the state's own roll calls first and Open States second: a committee's members show once it has voted on two days, even if Open States is late (588 of 590 seats agree on 2025-26). It changes one credit line, "Members and roles: the Legislature's committee votes and Open States.", so it needs the owner's yes (picture: `california-roll-credit.png`) | Jan 10 with a yes, rebased on the January 10 California release first; useful from the first committee votes, mid January at the earliest and mostly March |
| `war_room_0004.patch` | War Room entries typed on an old page. With it goes the war room thread's `0005` patch (`no-broken-pages/`): the Team page losing its list or a new invite link after a failed read | after PR 428, and the owner's yes on its words |
| `house_agenda_fix.patch` | No bills on a Virginia House committee's meeting (340 of 341 pages read as empty) | Jan 7 |
| `missing_columns_2027-01-07.patch` | "Not vetoed" or "no hearing" on every Virginia bill when a state file is damaged, renamed or thrown away ([[state/open_anti_patterns]] #31) | Jan 7 |
| `house_hearings_on_bills.patch` | "No hearing yet" in the War Room on a House bill that has one | Jan 8 |
| `virginia_resolutions.patch` | Passed resolutions shown as waiting for the Governor (1,216 of 1,216 in 2026) | Jan 9, if the owner says yes to "Adopted" |

**Not known:** whether anyone saved a position on the wrong bill, or came back through an old link. The team databases can only be read from Cloudflare. Two count-only queries are ready in the project's files, `bug-hunt/two_count_only_checks.sql`.

**Fixed in the Jan 7 release:** the two ways the Virginia calendar job could drop a real meeting (listed twice with no description, or a second meeting of the same body that day).
