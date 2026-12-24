---
tags: [knowledge, elections, sources, legislator-page]
updated: 2026-12-21
status: active
open_loop: VA — build the owner-approved plain (non-AI) scheduled download of ELECT's historical results; PA — job built (pa_elections.py); demo the filled Elections section for owner approval, then wire the page; Philadelphia 2024 needs a ward-division → district join; party registration needs a source.
answers: where do election results and winning margins come from | why does Virginia have no election results
---

# Election results — sources per state

**Why this page exists.** Owner, 2026-12-20, on the legislator page's empty Elections section: *"dont remove them unless
you confirm there is no source viable we could use in that state. until then keep it in and try to find a way to fill
it."* So a state's Elections section comes out only on a recorded "none viable" here, and the search for one goes on
until then. Linked from [[state/current_status]] and [[ideas/legislator_portfolio]].

**What the page needs per member:** each general and primary race in their seat since they took office: candidates,
party, votes, so share and margin; plus, for "How the district votes", registration and the 2024 presidential vote
inside the district's lines.

## Virginia — no usable source yet (checked 2026-12-21)

| source | what it has | status |
|---|---|---|
| Department of Elections (ELECT): `historical.elections.virginia.gov` | the official results, every race, with downloads | **robots.txt (read 2026-12-20) disallows AI agents by name: ClaudeBot, anthropic-ai, GPTBot, CCBot and others get `Disallow: /`; every other agent gets `Disallow:` (allowed).** So this session does not read it. A plain scheduled job (not an AI agent) would be allowed by that file, but whether to build one is the **owner's call**, and the terms are unread (they live on `www.`, below). |
| ELECT main site `www.elections.virginia.gov` | terms, results pages | **"Access Denied"** (Akamai) even for robots.txt, 2026-12-20, like the `apps.` host ([[testing/influence_and_sources]]). Treated as a refusal. |
| OpenElections `openelections-results-va` (GitHub) | structured results | **stale:** last commit 2021-04-10 ("added 2019 and 2020 generals"); no 2021–2025 House, no 2023 Senate. `openelections-data-va` holds only a README. |
| Wikipedia election pages (MediaWiki API, CC BY-SA) | winner, votes, margin per district, citing ELECT | used once for research (`tools/historical_cache/election_margins.py`), but it reads **page text** (wikitext templates), which is forbidden on the lobbyist-facing path (Standard #3). Not viable for the page. |

**Where VA stands (2026-12-21): still no usable source; the section stays.** The owner said yes (2026-12-20) to a plain
scheduled job (*"theres no reason i would say no, i said use any tools necessary"*), so a GitHub Actions probe
(`va_elect_probe.yml`, honest user-agent, robots checked first, ≤5 requests) ran four times. What it found:

| finding | evidence (Actions log of the probe) |
|---|---|
| `historical.elections.virginia.gov` robots.txt allows the job's user-agent | run 1–3: `robots.txt: HTTP 200; allowed` |
| the site is now a Next.js app; the search and download addresses in the public code (openelections-core, harris-ippp) return **404** | run 1–2: both `/elections/search/...` forms `HTTP 404` |
| its data comes from a separate host, `va2.electionstats.com` (the page frames `va2.electionstats.com/eng/template_part/header`) | run 3: home page text |
| **`va2.electionstats.com/robots.txt` does not allow the job's user-agent to fetch its search or download pages** | run 4: `NOT allowed for this user-agent` → job stopped |

A robots refusal is a refusal: not worked around, the probe was removed. Other sources checked the same day:

| source | result |
|---|---|
| OpenElections `openelections-data-va` incl. all 17 open pull requests | only PR 16 has recent files: 2021/2024/2025 **statewide** offices by county; no House or Senate |
| MEDSL `MEDSL/<year>-elections-official` (GitHub) | repositories exist for 2022 and 2024 only (even years); VA's legislative generals are odd years (2023, 2025) |

**Still to try (each needs the owner, because the host is outside this session's network list or has unread terms):**
VPAP (`vpap.org`, a private non-profit that republishes ELECT results), and ELECT's election-night results host.
Record each result here before VA's Elections section is removed.

## Pennsylvania — a structured source, checked; holes to fill

| source | what it has | status |
|---|---|---|
| OpenElections `openelections-data-pa` (GitHub, reachable) | statewide **precinct CSVs**: columns `county, precinct, office, district, candidate, party, votes, …`; offices include `State House` and `State Senate`. Generals 2022 and 2024 complete, primaries 2022/2024/2026, specials; **2026 general being added county by county** (last commit 2026-12-15, Fulton County) | **structured, no text parsing.** Measured: 2024 general, HD 168 = Lisa A. Borowski (DEM) 22,634, Kathryn Buckley (REP) 16,326 (summed over precincts). Two checks before use: (1) **licence**: the repo has no LICENSE file; the project's terms are unread; (2) **accuracy**: check sums against the PA Department of State's official returns for a sample of districts. |
| PA Department of State returns (`www.electionreturns.pa.gov`) | the official returns | **bot challenge** (Incapsula) even for robots.txt, 2026-12-20. Treated as a refusal, not worked around. Check (2) then needs another official reference (e.g. the county files OpenElections cites). |

**Automatic district fill (2026-12-21).** Where a county's rows for one election carry no district, the job takes the
districts from the nearest other election of the same map, by county + precinct, and keeps the fill only if every
precinct is mapped and every named candidate lands in one district (`elections/openelections.py`, DISTRICT FILL).
One shared rule for every state and county, no per-place work. Measured on the 2026-12-15 commit:

| measure | before | after |
|---|---|---|
| legislative rows with no district | 17,560 | 4,277 |
| county·elections filled (incl. Philadelphia 2024 general, from the 2024 primary) | 0 | 23 |
| fills refused by the candidate check | — | 0 |
| races | 1,617 | 1,695 |
| races missing a county | 81 | 67 |
| presidential precincts with no House district | 1,806 | 103 |
| House districts with a 2024 presidential vote | 178 | 202 |

Names ending in the row's own party code (Philadelphia 2024, "MALCOLM KENYATTA DEM") are trimmed and counted (3,064).
Left unlabelled: 12 counties whose precinct names differ between elections (e.g. Blair, Lackawanna, Montour).

## Rule for every other state

Same order: the state's official bulk results, then OpenElections `openelections-data-<st>` (check freshness, licence
and accuracy), never page-text scraping. Record "none viable" here before a state's Elections section is removed.

## PA checks, run 2026-12-20

**Licence.** The data repository has no LICENSE file. The project site's `LICENSE.txt` is the MIT licence for the
site's own code, and its `faq.md`, `about.md` and `get_involved.md` state no terms for the data. The files are
compiled from county and state election returns, which are public records, and vote counts are facts. Reading: usable,
with credit — the page names OpenElections and the county source as where each number comes from.

**Accuracy (winners).** 2024 general, summed over precincts, the top vote-getter per seat compared with PA's own
member feed (`palegis.us /{house,senate}/rss/session/members`, 2 bulk requests): **172 of 200 seats match.** All 28
mismatches have a reason that is not a data error: the member feed already lists the members elected in November 2026
(PA terms begin Dec 1), so seats that changed hands in 2026 differ; HD 22, 42, 79, 193 and 196 changed in 2026 special
elections (OpenElections has those files); HD 114 and 129 are the same person spelled differently (my last-name check,
not the data). Vote totals are not yet checked against an official number: the PA Department of State's returns site
challenges bots. Next reference to try: a county's own certified results file.

**Completeness (holes).** 2024 general State House: 178 of 203 seats present.
- **Philadelphia:** every State House and State Senate row has district `NA` (3,468 House rows, 2,347 Senate rows),
  in the statewide file and in the county file; about 25 seats can't be placed. Filling it needs a structural join
  (Philadelphia ward-division → House district, from the redistricting block files), never a candidate-name match.
- **Uncontested seats sometimes absent:** HD 10 (Lawrence) and HD 100 (Lancaster) have no rows; Cameron's rows carry
  an empty district.
- 2022 general: HD 43, 47, 92–95, 100, 169, 196 absent; York County's rows have no district (408 rows).
- 2024 Senate: the odd-numbered seats are the ones elected in presidential years, so even seats come from 2022.

So the PA section can be filled for most members now, and must say "not in the source" for the holes until the
Philadelphia join exists — never leave a hole looking like "no race".

## PA job built, 2026-12-21: `pa_elections.py` ("PA · Legislators · Update — election results")

Reads every PA State House and State Senate race since the 2022 map (generals, primaries, specials) and the 2024
presidential vote inside each House district into two PA tabs, `Election_Results` and `District_Vote`. Shared reader:
`elections/openelections.py` (any state OpenElections covers); PA rules: `elections/pa.py`. Measured on the files
as of OpenElections commit 2026-12-15:

| check | result |
|---|---|
| 2026 general coverage | 203 of 203 House seats, 25 of 25 Senate seats up (built from 63 county files; Warren, Wyoming not yet posted) |
| 2026 winners vs PA's member feed | **227 of 228 match**; the other (HD 114) is one person under two surnames |
| races marked incomplete (a county of the district has no rows for it) | 81 of 1,617 contests across 2022–26 (2026 general: 11) |
| races not reconciled | 26: a no-party line of 1% or more beside the nominees (2022 SD 22, SD 34; 2026 HD 143, 145, 98), or a candidate with 1% or more missing from a county that reported the race — one person spelled two ways by two counties (2022 and 2026 HD 65 primaries: "Kathy L Rapp" / "Kathy Rapp") or a county that left someone off |
| a candidate's exact total repeated in another election (copy error in one file) | 1: HD 168 primary, 6,090 + 63 write-ins in both 2024 and 2026 with different precinct numbers; both marked not reconciled |
| 2024 presidential vote by House district | 178 districts (Philadelphia's precincts carry no district in 2024: 1,706 unmapped) |
| party registration by district | **not in OpenElections**: the line stays "not available" until a registration source is found |

How the holes are handled: a race whose district has a county with no rows is published with `Complete = N` and the
missing counties named, so the page can say "partial — X County not yet in the source" instead of a short total.
