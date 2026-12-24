---
tags: [ideas, business, strategy, grants, competition, handoff]
updated: 2026-12-21
status: active
answers: facts for marketing, grants or a pitch | who are the customers
---

# Business handoff brief: everything a business-side AI needs to start

> Owner, 2026-12-21: *"gather all of the info we would need … in order to market this thing, apply for grants etc …
> actual details about the product, scaling, finances, futures … competition evaluation … then give me something i
> can give to another AI to start working on purely the business side of this while we keep doing dev."*
>
> **How to use this:** paste everything below the line into the other AI as its first message. It is written to stand
> alone: that AI cannot see this repository. Every fact carries its source and one of three labels:
> **[measured]** (read from our own system or a primary document), **[owner decision]** (the owner ruled on it), or
> **[unverified]** (a claim from an earlier research pass; the business AI must check it against a primary source
> before using it).

---

## 0. Your job

You are the business-side partner for a legislative-intelligence software product. The engineering continues in a
separate workstream; you do **not** write code or touch the product. Your job is to build the complete business
foundation: who it is for, who it competes with, what it costs, how it is paid for (grants first, revenue later),
how it scales, what could kill it, and the documents needed to raise money and market it.

Work in this order; each step feeds the next:

1. **Read this whole brief.** Then list the questions in §9 that block you, and ask the owner those first.
2. **Competition evaluation** (§5): verify every claim, fill the gaps, produce the comparison table.
3. **Market sizing** (§4): bottom-up counts from primary sources, state by state, starting with VA and PA.
4. **The data-rights problem** (§6). It decides what the business is allowed to be, so it comes before pricing.
5. **Entity and funding structure** (§7): nonprofit vs company vs fiscal sponsorship, and which grants fit each.
6. **Grant pipeline** (§7): a real list of funders, each with eligibility, deadline, amount and fit, from the
   funder's own pages or filings.
7. **Cost model and financial projections** (§8).
8. **Deliverables** (§10): one-pager, grant narrative, pitch deck outline, pricing proposal, risk register.

### Rules for how you work (the owner's standing rules; follow them exactly)

- **Primary sources only.** For any number (market size, competitor price, grant amount, deadline), cite the
  primary document: the funder's own page, a Form 990, a state lobbyist registry, a pricing page, a filing. A blog
  summary is not a source. If you cannot find a primary source, write **"unverified"** next to it. The owner would
  rather see a flagged gap than a confident guess, and checks.
- **Read the full source.** Not a summary of it, and not another AI's report of it. If the full text cannot be had,
  say so.
- **Form 990 Part V line 2a is a W-2 count, not staff headcount.** Never quote it as staff size.
- **Plain English.** Write the way a sharp person talks. No stacked jargon. The owner's words: *"speak in english."*
- **Do not contact anyone, sign up for anything, or create accounts.** Draft emails and applications for the owner
  to send. Only ever use publicly published contact addresses, never a guessed one.
- **Nonpartisan.** The product and its organization are nonpartisan. Do not propose party-affiliated funders,
  programs or partners. Flag any funder whose own filings show partisan electoral activity.
- **No invented numbers in projections.** Every assumption in a financial model is listed, sourced or marked as an
  assumption the owner must confirm.

---

## 1. The product in one paragraph

