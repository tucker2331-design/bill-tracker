---
tags: [design, audit, consistency, web]
updated: 2026-12-21
status: active
open_loop: All approved findings built (PRs 336, 341, 342); #10 on hold (the War Room list may be redesigned).
answers: what is inconsistent across the site
---

# UI standardization audit (2026-12-20)

Owner ask (2026-12-20): "a ui standardization audit using principles of design etc to identify what to change dont do
it yet but things like the war room and bill card thing i pointed out identifty all the ones you think we should fix
for best design and then demo the fixes." This also brings back the Search ↔ War Room consistency conversation
([[state/current_status]] "BRING BACK").

**Demo (before screenshot beside a working mock of the fix, site tokens):** https://claude.ai/artifact/H93hQrJMZ36BTL1HhJACvn

**Yardstick:** the approved legislator page v6 (`web/approved_designs/legislator_page/`). Where another page disagrees
with v6, the fix moves that page, never v6. Governing rule: [[design/owner_design_voice]] §5, "one form, one meaning,
one place".

| # | Finding (measured on the local VA build, live sheet data) | Fix | Principle / prior art | Priority |
|---|---|---|---|---|
| 1 | The two bill views (Search pop-up `BillCard.tsx`; War Room page `WarRoomBill.tsx`) draw their SHARED parts differently: status as a label row vs a heading, patron third vs first, carried-over tag above vs below, star left vs right, summary top vs bottom, "View on LIS" vs "Bill and history on LIS", raw 11/17/2026 dates | Both keep their own content (Search = the bill as on LIS, with history; War Room = members, position, contacts). Both open with the same header (star, number, title, status line) and the same facts block (patron, co-patrons, latest vote, next meeting, summary, LIS link) | Owner 2026-12-20: "visual design language consistency … not mushing everything into the same concept" ([[design/owner_design_voice]]). First draft proposed merging the views; withdrawn | **Approved 2026-12-20** ("Approve all of them") |
| 2 | Three list cards: Search (`BillBox`), War Room list, legislator "Newest bills" — the shared start (number, name form, order, truncation) differs | The same three-line start everywhere: number · patron + party, state right; title; one grey "where · when" line. Each page keeps its own rows below (War Room: member calls, position) | Compact layout ([[design/object_page_patterns]] §2.1); owner 2026-12-20 (language, not content) | **Approved 2026-12-20** |
| 3 | Grey capitals mean "section" on Today/Health and "label" on v6 | Three levels: page title 30, section 21 sentence case, label 12 caps | Type hierarchy ([[design/information_display]] §5) | **Approved 2026-12-20** |
| 4 | Boxes around everything; War Room page = 5 boxes, 3 with one line | Space + hairlines; one panel per page (its picture) | Data-ink; PL-3; v6 note | **Approved 2026-12-20** ("Approve all of them") |
| 5 | Widths ≈700 (bill page), ≈760 (legislator list), 1,130 (Today/Search), full (v6) | **APPROVED 2026-12-20:** every page takes the Today/Search frame (`.main` max-width 1,180 px with side padding, ≈1,130 px of content): "Jump all the way to the full width … Do that the same for all of them … No questions there." Detail pages 7:5 columns | Grid | Approved |
| 6 | Back = "‹ War Room" / "‹ Back" / "×" | "‹ <page you came from>" | Apple HIG back title | **Approved 2026-12-20** |
| 7 | 13 date-format lines in 11 files; 7 follow viewer locale, 6 force en-US; history prints raw "11/17/2026" | Three forms from one function: "Nov 17, 2026"; "Sun, Dec 20"; "16 hr ago" | One form per kind | **Approved 2026-12-20** |
| 8 | "HB1515" vs v6 "HB 1485"; patron as surname / legal name / name + party; party in a far column; "9 carried" beside amber "Carried over" | One per-state bill-number function (state config declares its form); "First Last D" in lists; "9 bills" | owner_design_voice §5 | **Approved 2026-12-20** |
| 9 | Empty said 7 ways; failures boxed like content | Three cases: nothing (say what), not loaded yet (+ (i) source), couldn't load (+ Try again) | Honest absent ([[design/information_display]] §5e); answers the open empty-state question | **Approved 2026-12-20** |
| 10 | War Room list repeats "can't call · no member calls…" and "contacts on the bill page" on every card on screen | Say it once above the list when it holds for every bill; drop the contacts line | Tufte redundancy | **On hold 2026-12-20** ("ten is good … we may end up redesigning this whole view") |
| 11 | Sort drawn as filter pills; two pager styles; filter pills have no counts | Segmented for one-of; pills with counts for filters (PL-2, unbuilt); one text pager | Shape = function; Hearst facets | **Approved 2026-12-20** ("Approve all of them") |
| 12 | Sources: v6 (i)+foot line; War Room foot only; Search/Today/Calendar none | v6 pattern everywhere | P20 / every number sourced | **Approved 2026-12-20** ("Approve all of them"). Phones: no (i) buttons; all source detail in one drop-down at the bottom (owner: "Remove the eyes entirely … just leave it all in the drop down"). Desktop: the v6 pattern, (i) beside each section label + the source line at the foot |
| 13 | (Owner-raised 2026-12-20, from #11.) The site-wide **Tracking / Full GA** switch already governs Today, Calendar, Search and War Room (`App.tsx` `ScopeSwitch`, `useScope`), but it sits beside the site name, far from the tabs; the owner did not know it existed and took the War Room's five-option bar (All / Involved / Supporting / Watching / Opposing — the team-position filter) for it. It also shows on Health, Team and legislator pages, where it changes nothing, and its "Full GA" label is a Virginia word hard-coded for every state (12 places in `web/src`) | Keep ONE switch (no per-page copies); move it to the right end of the tab row, drawn as a segmented control so it does not read as a tab; show it only on the four tabs it changes; word it "Tracking / All" (owner 2026-12-20: "change full GA to all"; the War Room position filter keeps its own "All" — owner: "all is fine"). The position filter stays a War Room page control | Jobs: a feature nobody finds does not exist; HIG: always show the current scope, controls and content stay distinct, options on the screen they affect; shape = function (#11); Standard #6 | Rename **approved and built 2026-12-20**. Placement **declined 2026-12-20**: the switch stays beside the site name (owner: "Leave it where it is next to VA bill tracker. It makes sense there. It does not make sense in line with the other five.") |

**Checked and NOT a finding:** the red "Calendar unknown" in the header follows P25a (unverified is red) — and in the
local build it came from the missing calendar mock. Calendar tab not reviewed (its local mock failed). Health gauges
follow their own approved design (PL-8).

**Scale check (Standard #6):** finding 8's bill-number form is a per-state config value, not a site constant (PA writes
"HB 1977"; other states write no space). Every other fix is state-neutral.

See also [[design/information_display]], [[design/owner_design_voice]], [[log]].


## Execution status — date vocabulary (#7), PR #336

The shared `data/dates.ts` now supplies the three approved forms (`Nov 17, 2026`, `Sun, Dec 20`, `16 hr ago`) to bill history/votes, Search popup, War Room, calendar labels, Today, timeline drill headings, Health, team/position/contact dates and the trust header. Calendar's week range combines the same weekday form. Source calendar days are preserved; explicit-offset timestamps use the legislature's configured timezone. VA/PA use New York; CA uses Los Angeles. Today/week lookup keys in Calendar, its sliver, War Room, bill next-meeting lookup and timeline are state-clock based. User-entered contact dates remain calendar dates.

17 regression cases run under Honolulu and Tokyo viewer timezones; Python/SPA timezone parity is checked for every registered state. Approved legislator markup/script remain untouched inside their shadow root. Other findings remain queued; this entry does not mark the entire standardization program complete. The hosted demo was inaccessible to this tool, so implementation uses the explicit owner-approved forms recorded in the table above.

## Execution status — back links (#6) and bill numbers / list names (#8), 2026-12-21

- **#6:** one `BackLink` (`components/common.tsx`) reads "‹ <page you came from>" from the history entry
  (`state/router.ts` stores `from` on every in-site navigation, so a reload keeps it) and goes back to it; opened cold
  it names and opens the page's parent (bill page → War Room, member page → Legislators). The approved legislator page
  keeps its file's "‹ Back" text until its next approved version (v8, with the elections section); its click already
  uses the same rule. The Search pop-up keeps its × (a pop-up over the page, not a page).
- **#8:** `billLabel()` (`states/index.ts`) writes every bill number in the state's declared form
  (`billNumberForm`: VA and PA "HB 1485", the approved legislator page's form; CA as stored until its pages are
  designed). Search matches both forms. List cards (Search, War Room) name the patron "First Last D" from the member
  directory (`components/PatronName.tsx`), falling back to the bill's own patron field until it loads.
- **#9:** nothing there says what, in the same slot ("No co-patrons", "No recorded vote", "None scheduled", "No member
  calls for this bill", "No patron listed", "No status on LIS yet"); a failed load is one `LoadFailed` ("Couldn't load.
  Try again", a working retry: positions re-read, contacts re-read). The War Room list's "can't call" line is #10 (on
  hold) and stays.
