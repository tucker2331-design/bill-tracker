---
tags: [knowledge, session, rollover, multi-state, watch]
updated: 2026-12-30
status: active
answers: what happens when a new session begins | when does each state's 2027 session start | what to check in January | what could break when the 2027 sessions open | what happens on January 5 | when does Virginia start | when does Pennsylvania or New York start
---

# Session rollovers, Dec 2026 – Jan 2027: what each state's job does, and what to watch

## Ranked: what could go wrong next (2026-12-28)
Ordered by harm times likelihood. Updated 2026-12-29. Release dates: [[state/current_status]].

| # | What a visitor would see | Likely? | By | Where |
|---|---|---|---|---|
| 1 | **Virginia:** meetings with no bill actions, and no alarm | certain unless LIS repairs its file. **Fix goes live on or after Dec 31** | Jan 13 | [[state/open_anti_patterns]] #22 |
| 2 | **Pennsylvania:** an empty bill list, if the state names the 2027 session before it has bills | **fixed 2026-12-29** (PR 411): the old list stays until the new one has bills | Jan 5 | #24 |
| 3 | **Virginia:** five bills shown in the wrong committee; more after each "Left in" day | happening now. **Fix follows the calendar one** | Jan 13 | #23 |
| 4 | **Pennsylvania:** bills sit in committees whose member lists are still empty, until each chamber names its members | certain for some days or weeks | Jan 5 | [[architecture/state_health]] |
| 5 | **Virginia:** the 2027 crossover day not marked on the calendar | certain until the date is published | mid-February | [[state/current_status]] READY 6 |
| 6 | **Virginia:** 2027 missing from member pages | certain | Nov 2027 | #25; 2027's actions are kept from now on |
| 7 | **Pennsylvania:** last session's members left on committees, because the saved list doesn't say which session it is from | fixed 2026-12-28 for Pennsylvania and California | Jan 2029 | [[failures/assumptions_audit]] #223 |
| 8 | **Virginia:** last session's summaries or committee members under a new session's bills | fixed 2026-12-28 | Dec 2027 | [[failures/assumptions_audit]] #224 |

California already changed sessions on December 7 and holds real 2027-28 data. New York changes over by itself on January 1, once its 2027 list has a bill. Every test runs on five later dates, up to two years ahead, each time code changes (`tools/future_dates.py`).

## Is the finished session kept? (2026-12-29)
Yes, from now on, in every state: each bill job saves and checks it first, and the new session waits if that fails ([[architecture/session_archive]]). **After Jan 5** run `ALL · Archive · Update` with `check`: the archive should hold a "PA 2025_0" copy of every tab. New York's 2025 can be replaced from Jan 1, so its copy is made first.

**Saved on 2026-12-29, every cell matching:** Pennsylvania 2025_0, all 8 tabs (5,290 bills, 4,737 calendar rows; its committee members were already gone, emptied since Dec 2), and New York 2025 (25,560 bills). `check` then read all 10 back.

**Google's old versions, looked at the same day:** California's go back to its sheet of 2026-11-30, whole (5,040 bills, 25,171 calendar rows, 580 committee seats), saved that day with `recover`, every cell matching. Virginia's only go back to Dec 24 and Pennsylvania's to Dec 27, so Virginia's 2026 bill list has to be built again from the state's data (`tools/session_archive/rebuild_va.py`).

**Virginia's 2026 list, built again and saved 2026-12-30:** 3,645 bills, every cell matching, in the archive and as `Bill_Tracker 20261` in Virginia's own sheet. Read back the way the site reads it and compared with the state's `BILLS.CSV`: outcome and last action agree on all 3,645. The class is unknown on 8 resolutions, HR2002 to HR2009, which LIS's search doesn't list. HR2001 is in `BILLS.CSV` but not in LIS's bill list, so it is not in ours either. `check` then read all 18 saved tabs back, none different.

**Pennsylvania's 2025-26 committee members** are not in the archive, but the state's own feeds of 2026-11-01 are in `tools/historical_cache/pa/2025_0/` (250 members, 54 committees); `states/pa_roster.py` reads them, as `test_pa_roster.py` shows.

**California's 2025-26 can be rebuilt.** The state still publishes `pubinfo_2025.zip` (1.2 GB, last changed 2026-11-29). Read with our own California reader on 2026-12-29 it gave 5,040 bills of the 5,040 it declares (1,830 signed, 243 vetoed), no row with a wrong field count, and 25,171 calendar rows. Not needed: the copy above came from Google's old version. Committee members came from another source and are not in that file.

## The plan, as first checked
Checked 2026-11-20 (owner priority: session-critical bill tracking first). Dates follow each state's constitutional
rule [asserted: CA Art. IV §3(a) — sine die Nov 30 of even years, convenes the first Monday in December; PA Art. II
§4 — convenes the first Tuesday of January; VA Art. IV §6 — the second Wednesday of January; NY — the first
Wednesday after the first Monday of January]. Verify against each legislature's own calendar before relying on a day.

