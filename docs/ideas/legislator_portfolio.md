---
tags: [ideas, product, legislators, portfolio, owner-idea, design-research]
updated: 2026-12-19
status: active
open_loop: The site runs the approved v6 file (design-match CI, [[workflow/approved_designs]]) but no member has it live — owner 2026-12-19/20: "legislators and reps come and go the info fills into automatically … we shouldnt have to store a bunch of individual files for each". Next: ONE shared builder that assembles any member's v6 data at view time from the shared tabs (Legislators, Bill_Tracker, committee roster, votes) and the per-state files (web/districts/<st>/, plus the tract/township/place layers it still lacks), every state the same; until then every member gets the older page. Elections and our history stay placeholders as approved. War Room member calls still cannot link names (no member id in the vote model's output).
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
| District map shaded by neighborhood (census tracts), places pinned | no | tract-level files per district (the v6 mockup built one district) |
| Elections | no | PA results source: owner call |
| Our history with them | no | the contact log has no legislator field yet (D1 schema change) |

A member missing from the Legislators tab still gets a page, built from the bills that name them (name only), and the
page says so. Previewed on PA live data (Joe Webster, 98 bills) at desktop and phone widths before opening the PR.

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

