---
tags: [state, live, debt, anti-pattern]
updated: 2026-12-30
status: active
answers: what known problems are still in the code | what known problems are still open | which silent failures are not fixed yet | why is a bill on the wrong committee
---

# Open Anti-Patterns in Code

> **Open:** #10 (theoretical), #21 (bill class for carried bills, partly fixed), #22 (same-day Virginia actions, decide before
> Jan 13), #23 (Virginia events naming the wrong committee), #24 (alarms that cannot clear by themselves), #25 (Virginia's member
> pages lose 2027 when 2028 opens), #26 (members with no party dropped from vote calls), #27 (counts nobody reads), #31 (Virginia's hearing file thrown away).
>
> **Fixed, moved to [[state/resolved_anti_patterns]] with their numbers kept:** #1 to #9 and #13 to #20. #28 too. There is no #11 or #12.

Live debt tracker for the "silent source-miss" anti-pattern surfaced in [[failures/pr22_post_mortem]]. Each entry is code that swallows a missing source signal into an invisible default. The governing rule is [[workflow/source_miss_visibility]].

This page is the counterpart to [[failures/gemini_review_patterns]] but for debt that is known-live-in-code, not just caught-in-review.

**Severity labels** use CLAUDE.md Standard #4 (`INFO` / `WARN` / `CRITICAL`):
- `CRITICAL` — data integrity at risk (silent data loss, a metric that is structurally wrong).
- `WARN` — unexpected but non-breaking (provenance loss, alert not routed to the right place).
- `INFO` — expected edge case.

---

## 10. `run_sequential_turing_machine` — `or`-on-nullable-pandas patterns in the STM body (deferred from #147)

