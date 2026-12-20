---
tags: [design, audit, consistency, web]
updated: 2026-12-20
status: active
open_loop: 12 findings demoed (https://claude.ai/artifact/H93hQrJMZ36BTL1HhJACvn), none implemented; waiting on the owner's yes/no per finding, then one PR per accepted group (bill page + card first).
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
| 1 | A bill has two detail views: Search pop-up (`BillCard.tsx`, has history) and War Room page (`WarRoomBill.tsx`, has position/contacts/member calls) | Search opens the War Room page; the page gains the history table | ORCA: one detail per object ([[design/object_page_patterns]] §1b); owner 2026-07-17: the War Room page is that view | First |
| 2 | Three list cards: Search (`BillBox`), War Room list, legislator "Newest bills" — different name form, order, truncation | One card: number · patron + party, state right; title; one grey "where · when" line. Pages may add one item (War Room: position), never reorder | Compact layout ([[design/object_page_patterns]] §2.1) | First |
| 3 | Grey capitals mean "section" on Today/Health and "label" on v6 | Three levels: page title 30, section 21 sentence case, label 12 caps | Type hierarchy ([[design/information_display]] §5) | First |
| 4 | Boxes around everything; War Room page = 5 boxes, 3 with one line | Space + hairlines; one panel per page (its picture) | Data-ink; PL-3; v6 note | First |
| 5 | Widths ≈700 (bill page), ≈760 (legislator list), 1,130 (Today/Search), full (v6) | One 1,180 frame; detail pages 7:5 columns | Grid | Next |
| 6 | Back = "‹ War Room" / "‹ Back" / "×" | "‹ <page you came from>" | Apple HIG back title | Next |
| 7 | 13 date-format lines in 11 files; 7 follow viewer locale, 6 force en-US; history prints raw "11/17/2026" | Three forms from one function: "Nov 17, 2026"; "Sun, Dec 20"; "16 hr ago" | One form per kind | Next |
| 8 | "HB1515" vs v6 "HB 1485"; patron as surname / legal name / name + party; party in a far column; "9 carried" beside amber "Carried over" | One per-state bill-number function (state config declares its form); "First Last D" in lists; "9 bills" | owner_design_voice §5 | Next |
| 9 | Empty said 7 ways; failures boxed like content | Three cases: nothing (say what), not loaded yet (+ (i) source), couldn't load (+ Try again) | Honest absent ([[design/information_display]] §5e); answers the open empty-state question | First |
| 10 | War Room list repeats "can't call · no member calls…" and "contacts on the bill page" on every card on screen | Say it once above the list when it holds for every bill; drop the contacts line | Tufte redundancy | Next |
| 11 | Sort drawn as filter pills; two pager styles; filter pills have no counts | Segmented for one-of; pills with counts for filters (PL-2, unbuilt); one text pager | Shape = function; Hearst facets | Later |
| 12 | Sources: v6 (i)+foot line; War Room foot only; Search/Today/Calendar none | v6 pattern everywhere | P20 / every number sourced | Later |

**Checked and NOT a finding:** the red "Calendar unknown" in the header follows P25a (unverified is red) — and in the
local build it came from the missing calendar mock. Calendar tab not reviewed (its local mock failed). Health gauges
follow their own approved design (PL-8).

**Scale check (Standard #6):** finding 8's bill-number form is a per-state config value, not a site constant (PA writes
"HB 1977"; other states write no space). Every other fix is state-neutral.

See also [[design/information_display]], [[design/owner_design_voice]], [[log]].
