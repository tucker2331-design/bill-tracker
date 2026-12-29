---
tags: [ideas, product, legislators, portfolio, owner-idea, design-research]
updated: 2026-12-29
status: active
open_loop: VA and PA are live (both 2026-12-20; PA via #331, first write 15:16 UTC, 288 members). Owner calls left: a real "Our history" (see "Unfinished parts"); "Laws they work on" has no structural source in either state; PA 2023–24 votes withheld (Open States left 35 voter ids blank). CA when its stats resume.
answers: what is on a legislator page and why | which parts of the pages are unfinished | why does Our history show [date] and [name] | what is the smallest useful Our history
---

# The legislator portfolio — a member as a whole

> **v2 (2026-11-18), the page used from drafting through introduction to lobbying.** Sections: map (state view with
> the district highlighted by default; a top-right inset zoomed to the district and every district that touches it —
> owner's spec), District (every census measure as count + share vs the state, sorted by how much the district
> differs; places; local governments; senators who share it; income), Bills they carry (k out of committee vs
> expected per session; laws they work on), Committees, How they vote (contested roll calls: with party k of n,
> crossed, rank in party; crossing repeats r 0.84 except across a majority change), Who they work with (co-signers
> both ways, other-party share), Ideas they circulated (memo titles), Our history (team only). Facts only; no score.
> Data: `tools/calibration/pa/pa_legislator_example.py`.

> **v3 (2026-12-16), map first.** Owner: the district map was too small, and the grid of equal boxes gave no place to
> look first. The page now opens on one large district map (shaded by any census measure, neighbourhood by
> neighbourhood) with a small "where it is in the state" locator in its corner; what explains the map sits beside it
> (the chosen measure vs county and state, a by-township table that highlights on the map, the biggest differences from
> the state, which re-shade the map when clicked) and under it (ZIPs, places, school districts, senate overlap). Bills,
> co-signers, elections and our history follow in that order, reached by a sticky jump bar. One panel, no box grid.
> Why: a page needs one primary focus and a reading order; put the explanation next to the thing it explains; compare
> every figure with its parent geography ([Census Reporter](https://censusreporter.org/),
> [Axis Maps: map interaction](https://www.axismaps.com/guide/map-interaction),
> [Quorum: datasets to map a district](https://www.quorum.us/blog/four-datasets-map-legislative-district/)).
> Data: ACS 2020–24 5-year summary files (tracts, county subdivisions), TIGER 2024 shapes, NCES schools, CMS
> facilities; tracts where the estimate's CV is over 30% are hatched "rough estimate". Mockup:
> https://claude.ai/artifact/PZDNqxWPTBVFgJjD7z6aB4. Next ideas: a Senate-district overlay toggle, our members by
> district, district office contact (needs a source), block-group detail (finer, rougher).

**Owner (2026-11-16/17):** instead of only committees or individual votes, look at a legislator as a whole — to decide
who should carry what, or whenever we need to look at legislators for other reasons, or who is more likely to do what.

**Mockup:** https://claude.ai/artifact/CBPg2ZZ3uoiwiUkbirWL3o (second screen: Rep. Liz Hanbidge, PA House, every number
from PA's public record) · sister page [[ideas/drafting_war_room]] · stats [[testing/pa_replication]],
[[testing/profiles]], [[testing/carrier_effect]].

## 0. What is live (2026-12-19)
Built in the site at `/legislators/:id` (and a directory at `/legislators`), reached by tapping a sponsor, co-sponsor or
committee member wherever the bill data carries their id. Code: `web/src/views/Legislator.tsx`, rules in
`web/src/data/legislators_rules.ts` (golden: `data/__tests__/legislators.regression.mjs`, 34 checks, 4 mutations caught).
Data: the `Legislators` tab ([[architecture/members]]) + the bill tab's Patron ID and co-patron member ids + the
Committee_Roster tab (PA, CA).

| Section | Built | Source |
|---|---|---|
| Header: name, party, chamber + district, committee seats, offices, official page | yes | Legislators tab, roster |
| Key numbers: carried · out of committee · passed the chamber they started in · became law or adopted (k of n) — each a button that filters the bill list | yes | bill tab (floor events, outcome, crossed over); origin chamber from the state's own prefix map |
| Bills: carried, co-signed, each opening its own page (War Room bill page where the state has one) | yes | bill tab |
| Committees | yes (PA, CA, VA) | Committee_Roster |
| Who they work with: cross-party share, repeat co-signers both ways (≥3 shared bills AND ≥1.5× their usual rate on same-party bills) | yes | bill tab ids + party from the Legislators tab |
| District: map (the district, its bordering districts named and linked, where it is in the state), residents, median income, counties, school districts, places, the other chamber's overlap, biggest differences from the state | yes (PA, VA, CA) | census files per state and chamber: `tools/districts/export_web.py` → `web/districts/<st>/`, each site ships only its own ([[knowledge/district_profiles]]) |
| District map shaded by neighborhood (census tracts), places pinned | data built (VA 140, PA 253 district files); not live | `tools/districts/build_detail.py` → `web/districts/<st>/detail/<chamber>/<ddd>.json`, unpacked at view time by `web/src/data/legislator_detail.ts` |
| Elections | no | PA results source: owner call |
| Our history with them | no | the contact log has no legislator field yet (D1 schema change) |

A member missing from the Legislators tab still gets a page, built from the bills that name them (name only), and the
page says so. Previewed on PA live data (Joe Webster, 98 bills) at desktop and phone widths before opening the PR.

## 0.1 Ship plan (2026-12-20) — one builder, every member, nothing stored per member

**Built (this branch):**
- **Neighbourhood files per district**, not per member (a district's census picture does not change when its member
  does): `tools/districts/build_detail.py` (PA = townships/boroughs, VA = counties and independent cities, CA = counties),
  census blocks packed as arrays (VA 8.9 MB for 140 files, PA 19 MB for 253), shipped by the site build next to the
  chamber files, unpacked by `web/src/data/legislator_detail.ts` (golden: 23 checks over all 393 files). PA HD 168 checked
  against the approved demo's own DETAIL: view, tracts, 60 towns, neighbours, county, 21 places, zips, district rows.
- **Member history, pure functions** (`legislators/portfolio.py`): carry table with "usual for bills like theirs"
  (earlier-session rate by origin, committee, party standing), contested floor votes and rank in party (members with
  40+ contested votes), first session, co-signing patterns (10+ shared bills, 1.5× usual). Virginia's sessions:
  `legislators/va_history.py` — closed sessions from LIS's bulk files (2025, 2026; floor roll calls by id shape,
  [[failures/assumptions_audit]] #188), the session under way from the Bill_Tracker tab (LIS's 20271 HISTORY.CSV stopped
  updating 2026-07-30), and the two-year term as one row (a continued bill keeps its number).
- **Three more per-state words** in the approved page (`data_start`, `el_years`, small words in committee names), each a
  lift in `port.json`; design-match still 0 differing pixels at 1440/1180/390.
- **Preview:** `tools/legislators/va_preview.py` assembles one delegate's full page offline. Patrick Hope (HD 1): 30 bills
  in 2026–27, 24 out of committee against about 21 usual, 24 passed the House, 17 law; crossed his party on 8 of 675
  contested votes in 2025 and 7 of 1,025 in 2026 (more bipartisan than 58% / 34% of House Democrats).

**Built second (same day):**
- **The job:** `legislators/va_job.py` inside "VA · Legislators · Update" (daily) writes `Member_Stats`: one row per
  member, JSON split across "Stats 1..n" cells under 45,000 characters. Closed sessions are read whole from LIS each
  run (five bulk files + that session's member list for party + committee list): LIS still re-issues "closed" files
  (20261 Sponsors.csv gained a co-patron after September). Stops, keeping the tab, on: a file that is not 200 or arrives
  short; an empty member or committee list; no party for more than 10% of a session's sponsors (4 of 142 in 2025 were
  members who left before the session, e.g. two who went to Congress); floor-id shapes that stop meaning "the whole
  chamber". Golden: `test_member_stats.py` (41 checks; the #188 rule's mutations are caught).
- **The page:** `web/src/data/legislator_assemble.ts` + `legislator_pages.ts` assemble each page at view time from
  Member_Stats (one row, asked for by member id), Legislators, Committee_Roster, the district file and the chamber
  file; words per state and chamber in `web/src/states/va.ts` (`VA_LEGISLATOR_PAGE`). On real data the TypeScript output is
  identical to the Python preview (DATA, BILLS, DETAIL). An unreadable roster or file is a visible error, never an
  empty section. Golden: `legislator_assemble.regression.mjs` (18 checks). Design check: 0 px.
- **Senators:** the district files now carry a Senate district's House overlap (the chamber files' inverted pairing),
  and four more lifted words make the row read "House overlap · Del. … HD 37" for a senator.

**Next, in order:**
1. Merge, then run the VA job once by hand (`workflow_dispatch`, write) and check the first Member_Stats tab and a few
   pages live (a delegate, a senator, a member who joined in 2026).
2. **PA (built 2026-12-20):** `pa_legislators.py` → `legislators/pa_job.py` + `pa_history.py`, daily as "PA · Legislators ·
   Update". Shows two sessions (2023–24, 2025–26), benchmarks "usual for bills like theirs" on the two before (2019–22;
   further back the seat link degrades: 2017_0 has 3.2% unlinked sponsor rows, over the 2% stop). Bills, sponsors and
   party from PA's export through the bill job's own parser and seat linker; floor votes from Open States, floor vs
   committee read from PA's own roll-call link. 2023–24 votes are withheld: Open States left the person id blank for 35
   members (40,226 of 336,040 floor votes); joining by name would be text matching. Years in the page words come from
   the sessions read (`pa_job.page_words`), so January's new session needs no edit. Senators' election years follow
   the district's parity (`types.pageWords`). PA's roster tab has listed nobody since sine die (#178): the page then
   shows no seats and says why in the (i) note (`rosterEmpty`). Checked on Lisa Borowski (HD 168) against the
   approved fixture: carry identical but two expected values by 0.1; votes rank 73 of 105 (the fixture's 75 of 128
   mixed chambers). Then CA when its stats resume.
3. Owner calls: what an empty section says (a member with no co-signing pattern shows an empty table today), and VA
   "Laws they work on" — LIS names Code sections only in bill text, which is internal-only under Standard #3 (the PA
   demo's law list is title-parsed, which has the same problem and needs the same answer).

## Unfinished parts (live since 2026-12-29)
The page's design file is v10. Owner's yes, 2026-12-29, answering the list this was item 4 of: "yk my expectations and standards apply them and get it done." Held to those standards it first fell short, and these came with it: every member's page opens ([[failures/assumptions_audit]] #225), and a failed read is said in red (#226).

| Seen today | After |
|---|---|
| "Our history": two rows of [date] [meeting] [name] [note], VA and PA, every member | section gone until it is real |
| "Our members here: [count from your member list…]" | row gone; it would need members' addresses |
| "Laws they work on", always empty | row shows only when there is something in it |
| "Registered voters: not in the source yet" | row gone until there is a source; the (i) note and the page's foot still say it is missing |
| Virginia elections: "not loaded yet" about 8 times | said once; the section stays (owner 2026-12-20) |
| Nobody meets the co-signing rule: headings over nothing | which reason it is: no bills, fewer than the 10 it needs, no co-signers recorded, or no one meets the rule |
| New member: an error | "No bills on record", "Too few votes to compare" (fewer than 40) |
| "Majority party" from a finished session, shown as today's | names the session ("in 2026") |
| Bills from before the first comparable session: left out silently | counted under the table |
| No committee seats (PA between sessions): blank, reason hidden in the (i) | the reason is shown |
| Bills from an earlier session look clickable and do nothing | plain rows, and the list says how many have no page |
| Blank screen for 1 to 3 seconds | "Loading…" |
| California bills: "Principal_Coauthor", "House" for the Assembly | "Principal Coauthor", "Assembly" |
| Health "1 open problems", three jobs all named "Shape watch"; Team page setting names; calendar note jargon | plain words |

**Smallest useful "Our history" (not built):** put the bill page's "Log a contact" form on the legislator page, with the list of past contacts under it. The saved contact already has a place for the member (`interactions.member_number`, `worker/contacts.js`), so no database change. Leave out "their position" and "asked to sponsor" at first: nothing saves those today.

## 1. Why a whole-member page, and what exists
- The drafting room's hardest question — *who carries it?* — is a question about a person, not a bill. So is "who do we
  call first" in the War Room. Today the facts sit scattered (roster, bill list, votes, our contact log).
- **The field:** commercial tools offer a legislator directory, contact logging and an "effectiveness" score — Quorum's
  is the share of a member's bills out of committee and into law, ranked against party peers; FiscalNote's weights how far
  each bill moves ([Bloomberg via Rep. Peters](https://scottpeters.house.gov/in-the-news/the-moneyball-effect-on-k-street-the-influence-game-gets-scientific),
  [FiscalNote](https://ca.marketscreener.com/news/latest/FiscalNote-Names-Most-Effective-U-S-State-Legislators-24788755/)).
  The research standard is the Center for Effective Lawmaking's State Legislative Effectiveness Score: bills sponsored ×
  how far they move × substantive weight, judged against a **benchmark of what a member like them would do**
  ([CEL](https://thelawmakers.org/legislative-research/legislative-effectiveness-in-the-american-states), APSR 2024).
  CEL found effectiveness rises with majority status, chairs and seniority — the same things our tests found.
- **What none of them do for our user:** say which numbers are *stable traits* (worth acting on) and which are noise,
  and keep every number in "k of n" a volunteer can read.

## 2. What the page holds — only facts, each with its denominator
| section | shows | evidence it is worth showing |
|---|---|---|
| **Who** | party, district, standing this session, first session | structural (roster + export) |
| **What they carry** | per session: bills, out of committee vs **expected**, passed their chamber, became law | the "expected" column is CEL's benchmark idea done our way: same session × chamber × standing × committee. Carrier record repeats session to session: PA r 0.46, VA r 0.46–0.51 |
| **Rooms** | seats and roles now; where their bills went and how far | the seat on the deciding room matters (PA +20 majority; VA subcommittee +14) |
| **Who they work with** | who co-signs their bills, whose they co-sign | co-sponsor ties are public and stable; the chair-as-co-signer effect (PA +40 within sponsor) makes "who signs whose" actionable |
| **Habits that hold** | only traits shown to repeat: carrier record (PA r 0.46), signing with the other party (PA r 0.72, VA 0.78/0.48), focus on one room (PA r 0.60, VA 0.60/0.31) | traits that failed the repeat test are *left off* and listed in [[testing/what_we_left_off]] |
| **How they vote** | VA: persuadability, independence, subject-specific defection ([[testing/persuadability]], [[testing/member_subject]]); PA: after batch 3 | VA measured; PA needs the Open States vote files |
| **Our history** | the team's contacts and positions | team-private (contact log, D1) |

## 3. "Who is more likely to do what" — the line
Describing what a member *has done* is Tier 1. A ranking of who *will* do something is Tier 3 under
[[ideas/predictive_lane]] — it needs the calibration harness and the owner's go/no-go. The mock therefore shows
percentiles and k-of-n facts, not a score. Measured so far: VA first-vote model 85.9% on the locked 2026 test
([[testing/first_vote]]); PA vote models wait on batch 3.

## 4. Rules it must follow
P25 (one template per sentence), P26 (k of n), grey by default, small-caps states, no badges for provenance; names of
real officials with public-record facts only; nothing from the contact log leaves the team.

## 5. MVP cut (proposal)
**First:** Who · What they carry (with expected) · Rooms · Who they work with · Habits that hold — both states, from data
we already parse (VA: LIS + Open States; PA: exports + roster). **Then:** How they vote (PA after batch 3). **Later:**
district facts, money (VA found donor alignment and race margin do not move votes — [[testing/money_and_vulnerability]] —
so they would go to the "left off" drawer, not the page).

## 6. Questions for the owner
1. Its own tab ("Legislators") or reached only by tapping a name?
2. Show percentiles ("ranks 31 in 100 House members") or only the member's own k of n?
3. "Our history" visible to the whole team or per person?
4. Same page for both states now, with PA's votes section marked "not loaded" until batch 3?

## 7. Owner feedback on the desktop mock, and what v5 changed (2026-11-20)
Mock: https://claude.ai/artifact/PZDNqxWPTBVFgJjD7z6aB4.
- **Space and priority:** wide view, 12-column grid. Committees and Recent memos (ideas they're circulating) moved up
  to the first two rows.
- **Rank:** "Party-line rank: 75 of 128 House Democrats (1 = votes with the party most often on contested roll calls)".
- **Who they work with → Repeat co-signers + Whose bills they sign:** patterns, not one-offs. A member is listed only
  with 10+ shared bills AND 1.5× or more their usual rate on other bills from the same party; the committee most shared
  bills went to is shown. Measured on Borowski 2023–26: the top raw co-signer (Sanchez, 35 of 38) signs 86% of all
  House Democrats' bills, so she is left out as habitual; Prokopiak signs 29% of hers against 4% usual (8.1×). 12 of
  135 co-signers and 15 of 141 sponsors meet the rule.
- **Elections next to the map:** placeholder block (2024/2022 general margin, primary, registration). **Open:** the PA
  election-results source (PA Department of State returns or Klarner's state legislative returns) needs the owner's
  OK and a terms check before ingest.


## 8. Queued 2026-12-21: how they voted on the bills your team took a side on
> Owner: "add to the que for later having legislator page give info about how they voted on stuff we supported or opposed."

The question a volunteer brings to this page before a meeting: "has this member been with us?" What it needs:
- **Join:** the team's positions (D1 `positions`: bill, stance, session) × the member's recorded votes on those bills (the
  same vote rows the bipartisan section reads). Both sources are structural; no text parsing.
- **Shown as counts, not a score:** "On bills your team supports: voted yes 7 of 9", "On bills your team opposes: voted no 3 of
  4", each opening the bill list with the vote and its date. A bill with a position but no vote by this member says so
  (absence in words, P27).
- **Which vote counts:** the final floor vote in the member's chamber; a committee vote only if the member sits on it and no
  floor vote exists, and the row says which.
- **Privacy:** positions are org-private. This section is drawn only for signed-in team members, from the same gated
  /api/positions read, and never appears on a page someone could share outside the team.
- **Scale:** state-neutral (positions are per state and session, and vote rows exist for VA and PA). A state with no vote
  feed shows "no recorded votes from <source>", not zero.
- Needs a demo before it is built (a new section on an approved page).

**Demo made 2026-12-26, waiting for the owner** (https://claude.ai/artifact/D9pBzSuXv5jRWLwPkuxcAo, put at a link 2026-12-28): `tools/design_mocks/desktop/legislator_our_bills.html`: the approved v9 page with one new block at the top of "Our history" (the part of
the page that is already team only). Real votes (Open States PA 2025-26 bulk file), made-up team positions. Two choices to confirm:
- **A column for the member's party on the same votes.** This member crossed her party on 2 of 281 contested House final votes (10% or more voted no) in 2025-26, so "voted our way 9 of 9" says
  nothing about her unless you see that 99% of House Democrats did the same. Without the column the block would mislead.
- **To fix in the build:** at phone width that party column is cut off at the right edge (seen at 390 px, 2026-12-28), so the number that keeps the block honest is the one a phone user misses.
- **The majority decides what gets a floor vote,** so a majority member's "bills we oppose" row will nearly always be 0 our way. That is true, and the party column shows why.
