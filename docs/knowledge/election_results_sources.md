---
tags: [knowledge, elections, sources, legislator-page]
updated: 2026-12-20
status: active
open_loop: VA's only current source (ELECT historical site) bars AI agents in robots.txt and allows others; owner decides whether a non-AI job may use it; PA's OpenElections files are structured but the repo states no licence and the totals are not yet checked against the PA Department of State.
---

# Election results — sources per state

**Why this page exists.** Owner, 2026-12-20, on the legislator page's empty Elections section: *"dont remove them unless
you confirm there is no source viable we could use in that state. until then keep it in and try to find a way to fill
it."* So a state's Elections section comes out only on a recorded "none viable" here, and the search for one goes on
until then. Linked from [[state/current_status]] and [[ideas/legislator_portfolio]].

**What the page needs per member:** each general and primary race in their seat since they took office: candidates,
party, votes, so share and margin; plus, for "How the district votes", registration and the 2024 presidential vote
inside the district's lines.

## Virginia — no usable source yet

| source | what it has | status |
|---|---|---|
| Department of Elections (ELECT): `historical.elections.virginia.gov` | the official results, every race, with downloads | **robots.txt (read 2026-12-20) disallows AI agents by name: ClaudeBot, anthropic-ai, GPTBot, CCBot and others get `Disallow: /`; every other agent gets `Disallow:` (allowed).** So this session does not read it. A plain scheduled job (not an AI agent) would be allowed by that file, but whether to build one is the **owner's call**, and the terms are unread (they live on `www.`, below). |
| ELECT main site `www.elections.virginia.gov` | terms, results pages | **"Access Denied"** (Akamai) even for robots.txt, 2026-12-20, like the `apps.` host ([[testing/influence_and_sources]]). Treated as a refusal. |
| OpenElections `openelections-results-va` (GitHub) | structured results | **stale:** last commit 2021-04-10 ("added 2019 and 2020 generals"); no 2021–2025 House, no 2023 Senate. `openelections-data-va` holds only a README. |
| Wikipedia election pages (MediaWiki API, CC BY-SA) | winner, votes, margin per district, citing ELECT | used once for research (`tools/historical_cache/election_margins.py`), but it reads **page text** (wikitext templates), which is forbidden on the lobbyist-facing path (Standard #3). Not viable for the page. |

**Where VA stands:** the only current, structured source is ELECT's historical site, whose robots file bars AI agents
by name but allows other agents. Not "none viable" yet: the owner decides whether a non-AI scheduled job may download
it. Until then VA's Elections section stays, as the owner asked.

## Pennsylvania — a structured source found; two checks left

| source | what it has | status |
|---|---|---|
| OpenElections `openelections-data-pa` (GitHub, reachable) | statewide **precinct CSVs**: columns `county, precinct, office, district, candidate, party, votes, …`; offices include `State House` and `State Senate`. Generals 2022 and 2024 complete, primaries 2022/2024/2026, specials; **2026 general being added county by county** (last commit 2026-12-15, Fulton County) | **structured, no text parsing.** Measured: 2024 general, HD 168 = Lisa A. Borowski (DEM) 22,634, Kathryn Buckley (REP) 16,326 (summed over precincts). Two checks before use: (1) **licence**: the repo has no LICENSE file; the project's terms are unread; (2) **accuracy**: check sums against the PA Department of State's official returns for a sample of districts. |
| PA Department of State returns (`www.electionreturns.pa.gov`) | the official returns | **bot challenge** (Incapsula) even for robots.txt, 2026-12-20. Treated as a refusal, not worked around. Check (2) then needs another official reference (e.g. the county files OpenElections cites). |

## Rule for every other state

Same order: the state's official bulk results, then OpenElections `openelections-data-<st>` (check freshness, licence
and accuracy), never page-text scraping. Record "none viable" here before a state's Elections section is removed.