**Status:** OPEN, deferred to a separate follow-up (flagged by Gemini on PR #147 r2, 2026-06-16).

**Severity:** `WARN` (theoretical) — the patterns are in the **moved STM body that has been running in production and passing the accuracy sentinel** (Section 9 = 0). So either the field is never problematically null, or the existing behavior is intended. Not an active bug.

**Problem:** several `row.get(<col>) or <default>` (and similar) expressions on pandas row fields inside the extracted `run_sequential_turing_machine`. `float('nan')` is **truthy** in Python, so `nan or default` returns `nan`, not `default` — a latent surprise if a field can be NaN and the code expects the default. Gemini rated some HIGH.

**Why deferred:** PR #147 is a **proven behavior-preserving MOVE** (660-line body verified line-for-line identical). Fixing these here would (a) break the pure-move guarantee, (b) risk a behavior change in production-validated code, (c) muddy an extraction PR. They predate #147 (the move only made the diff visible).

**Fix plan:** a separate, focused PR — first DATA-CONFIRM whether each flagged field is ever actually NaN at that point (don't change classification on a hunch — Standard #7); fix only the ones that are real, each with a before/after on the live metric. Do this AFTER the incremental-STM differential oracle exists, so any change is provably output-identical.

---

## 21. Bill class covers only new bills after a rollover, with no Health counter (found 2026-12-17)

**Status:** resolved 2026-12-30. The Health counter exists since PR#332 (`class_missing`). The class list is now asked for by bill number, so every bill gets its class: on the live 2027 list 561 of 561, the 443 carried over included
([[failures/bugs/2026-12-30-virginia-bill-classes-stopped-at-1000]]). The first fix (#192) asked for pages, which LIS ignores. **Still to watch:** a few resolutions LIS never lists there (8 of 3,645 in 2026) would keep the counter above 0 in a session.

`bill_tracker.py` (~line 756) asks `LegislationSearch` for the session's classes. In 20271 it returns only the 58
bills introduced in 2027, so the 443 bills carried over from 2026 have a blank Class. The count is printed to the
job log ("58 of 501 classified") but no Health counter shows the coverage, so a partial class list looks the same
as a complete one. **Fix plan:** publish `class_coverage = classified / universe` in the run summary with a WARN
below a measured floor, and look up carried bills' class from the session they were introduced in (their own
history's first session). Details: [[ideas/carryover_session_display]].

---

## 22. Same-day VA actions depend on a history file that stopped updating (found 2026-12-19)
**Where:** `bill_tracker.py` (history) and `calendar_worker.py` (LegEvent cache Tier B, "HISTORY.CSV hash changed").
**What:** LIS's `HISTORY.CSV` froze on 2026-07-30 in every session ([[failures/assumptions_audit]] #181). The bill job
now fills from LIS's per-bill events, but it picks WHICH bills to fetch from `BILLS.CSV`, which refreshes nightly. In
session, an action posted at 2 pm reaches the bill card the next night, not the next 15-minute run. The calendar's
Tier-B refresh keys on a HISTORY.CSV hash that can no longer change (its 6-hour TTL still refetches).
**Worse than first written (measured 2026-12-28):** the calendar takes every bill action from this file and nothing else, and only counts what the file holds. The file has 0 rows after 2026-07-30, so from January 13 the
calendar would show meetings with no bill actions on them, and no alarm would ring. 594 actions since November 1 are missing from it now. **Fix built, waiting for the owner's yes:** the calendar adds the missing actions from the
`Bill_Events` tab the bill job already keeps, with no extra request to LIS, and rings when recent floor days have no bill action at all ([[testing/va_two_sources]]).
**Also needed before a finished session or a retired file:** the bill job stops loudly if the file is ever empty.
**Visible?** Yes, partly: `history_behind_lis` on Health catches anything `BILLS.CSV` has seen; same-day lag is not
counted. **Fix options (decide before Jan 13):** (a) during a meeting window, also fetch events for bills on that day's
dockets (the calendar knows them); (b) key the calendar's Tier B on `BILLS.CSV`'s `Last_actid`; (c) confirm with LIS
whether HISTORY.CSV is retired. **Linked from** [[state/current_status]].

## 23. LIS's per-bill events sometimes name a different committee than their own description (found 2026-12-19)
**Where:** `states/va_lis.fetch_bill_events` → `bill_tracker._derive_position` (last committee).
**What:** of 1,514 event rows with a committee refid, about 5 name a committee of the same chamber that their own
description does not ("Left in Courts of Justice" with S05 = Finance). Cross-chamber cases are caught structurally
([[failures/assumptions_audit]] #182); same-chamber ones can only be seen by reading the description, which may not
drive output. Today they can change a bill's "where it is" to the refid's committee.
**Visible?** No. **Fix options:** (a) an internal text cross-check that only COUNTS these on Health; (b) ask LIS which
field is right; (c) prefer the committee from HISTORY.CSV-era rows when an event's refid differs and the bill has no
referral event between them; (d) **best, found 2026-12-28:** the event's own `EventCode` names the committee and was right in every
case where the two differ ([[knowledge/lis_api_reference]]). It also settles SB102 and SB139 at once, with no second file and no reading of words. Measured on every action of all 538 bills: 5 wrong places on the site today, HB49, SB145 and SB468 among them ([[testing/va_two_sources]]). Needs the owner's yes. **Linked from** [[state/current_status]].

## 24. Alarms that could not switch themselves off, or could have gone quiet on a real problem (found 2026-12-28, rebuilt 2026-12-29)
**The owner's test, 2026-12-29:** "are we going to cover up a potentially important signal bc it's not most of the time or are we going to find a 100% solution". The first fix (2026-12-28) stopped stuck alarms by accepting what is
*usually* harmless, so a real failure of the same shape went quiet. For each, the case it would have hidden and what replaced it. Every "planted" failure is a test: `test_publish_breaker.py`, `test_session_gate.py`, `test_alarms_clear.py`,
`test_reconcile_votes.py`, `test_state_checks.py`, `test_pa_bill_tracker.py`.
1. **Bills missing from the source's list.** *Would have hidden:* a source that wrongly leaves out the same bills three times; they came off the site. *Now:* a published bill is never dropped inside its session. Its last row stays, the
   rest keeps updating, and Health stays red until the source lists it again. Nobody can tell a removal from a mistake in the feed, so the site doesn't decide.
2. **Columns after a shorter list.** *Would have hidden:* a column that broke by fewer cells than bills left. *Now:* bills no longer leave, so the allowance is gone, and so is "accept a shorter bill list after 3 publishes" in `shape_watch.py`.
3. **A site left on the old session.** *Would have hidden:* a new session never listed, listed but unreadable, or empty for good; only a job log said so. *Now:* each state's constitution gives the day its session convenes. From
   the day after, a site on the older session fails (`session_gate.due`), whatever the source says. All nine Pennsylvania sessions 2009-2025 had a first action by that day. Before it, "0 bills" counts as waiting only when the state's own file declares 0.
4. **A session wrongly named that has begun and holds bills.** Pennsylvania, California and New York have one regular session at a time by law, so a begun one is the current one. Virginia can have several (LIS opened special session 20262 on 2026-03-20,
   mid-session). *Now:* no other session replaces the regular one until its bills are finished (reconvened session + the governor's 30 days), and Health says the other is open and not shown.
5. **A vote mismatch open when its session ends.** *Would have hidden:* it was ended with a note. *Now:* each session has its own incident, which only a pass on that session closes.
6. **Pennsylvania's outside check** waited two days before calling the site stuck. *Now:* it fails once the bill job has looked on a later day than the new session's first action.
7. **A column the source stopped filling** keeps ringing, as before.
**Still can't do, and says so:** show two Virginia sessions at once; after the regular one is finished a special one still replaces it. A column already empty on a session's first day has nothing to be compared with.
**Linked from** [[state/current_status]].

## 25. Virginia's member pages lose 2027 once the 2028 session opens (found 2026-12-28)
**Where:** `legislators/va_job.closed_codes` and `legislators/va_history.closed_session`.
**What:** a finished session is read only if it is on the approved list in `lis_authorization.py`, which holds 2025 and 2026. When 2028 becomes the active session (about November 2027), 2027 is on neither side and silently disappears
from every member page. Adding it to the list is not enough: finished sessions are read from `HISTORY.CSV`, and 2027's copy is frozen at July 2026. **Fix plan:** the owner adds 2027 to the list, and finished sessions take
missing actions from the saved per-bill events, as the bill job does. **Those saved events don't outlive the session:** the bill job writes the `Bill_Events` tab for the active session only (`bill_events_fill.cache_rows`), so 2027's rows go the day 2028 opens. **Kept since 2026-12-28:** at a change of
session the job first copies them to a tab of their own (`Bill_Events_20271`), reads the copy back, and only then starts the new session's.
**Visible?** No. **Needed by:** November 2027. **Linked from** [[state/current_status]].

## 26. Members with no party are dropped from the member vote calls (found 2026-12-28)
Cause and general fix: [[failures/assumptions_audit]] #222. Not only Guzman: Hashmi, Morrissey, Brewer, Ronnie Campbell, Jay Jones and bare surnames too. **Still open, two steps:**
- **The calls on the site** come from the locked model with its old file, so they still leave Guzman out until the 2027 run goes live with `party_book.install()` ([[testing/first_vote]], last section). The 2027 run already
  takes a sitting member's party from Virginia itself, so its lists are not short; what it lacks is the past votes. Measured: keep the locked answer where there is one and use the fuller
  data only for who and what it cannot call.
- **The alarm waits for the owner's yes,** because it changes when alarms sound: a Health line at limit 0 on Pennsylvania and California (`members_party_missing`, `sponsor_party_unknown`), and Virginia's daily
  member job failing when a serving member has no party. The counts are already published and printed; all are 0 today (2026-12-28).

## 27. Counts of problems that reach nobody (found 2026-12-28)
**Where:** the numbers each bill job saves; the list is `UNSEEN` in `tools/unread_counts.py`.
**What:** 23 counts across Virginia (6), Pennsylvania (5) and California (12) say how many rows a job could not read or match, and no alarm and no Health line reads them. One, California's `calendar_floor_code_unknown`, is described in the code as a
Health check with a limit of 0, and is not one. **Today's values:** all 0 in Virginia's live numbers. In the saved samples of the other two, only California has any: 2 floor votes with no session listed and 1 sponsor with no party.
**Visible?** No. **Stopped from growing:** the tests of all three jobs refuse a new count nobody sees. **Fix plan:** one Health line per state, "Other rows the job could not read", with the names behind it; it changes Health, so it is a demo and
the owner's yes first. **Linked from** [[state/current_status]].

## 31. A link to a bill does not say which session it means (found 2026-12-29)
**Where:** `web/src/state/routes.ts`: `/bills/HB17` and `/war-room/HB17` carry the number only. **What:** after a two-year session changes, a link someone saved or sent opens a different bill with the same number, and nothing says so. California's
links changed meaning on 2026-12-14; Pennsylvania's do about 2027-01-05. The War Room also does not say when stars belong to an earlier session or match no bill in the list (they are kept, [[failures/bugs/2026-12-29-stars-without-a-session]]).
**Fix plan:** old stars and links open the right bill from a saved copy of last session, before January 5. No message on the page: the owner, 2026-12-29, "how about it doesnt break in the first place". **Visible?** No.

## 31. Virginia's hearing file is thrown away on every read (found 2026-12-30)

**Where:** `calendar_worker.safe_fetch_csv`, called for `DOCKET.CSV` by `bill_tracker.py` and `calendar_worker.py`. **What:** the download keeps a file only if it holds one of three words (`BillNumber`, `HistoryDate`, `Committee`). The real file opens `Com_no, Doc_date, Doc_no, Bill_no` and holds none, so 0 of the 2,525 rows of the 2026 file get through, and all of them do with the file's own words. Every bill then says it has no hearing. The calendar also looks for a column named like "comm", which the file lacks. **Severity:** `CRITICAL` from January 13. **Visible?** No.
**Fix plan:** the bill job's half is built and tested, for January 7, with three alarms ([[state/fixes_waiting]]). The calendar's half changes its rows, so it is measured on the 2026 session first.
**Also:** the file covers the Senate only (0 House rows of 4,550 in 2025 and 2026), so the War Room would put every House bill under "No hearing yet". Built: the bill job takes House hearings from the calendar, once House agendas are read (#29). **Linked from** [[state/current_status]].

## How this page is kept current

- Every new silent-fallback discovered: add here with location + fix plan + severity.
- Every fix that lands: **do not delete the entry**. Mark it `status: resolved-in-<PR#>`, move it whole to [[state/resolved_anti_patterns]] and keep its number, because code comments and other pages point to it. This page's value is partly the ledger of debt paid down.
- Link every entry to: the commit that introduced it (if known), the commit that fixes it (when landed), and the [[log]] entry for the fix PR.