| state | old session ends | new session starts | how our job finds the session | at the edge |
|---|---|---|---|---|
| **CA** | Nov 30, 2026 | **Dec 7, 2026** (2027-28) | newest `SESSION_YEAR` in the daily pubinfo export (`ca_adapter.current_session`, 2026-11-20). Every export measured holds ONE session (2019/21/23/25 files) | an export with no regular-session bill **stops plainly** ("between sessions… the last published data stands"); nothing is written, so the site keeps 2025-26's final state until the new bills appear |
| **PA** | Nov 30, 2026 | **Jan 5, 2027** (2027_0) | newest REGULAR export listed on the data page (`pa_adapter.current_regular_session`) | since 2026-12-29 a listed 2027_0 export with 0 bills is waited out: the old list stays and Health says so. From the day after the session convenes, a site still on the old session turns red ([[state/open_anti_patterns]] #24). Co-sponsorship memos for 2027-28 circulate in December |
| **NY** | — | Jan 6, 2027 | its own brain: [[ny/state/current_status]] | — |
| **VA** | (2026 sessions done) | **Jan 13, 2027** (20271) | the LIS Session API's active session; a NEW session is probe-verified once (`calendar_worker.session_follow_gate`, cached in `Sheet1!S2`) | LIS authorizes "session data from 2025 onward" (re-read 2026-08-01, [[knowledge/lis_api_authorization]]), so 20271 is in scope. The finished session is archived before the overwrite, with a capacity check first ([[architecture/session_archive]]) |

## What actually happened (checked 2026-12-14)
- **CA (Dec 2 → now): the job fails, the site holds Nov 30's data.** The daily export after sine die has no
  `COMMITTEE_HEARING_TBL.dat`; the build fails closed on the missing table before the "no regular-session bills"
  stop can run. Not foreseen on 2026-11-20: every export measured then held a full session's tables.
- **VA (Dec 9 and Dec 11): the worker switched sessions twice, 20261 → 20251 → 20261**, because it took the first
  session the LIS API flagged active/default and that answer changed. Each switch archived Sheet1 and emptied the
  LegEvent cache. The 2027 rollover on Jan 13 goes through the same code: fixed before then ([[log]] 2026-12-14).
- **PA, NY:** PA unaffected (its session starts Jan 5). NY's failure since Dec 2 is an OpenLeg HTTP 400, not a
  rollover ([[ny/log]]).
- **Fixed 2026-12-14** ([[failures/assumptions_audit]] #163–#165): VA picks the NEWEST flagged session and never moves
  below `Sheet1!V1` (a backwards answer is held + CRITICAL; the rollover block refuses it as a backstop); CA accepts a
  missing hearing file only while the agenda lists no meeting (the 2027-28 export builds: 140 bills); NY moved to
  summaries + per-bill detail. **What the VA fix does on Jan 13:** when LIS flags 20271 (or flags it as default
  before then, during prefiling), the worker follows it, newest wins, and archives `Session_20261` from Sheet1 —
  replacing the Dec 9 snapshot with the re-derived 20261 sheet, so the LegEvent cache should be refilled by then
  (500 bills/cycle; ~3,100 queued on Dec 13).

## What actually happened — VA rolled over on Dec 15, not Jan 13
LIS flagged **20271** active/default by Dec 15 (flags: 20271, 20262, 20261). Both workers followed it as designed
(newest wins, probe-verified once): the bill job at 19:45 UTC wrote **501 bills** — 443 bills continued from 2026,
carrying their 2026 history (115 had crossed over), and 58 new prefiles with no history (their outcome is the keyword
fallback; WARN "unverified outcomes 12 → 58"). The calendar at 23:02 UTC archived `Session_20261` (38,123 rows,
verified) and now publishes 0 meetings; 20271's `DOCKET.CSV` is 404 until committees meet (reported, not fatal).
**The early date skipped the plan's precondition:** the re-archive was meant to follow the LegEvent refill (~Dec 20),
so `Session_20261` now holds the mid-refill sheet (5,419 unconfirmed rows) instead of the Dec 9 copy (5) —
[[state/open_anti_patterns]] #19 (recovery: Sheets version history). Lesson: a precondition that lives only in a
doc ("before then") is not enforced; a source can move the date.

## What to look at, on the day
- **All, from 2026-12-26:** three alarms now follow the source's own calendar ([[failures/assumptions_audit]] #204, #205,
  #207). Check that `Sheet1!S1` turns from PREFILING to ACTIVE on Jan 13, that the Monday missing-meetings check
  (first one in session: Jan 18) counts more than 0 meetings, and that Pennsylvania's committee tab fills when each
  chamber names its committees. If one chamber names them first, the other's bills will show no members until it does.
- **CA, Dec 1–8:** the CA job's run log either stops with "no regular-session bills" (expected until bills exist) or
  shows `session_display` "2027-2028 Regular Session". If two `SESSION_YEAR` values ever appear in one file, the newer
  wins; that has never been observed, so note it here.
- **PA, Jan 5–7:** the PA site's trust line should read the 2027-28 session once its list has a bill, and Health turns red if it is still on the old one on Jan 6. The bill count starts small. War Room
  positions are keyed by session, so 2025-26 stances stay with that session (PA bills die at session end).
- **VA, Jan 13–14:** the probe's one-time FYI ("following 20271"); `Session_<code>` archive tab written; the
  `20261 → 20262` lesson applies — young-session counts are small, ratios are what to judge
  ([[architecture/incident_counter]] "a chronic alert").
- **All states:** the tick gate ([[knowledge/lis_api_safety]]) keeps working across the rollover. A young session
  usually has few meetings, so the cadence stays slow until the calendar fills.