A legislative tracking and strategy platform for **advocacy organizations that lobby for their own agenda**, staffed
largely by volunteers and young, inexperienced people. Its job: *be the experienced lobbyist they don't have.* It
holds a complete, continuously checked copy of each state's legislative data (bills, actions, votes, committee
meetings, members) and shows, next to the data, **proof that the data is right**. On top of that it adds strategy
tools (who decides a bill next, how they usually vote, how many votes are needed) and team coordination (the
org's positions on bills, who contacted whom). Source: owner's product identity, 2026-07-15 **[owner decision]**.

**The origin, in the owner's words:** Virginia's official site (LIS) makes you babysit a browser tab to know what is
happening to your bills, and the paid alternative *"paywalls you at ~4 bills before a full enterprise
subscription"*, so the owner built a free alternative for their own organization. **[owner account; the paywall
detail is unverified: check the competitor's current pricing page.]**

### The three pillars [owner decision]
1. **Complete, verified, single-screen visibility**: every bill, action and meeting time, plus a Health page
   showing whether the copy matches the official source.
2. **Strategy tools**: committee rosters, vote histories, vote counts needed, member pages, and (in testing)
   member-by-member vote calls from a model.
3. **Team coordination ("War Room")**: the org's position on each bill, the week's hearings, contacts logged.

### The hard product rule [owner decision]
The tools show structured facts and **stop at the judgment line**. They never say "call Senator X". The human
decides. Market this as a feature: no AI guesswork dressed up as advice.

---

## 2. What exists today [measured 2026-12-21 unless noted]

| Item | State |
|---|---|
| Live sites | **Virginia, Pennsylvania, California**, one site per state |
| New York | data engine only, **25,557 bills** collected, no site yet |
| Virginia 2027 session | **510 of 510** pre-filed bills on the site, matching LIS's own count |
| Legislator pages | live for **162 VA members** and **288 PA members** |
| Meeting-time accuracy (the original hard problem) | Virginia's 2026 session replayed against the official site: **0 meeting actions missing a time since 2026-06-06** (the project's own accuracy check, called "Section 9") |
| Data health | every state has a Health page; a "publish breaker" refuses to publish a sudden drop in data; each state's data is profiled every run and flagged when it stops looking like itself |
| Team features | sign-in, team membership and invite links, positions on bills, contact log, War Room |
| Prediction (member vote calls) | built for VA and PA. Calls a member yes or no only at 81% confidence or more, otherwise "can't call", and publishes its own replay accuracy. CA/NY paused by owner |
| Users | **none outside the owner's team yet: pre-launch.** The owner's own organization is the design partner for the 2027 Virginia session (starts January 2027) |
| Hosting | Cloudflare Workers (website), Google Sheets (data store), GitHub Actions (scheduled data jobs) |
| Engineering method | about 200 numbered, documented bug lessons; automated checks on every change; one shared engine for every state, set up per state |

