---
tags: [architecture, health, trust, multi-state, forward-looking]
updated: 2026-12-19
status: active
open_loop: Learned rules are calibrated on synthetic history only. Read every state's Shape_History after VA's first two in-session weeks (from 2027-01-13) and count false alarms. Each one is a calibration bug (pre-push #14), not noise.
answers: how do we notice when a state's data changes shape
---

# Shape watch: catching breakage nobody has named yet

> Owner, 2026-12-19: *"what happened to my problem of us continually having issues with the data and health and the
> fact that it's all retrospective and we need a way to ensure health into the future without knowing what exactly
> will break."*

## The problem, measured
Every check on the Health page before this one tests a failure we already had. Each of those failures was found
after it shipped, by a person: the docket column (#152), the outcome the site did not know (#161), the session read
backwards (#163), a feed read as empty (#147). That is what "retrospective" means here. Adding one more named check
after each incident does not end it: the next break is a shape nobody has named.

## The idea
Stop describing failures. Describe health, and fail when the data stops looking like itself. The check learns each
state's own normal from that state's own history, so it needs no per-state table and works unchanged for a 50th state
(Standards #6 and #8).

`tools/verification/shape_watch.py` runs inside every state's existing trust-surface guard, VA's included, every 6
hours. It reads the published bill tab, builds a small profile, compares it with the state's history in the
`Shape_History` tab of its own sheet, and writes one Guard_Status row, `check:shape`. A failing row opens an incident
in that state's ledger like any other check. Backend only. It never writes to the bill tab, and the site already
draws Guard_Status rows generically, so no front-end code changed.

## The rules
| Kind | Rule | Fails? |
|---|---|---|
| Invariant | every row has a bill number, and no number repeats | yes |
| Invariant | every JSON cell parses | yes |
| Invariant | every column the last **healthy** run saw is still there | yes, until the same column set is seen 3 runs in a row; then it is noted and becomes the baseline |
| Invariant | the session never goes below the highest session of any healthy run | yes, with no un-stick |
| Invariant | every Outcome, Chamber and floor value is one the site can show. The allowed lists are read at run time from the site's own `web/src/data/types.ts`, not copied. The values are recorded in their own `site_vals` field (up to 50 distinct, any more counted), apart from the INFO vocab, so no vocab cap can hide one | yes |
| Invariant | no blank Outcome or Chamber (the site would show "In progress", or guess a chamber) | yes |
| Invariant | the yes/no flag holds only yes or no | yes |
| Never shrink | fewer rows than this session's high mark | yes, until the same lower count is **published** 3 times, or the publish breaker accepted the very bills as gone (`publish_removed`); then it is noted and becomes the new high mark. Each column may then fall by as many cells as bills left, no more |
| Learned | a column that had values in ≥3 publishes this session is now empty in every row | yes, and it keeps failing while the column stays empty |
| Learned | a column's filled count falls >5% and ≥5 cells below its high in the last 8 publishes where it did not fail | yes, after 8 publishes this session; earlier it only reports "would flag". It keeps failing until the column recovers: a failed publish never becomes the reference |
| Learned | the same fall in a column that has fallen before this session (without being flagged) | no, noted as "watched" |
| Learned | a value never seen before in a short-list column | no, noted (a session's first "signed" is news, not a bug) |

**Why "publishes" and not "runs".** The guard runs 4 times a day; the bill job may publish once. Repeated reads of
one publish (same "Data As Of" stamp) count as one observation. Otherwise three guard runs could un-stick a
truncated publish within a day.

**Why the baseline is the last healthy run.** Every run's profile is saved, failing ones included (marked `bad`).
Comparing against the previous run would pass the second run of the same break: a column gone, or a session gone
backwards, would fail once and then go quiet. So the column and session checks compare against healthy runs only.
To reset after a genuine, deliberate change the un-stick does not cover, delete that tab's rows from Shape_History.
(PR #313 review, Codex P1.)

**Why the flags.** A failing column is recorded in the saved profile. Without that, the healthy-to-broken step would
be learned next run as "this column falls sometimes", and a real break would excuse itself after one publish. A
mutation test proves the flags are load-bearing.

**Columns that empty by nature.** A JSON column whose cells hold dates on or after the publish date lists things
still to come (meetings). They pass, so that column's falls are never failures. This is detected from the data, not
from a list of column names.

## Measured before building (2026-12-19)
- **Live tabs, as published:** VA 509 rows (session 20271), PA 5,290 (2025_0), CA 295 (20272028). All three pass
  every invariant today. Each profile is about 1.4–1.6 KB, against a 40 KB cap per cell. NY was not measured here: its
  sheet id is a secret, so it is read only inside its own guard run. NY has no site, and it publishes
  `unknown_structural` as most bills' outcome. For a state with no site (`STATE_SURFACES["NY"]["site"] = False`), the
  site-vocabulary rules are reported as notes rather than failures. That list of values is exactly what NY's site
  would have to map first.
- **What profiling showed:**
  - PA and CA publish `Patron ID` empty for every bill.
  - CA's `Last Action` column holds dates, not action text.
  - 3% of CA titles are blank.

  These are parity gaps, not breakages, and go to [[ideas/state_baseline_parity]].
- **Every bill-job cycle in Metrics_History since November:** VA 89 cycles, PA 90, CA 20. Exactly one in-session row
  drop: VA 2026-12-10, 3,645 → 3,512 for one day. That was the session-backwards bug (#163): 20261 → 20251. The
  session rule fails it the same day. The other drops (VA 3,645 → 501, CA 5,040 → 140) are session rollovers, where
  learning restarts by design.

## Back-test: past incidents replayed
Each past incident that changed published bill data is replayed as a case in `test_shape_watch.py`. 54 checks pass.
Each rule was also deliberately broken (5 mutations) and the tests caught every one.

| Incident | Shape | Caught? |
|---|---|---|
| #147 new feeds read as EMPTY | a column empties | ✅ |
| #155 rows leaked into "No chamber" | blank Chamber | ✅ |
| #161 / #154 an outcome the site did not know | unknown enum value | ✅ (#154 only where the value is unknown to the site) |
| #163 session read backwards | session decreases | ✅ |
| #171 a failed read written as empty | no rows / shrink | ✅ |
| #152 the docket was never read | the column never had values | ❌ a regression detector cannot see a feature that never worked; the outside checks compare with the source |
| #162 a chapter number read as "signed" | a wrong but valid value | ❌ needs the source; the accuracy check covers it |
| #164 a new session's export missing whole tables | empty at session start | ❌ learning restarts each session |
| #178 PA's roster emptied by the next session's feed | a watched tab with no rows | ✅ (the roster tab is watched since the same day) |

**So: 6 of 9 past classes caught, 3 not, each for a stated reason.** Those 3 belong to the outside checks, which
compare the sheet with the source. Shape watch catches regressions. The outside checks catch values that are wrong
but plausible. The two layers cover different classes.

## Other tabs the site reads
The same check watches each state's `Committee_Roster` (PA, CA; VA since 2026-12-19) and, since 2026-12-19, every
state's `Legislators` tab (VA's two through `VA_WATCH_TABS`; the legislator page's header and the directory read it). Neither carries a session
column, so the never-shrink rule does not apply to them (a directory loses departed members by design). Each tab gets its own Guard_Status row
(`check:shape:<tab>`) and its own history rows (`Tab` column), with no site-vocabulary rules, and its first column may
repeat. This was added the same day for a reason. Measuring for this page turned up a live break: PA's roster had
been empty since 2026-12-02, and its status said "ok" ([[failures/assumptions_audit]] #178). The bill tab alone would
never have shown it.

## Joins between tabs (2026-12-19)
A tab can look exactly like itself and still be broken *against another tab*. The site joins its tabs: a sponsor's
member id opens a Legislators row, a bill's Last Committee opens a Committee_Roster committee. If one side changes
how it writes an id, every row still has a value, every column is still full, and the link silently goes nowhere.
That is the padding class, which shipped four times before anyone saw it ([[failures/assumptions_audit]] #114, #119,
#127, #132: "H0285" written, "H285" looked up).

So the bill tab's profile carries a `joins` block, one entry per join in `JOINS` (the same list for every state,
because the tabs are shared formats): how many ids the bill tab points with, and how many resolve. It is saved in
Shape_History with the rest of the profile, so it learns from the same history.
- **Collapse (fails at once, no learning needed):** a join that resolved 90%+ in each of the last 3 publishes and now
  resolves under 50%. An id-format change takes a join to about 0% in one publish.
- **Rise (learned):** the unresolved share is more than 5 points above the best of the last 8 publishes, and at least
  5 more ids. A join that has risen before this session (and was not itself a failure) is reported, not failed.
- **Both rules' baselines skip publishes where the join failed** (Codex on #319). Without that, a broken join
  failed once and then passed on the next publish, because the failed publish had become one of the "last 3".
- A join is judged only when both its column and its target tab exist. A new tab is learned from its first run, never
  failed. The failure message names up to 5 ids that do not resolve; they are not saved.

Measured on the live tabs when it was built:

| state | sponsor → Legislators | co-sponsor → Legislators | committee → Committee_Roster |
|---|---|---|---|
| VA | 509 of 509 | 880 of 880 | 443 of 443 |
| PA | 5,285 of 5,285 | 66,055 of 66,055 | 0 of 5,207 (the roster feed is empty between sessions; that is its baseline, so it cannot fail) |
| CA | 303 of 303 | 174 of 174 | 1 of 1 |

## What it does not do
- It does not block a write. It detects within one guard run (≤6 h); it does not prevent. The prevention half is the
  publish breaker ([[architecture/publish_breaker]]), which stops a shrinking bill-tab write before it lands.
- It does not judge whether a value is true. That is the accuracy check's job.

## Files
- `tools/verification/shape_watch.py`: pure profile and judge, plus one I/O function.
- `tools/verification/trust_surface_guard.py` → `check_shape()`: runs it for VA (no `--state`) and each `--state`.
- `test_shape_watch.py` (golden_tests.yml). Also runs when `web/src/data/types.ts` changes, since the check reads the
  site's enums from it.
