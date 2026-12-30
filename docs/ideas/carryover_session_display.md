---
tags: [ideas, va, session-rollover, display]
updated: 2026-12-20
status: active
answers: what happens to bills carried into the next session | what does carried over mean
---

# Carried-over bills in a new session

**Owner question, 2026-12-17:** "we are now in 2027 session … but our database is full of carryovers and stuff
that's technically still in committee … won't LIS wipe all of this once prefile is done? … the timeline being
flooded with them."

## Measured (live VA `Bill_Tracker`, written 2026-12-16 19:46 UTC)
- **501 bills** in session 20271: **443 carried over** from 2026 (88%) and **58 new** 2027 prefiles.
- Every carried bill ends on a 2026 action such as "Continued to next session in Rules". Their last actions run
  Jan–Mar 2026, so none has a 2027 action yet.
- **LIS's own status field says "Failed" on all 443**, while its structural `Carried_over` flag is true. We already
  trust the flag (outcome = carried over), so `outcome_keyword_mismatch_rate` reads 1.0. Two LIS fields disagree,
  and the bill card shows our label, not LIS's "Failed".
- The 2027 numbers continue after 2026's (HB1532+, SB837+), so a carried bill keeps its number. LIS has moved
  these bills into the 2027 list; it has not wiped them.
- **Class is blank on all 443.** The class call (`LegislationSearch` by session code, `bill_tracker.py` ~756) returns
  only bills introduced in 2027, so 58 of 501 are classified. It fails open by design (one ungrouped list) and
  prints the count to the log, but no Health counter shows the partial coverage → [[state/open_anti_patterns]].

## Will they be wiped? No — but they are almost certainly dead (sourced from our own research)
LIS keeps them in the 2027 list, so nothing is wiped. But [[testing/continuance]] measured what happens to them:
- **25 of 1,346** bills continued by a committee in 2018–2026 ever moved again (1.9%). All 25 were reconsidered
  within **12 days**, while the committee was still sitting. None came back after the session ended.
- **0 of 333** bills continued out of 2024 had any action in the 2025 session, and LIS wrote `Left in <committee>`
  on all 333 on 18–19 Nov 2024.
- A forward test is frozen for this cycle: 430 bills continued out of 2026, prediction "at most ~1% get any committee
  action in 2027" (`tools/calibration/frozen/continued_2026_to_2027.json`), to be scored once 2027 convenes.

So **LIS's "Failed" status on all 443 is closer to the truth than our "Carried over" chip**, which reads as alive.