**What makes it different, technically** (from the owner's moat analysis, 2026-07-17):
- **The observation log can't be copied.** The official APIs serve what is true *now*, not what they said
  yesterday. We record every change (schedule moves, late agendas, silent corrections to vote tallies). A
  competitor starting later cannot get that history back at any price.
- **Accuracy earned over legislative sessions.** The edge cases (crossover week, meetings timed "15 minutes after
  the Senate adjourns") were learned by living through real sessions. A clone relearns them only by shipping wrong
  data to real users.
- **Provable trust.** A days-clean counter: how long the data stays correct without anyone fixing it by hand.
  Dated evidence a late entrant can't backfill.
- **Switching cost.** Once an org's positions, contacts and notes live in the War Room, leaving means losing its
  institutional memory.

The owner's own honest caveat: the basic "show me the bills" layer will be copied cheaply by AI-built clones. That
layer is table stakes, not the business.

---

## 3. Customers [owner decision, 2026-07-13]

**Primary:** advocacy organizations and nonprofits that support **and write** bills and do their own lobbying,
mostly with volunteers. They are priced out of the incumbents. The mass-advocacy tools aimed at them
(VoterVoice, Capitol Canary, New Mode) are megaphones, not brains. **[unverified: confirm each tool's current
features and pricing.]**

**Secondary (later, paid tiers):** contract lobbyists (5–15 clients each), in-house government-relations
directors, bill drafters and policy counsel, and trade associations.

**Free tier (owner's earlier idea, not decided):** citizens, journalists and students. The aim is to make it the
site everyone in the capitol checks.

Shape of the topology **[owner decision]**: each state is its own site (a state team sees only its state). One
master site sits above them for the head office: every state at once. The master site is on hold.

---

## 4. Market sizing: what to find (none of this is verified yet)

Build it bottom-up, state by state, from primary registries:
- **Advocacy orgs and nonprofits that lobby, per state.** Sources to try: state lobbyist and principal registries
  (Virginia's is run by the Secretary of the Commonwealth; Pennsylvania's by the Department of State), IRS
  exempt-org data (501(c)(3) organizations that report lobbying spending, 501(c)(4)s), and state charity
  registries.
- **Registered lobbyists per state.** An earlier pass said "~1,000 registered VA lobbyists". **[unverified]**
- **Student and youth advocacy chapters** (campus policy groups), a distinct segment.
- Give a count, a source and a date for each number. Then estimate what share could pay, and how much, and show
  the arithmetic.

---

## 5. Competition: what's known and what to verify

From the 2026-07-13 research pass. **Every row is [unverified]: re-check each against the company's own site.**

| Competitor | Type | What we noted |
|---|---|---|
| Quorum | enterprise, 50 states | broad, expensive, built for professional shops |
| FiscalNote / PolicyNote / CQ StateNet | enterprise | same; noted support complaints |
| Bloomberg Government | enterprise | federal-heavy |
| MultiState, StateScape | enterprise / service | state tracking with human analysts |
| Plural (Open States) | data + product | the open data project's commercial arm |
| FastDemocracy | freemium | consumer-friendly tracking |
| LegiScan / BillTrack50 | data-first, all states | LegiScan's free key requires a non-commercial, internal-use promise; we rejected it for that reason |
| USLege (Texas-first, hearing video), Legible, Apogee, LobbyScape | new AI-native entrants | AI-first; check their accuracy claims |
| "Lobbyist-in-a-Box" (Virginia) | state-specific | the paywall the owner started from |
| VPAP (Virginia) | nonprofit, money and people data | a complement, not a competitor |
| VoterVoice, Capitol Canary, New Mode | mass advocacy | send messages; no strategy |
| Student-built AI clones | weekend projects | the owner saw one in July 2026; no data-health checks |

Earlier pass: incumbent pricing is "opaque, reputedly $10k–$50k+ a year". **[unverified]**

**Produce:** one table with these columns: price (published, or "not published"), states covered, depth per state
(meeting times? votes? committee math?), whether it shows data accuracy, AI features, target customer, and whether
it is nonprofit-priced. Then a one-page "where we win, where we lose" in plain English. Be honest about where we
lose: coverage breadth, sales team, brand, track record.

---

## 6. The data-rights problem: read this before pricing anything

**This is the single biggest business constraint. It decides what the business is allowed to be.**

| State | Source we use | Terms [measured from the documents, 2026-08 to 2026-11] |
|---|---|---|
| **Virginia** | LIS web API (real-time; our edge) + public CSV files | The API terms say *"personal and non-commercial use only"*. The CSV downloads have no key and no sign-up; whether the terms cover them is unclear. |
| **Pennsylvania** | official bulk XML feeds only (never per-bill pages) | No use restriction; "as is" disclaimer only (checked 2026-10-29) |
| **California** | official bulk download files only | Public domain by statute (Government Code §10248.5); no fee may be charged for access (§10248) |
| **New York** | Open Legislation service | Terms not yet reviewed for commercial use: **to do** |

**Owner decision, 2026-09-24:** *"there is no reality in my understanding where it goes online for
organizational/commercial use without something worked out for API usage because that's where we get our real time
data from, otherwise ours would be no better than those that rely on CSV."* So **Virginia stays personal-use until
there is an agreement with DLAS** (Virginia's Division of Legislative Automated Systems, which runs LIS). **Grant
funding was being explored to open that deal.** The DLAS terms also let DLAS end access "for any reason at any
time".

Your tasks here:
1. Draft the ask to DLAS: what access we want, why it serves the public, what we'd pay or offer (for example,
   accuracy reports back to them). Draft only; the owner sends it.
2. Find out whether other states' vendors or nonprofits have data agreements with their legislatures, and the
   terms.
3. **Recommend which state to launch first, commercially.** PA and CA have no use restriction. Virginia is the
   most finished product but is legally gated. Lay out the trade-off.
4. Note the strategic tension the vault already records: our strongest argument to DLAS is that meeting schedules
   exist in no open channel. If DLAS answers by publishing them openly, that argument goes away. That is good for
   the public and weaker for us. Go in with eyes open.
5. A lawyer, not an AI, has to sign off on this. List the questions for counsel.

---

## 7. Entity, funding and grants

**Facts and constraints:**
- The product was built for an advocacy organization. Its customers do **lobbying**, which matters for funders:
  501(c)(3) public charities face lobbying limits (the 501(h) election sets them in dollars); 501(c)(4)s can lobby
  freely but donations to them are not tax-deductible.
- Options to evaluate: (a) a nonprofit (c)(3) offering a free tier, funded by grants; (b) a company (LLC or
  corporation) selling paid tiers; (c) a hybrid: a nonprofit data commons plus a paid workflow product;
  (d) fiscal sponsorship, where an existing nonprofit holds grants for the project before it has its own legal
  entity. For each: cost to set up, time, which grants it unlocks, what it rules out, and how revenue would work.
- **Founder capacity:** the owner has about **20 hours a week** for this. Plans must fit that, or name the hire or
  co-founder they would need.

**Grant pipeline to build** (candidates to check, all **[unverified]**: confirm each on the funder's own page or
Form 990 Schedule I, including whether they fund software or tools, for-profit or nonprofit, and current deadlines):
civic-tech and democracy funders (for example the Knight Foundation, Democracy Fund, Arnold Ventures, the Hewlett
Foundation's democracy program, Mozilla's technology fund, Fast Forward for tech nonprofits), state community
foundations in VA and PA, university entrepreneurship or civic-innovation programs, and open-government programs.
Also look at **who funds the competitors** (Open States/Plural, VPAP) from the grantmakers' Schedule I filings.
Those funders already fund this category.

For each funder: name, program, amount range, eligibility (entity type, geography), deadline, what they want to
see, and a fit score with one line of reasoning.

**The grant narrative angle** (the strongest true story we have): legislative data is public, but in practice only
well-funded shops can act on it in time. Volunteer and citizen groups are priced out. This product gives them the
same, **provably accurate** view, with guidance built for non-experts. It is nonpartisan and checked every run, and
its trust is measured, not claimed.

---

## 8. Costs and scaling: what's known and what's not

Known **[measured]**:
- Infrastructure today runs on free tiers: Cloudflare Workers (site), Google Sheets (data), and GitHub Actions
  (scheduled jobs; free while the code repository is public). If the repository goes private, the scheduled jobs
  would use about **2,290 minutes a month against 2,000 free**, so a small paid budget is needed (owner put going
  private on hold, 2026-12-16).
- AI development tooling: the owner pays for AI coding assistance. **The owner should supply the monthly figure.**
- Engineering scales by **one shared engine per state with a per-state register of data sources**. The goal is
  zero routine per-state maintenance (a written project standard).

Unknown (the business AI should list these as inputs to ask for, not invent):
- cost per additional state (engineering time to set one up, then monthly running cost);
- when free tiers run out as users grow (Google Sheets limits, Cloudflare request limits, sign-in costs);
- support cost per customer org;
- any DLAS data-agreement fee.

**Produce:** a cost model with every assumption listed, for three cases: (1) VA plus PA, design-partner only;
(2) 5 states, 25 paying or grant-covered orgs; (3) 50 states. Then a 3-year funding plan: grants versus revenue,
with the arithmetic shown.

---

## 9. Questions the business AI must ask the owner first

1. Legal entity today, if any? Is there an existing nonprofit the project sits under, or could sit under?
2. Who owns the code and the product: the owner personally, or an organization?
3. Name: is there a brand name, or is it still "VA Bill Tracker"? (The sites are named per state.)
4. The owner's own organization: may it be named as the design partner in applications?
5. Founder bio for applications. (The owner writes this; don't guess any personal detail.)
6. Monthly spend today (AI tools, anything else).
7. Has anyone at DLAS been contacted yet? Any reply?
8. Which states matter most after VA and PA?
9. Is a paid product wanted at all, or a grant-funded free tool for nonprofits? (The vault has both ideas;
   no final decision.)

---

## 10. Deliverables (in this order)

1. **Competitor table + "where we win, where we lose"** (§5).
2. **Market sizing, VA and PA first**, every number sourced (§4).
3. **Data-rights memo**: the DLAS ask draft, counsel questions, and a launch-state recommendation (§6).
4. **Entity options memo** with a recommendation (§7).
5. **Grant pipeline spreadsheet**: funder, program, amount, deadline, eligibility, fit, source link (§7).
6. **Cost model + 3-year funding plan** (§8).
7. **One-pager** for funders and partner orgs.
8. **Grant narrative template**: problem, solution, proof (accuracy and trust numbers), team, budget, outcomes.
9. **Pitch deck outline** (10–12 slides) for later.
10. **Pricing proposal**: free / nonprofit / professional tiers, tested against competitor prices.
11. **Risk register**: data access withdrawn, legal, a single-founder bottleneck, a competitor copying features,
    a public accuracy failure. Each with likelihood, impact and the mitigation.

**Outcome metrics funders will ask for, and where they come from** (the engineering side can supply them on
request): accuracy against the official source per state; days clean without manual fixes; bills and members
covered; orgs and users active; hearings each org tracked; prediction replay accuracy.