- **#1 (bill views), with #3/#4/#5 on them:** `components/BillView.tsx` draws the shared top of both views exactly as
  the approved finding-1 mock (back, star, number, title, status line; patron, co-patrons, latest vote, next meeting,
  then "Full summary" and "Bill on LIS"). The Search pop-up continues with the history; the War Room page takes the
  full site frame (#5) in 7:5 columns, its own sections (members, position, contacts) on the right, with no boxes (#4)
  and 12px grey capital labels (#3).
- **#2 (list cards):** `BillCardStart` (`components/BillView.tsx`) is the start of every list card, as the mock:
  number · "First Last D" with the state as small capitals on the right; the title in two lines ending "…" (the full
  title is on the bill page, so the list toggle is gone); one grey line "<LIS status> in <committee> · <date>". Search
  keeps its star; the War Room keeps its own rows (next meeting, members, your position, contacts).
- **#3 and #4 on Today, Search and Health:** page title (30px) on Today and Health; sections are 21px sentence case
  with a hairline above ("What's new", "Meetings today", "The pipeline"; Health's "Open problems" etc.); labels stay
  12px grey capitals. The feed and the Health tables lose their boxes; the pipeline chart and the Health gauge panel
  are each page's one panel. Today's calendar sliver keeps its day box (it is the Calendar tab's day column).
- **#11:** Search's sort is a segmented control ("By number / Most recent"); every filter pill shows the count it would
  leave and a pill that would empty the page is greyed out; one text pager ("‹ Previous · 1–50 of 509 · Next ›";
  Today: "‹ Older · Newer ›").
- **#12 (sources):** `components/Sources.tsx` and one wording file `data/sources.ts` (written from each state's config,
  so no page or state has its own copy). Desktop: an (i) beside the section labels (Today's feed, meetings and
  pipeline; Search; the Calendar week; the bill history; your position) and one "Sources." line at each page's foot.
  Phones (≤640px): no (i); every source in one "Sources" drop-down at the bottom. The War Room page's foot paragraph and
  the Calendar's state note now come through the same foot.
- All approved findings are built. #10 stays on hold.