**Update 2026-12-19 — the epitaph IS there; our source was frozen.** LIS's per-bill events (and `BILLS.CSV`) show
**"Left in Committee <name>" on 11/17/2026 for all 443** (e.g. HB9 "Left in Committee Rules", event code H2094,
`Status: Failed`). We never saw it because LIS's `HISTORY.CSV` stopped updating on 2026-07-30
([[failures/assumptions_audit]] #181). Once the bill job's event fill catches up (about 4 runs), every carried bill's
own history ends in "Left in Committee", which makes option D's label true on the bill card's own timeline, not
only in the status field. Same pattern as 2024 → 2025 (333 of 333 "Left in" on 18–19 Nov).

## The problem
On every 2027 view (the Today pipeline, Search, counts), 443 bills from last year sit "in committee" beside
58 new ones. A volunteer can't tell what is new this session.

## Options (design proposal protocol: competing options, the rule that kills each)
- **A — RECOMMENDED. Split by where the bill started; never hide.** Views count 2027 bills by default. Carried bills
  sit in their own collapsed group, "Carried over from 2026 · 443", with one derived line (amber, our count):
  "last cycle 0 of 333 moved again". A carried bill rejoins the normal flow on its first 2027 action (structural:
  an action dated inside the 2027 session). The bill card shows LIS's own words ("Continued to next session in
  Rules") and the same derived line, so a volunteer knows the number is likely spent and the idea needs refiling.
- **B — Hide carried bills until they move.** Killed: no hidden rows on the lobbyist surface (Standard #3), and the
  rare one that does move (1.9% historically) must already be on screen when it does.
- **C — Leave as is, add a label.** Killed: 88% of the list stays noise; the label doesn't fix the counts.

### Owner reaction (2026-12-17) and the revised recommendation
> "your saying lis has them as failed, which means they aren't in committee or continued, they are failed right? i would
> go with option A if they were still considered alive"

Right. Two LIS fields describe one bill: `Carried_over` says **how** it left 2026, `Status = Failed` says **what it is
now**. Our outcome logic lets the first win, which is why the site says "carried over" (alive-sounding) about bills LIS
calls failed, and our own history agrees with LIS (0 of 333 moved last cycle). So option A is the wrong frame.

- **D — RECOMMENDED. In the session a bill was carried INTO, LIS's status wins:** the outcome is *dead*, labelled
  "Failed · carried over from 2026". It counts with the other ended bills, not as in committee. If LIS ever logs a 2027
  action on one (the ~1–2% case), the next run reads LIS's new status and it shows live again with no code change.
  Structural only: LIS's own `Carried_over` flag (a prefile for the new session never has it) plus its `Failed`
  status. The "from 2026" in the label is the session of the bill's first history action. A date window ("first
  action before the session start") is NOT the test: prefiles also land before the start. No text matching. Needs a
  `WORKER_OUTPUT_LOGIC_VERSION` bump, because outcome values change.

### Owner decision (2026-12-19): YES to D, with a condition
> "yes but this is kind of a va specific solution and given how many bugs we already have had we need to be concious of
> this potnetial problem in other states it may operate differently etc and that goes for a lot of different things and
> we should be consitently documenting and aware of them all since we use the base universally thats something that
> needs to be tuned state by state"

So D ships on the shared rule below, but it is switched on for a state only once that state's source has been checked
for the same facts (does it flag carried-over bills? does it mark them failed? does it log a "left in committee"
action, and when?). The answers live in ONE shared register of what the shared code assumes about each state's source,
with each state's answer, its evidence, and the Health check that catches it drifting (same idea as
`docs/ny/failures/assumptions_register.md`, but one page for every state). The HISTORY.CSV freeze (audit #181) is the
first row: "the history feed is live" was assumed for every state and checked for none.

**Scale check:** "carried over" is a per-state setting that already exists (`pipelineMap.parkedOutcomes`, VA
`carried_over`; PA none). Option D keys on that setting plus the source's own carried-over and failed flags, so it
works in any state with carryover and is a no-op elsewhere. One shared rule, no per-state copy.

Linked from [[state/current_status#READY]].

## Built (2026-12-20)
Measured first on LIS's `BILLS.CSV`: all 443 carried bills flag **Carried_over=Y and Failed=Y** in both the 2026 and the
2027 file; no carried bill is flagged one way in one file and the other way in the other. So the rule needs no session test
and no date window: **when LIS sets both flags, Failed wins** (`bill_tracker._carried_then_failed`). A carried bill
still alive between sessions flags Carried_over only and keeps "Carried over".
- Outcome `dead`; Outcome Origin `structural_flag_carried` (still LIS's flags, counted as verified). The site reads
  that column and the chip says **"Dead · carried over from last session"** (member pages: "dead · carried over").
  "From last session" rather than a year: the bill's introduction date (e.g. HB9: 12/19/2025) is not its session,
  and naming the year would add an assumption.
- Health: `outcome_carried_failed` in the bill tab's payload. The status-vs-flags mismatch rate should drop from
  1.0 toward 0 on the next run, because LIS's status string already says Failed.
- Other states: PA and CA write their own outcomes and have no carried-over flag (`parkedOutcomes` is empty), so
  nothing changes there. The assumption is recorded on `VA.bills` in [[architecture/state_source_register]].
