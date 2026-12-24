---
tags: [architecture, text-intelligence, similarity, cross-state, rush, scoping]
updated: 2026-12-15
status: active
open_loop: CORPUS SOURCE CHANGED 2026-07-27 — LegiScan is OFF the plan (its free key requires a binding non-commercial + internal-use-only attestation that conflicts with monetization and cannot be edited after submission); replaced by Open States/Plural Open bulk JSON (full text, PUBLIC DOMAIN, no registration or survey). See [[knowledge/legiscan_terms]]. W2/W3/W4 are VA-only and need NO external corpus at all. RUSHED to front of line behind the counter. Owner decisions 2026-07-25 banked — LegiScan TEMPORARY (seam + exit criteria), ALL states (two-stage corpus design), historical depth YES (VA pre-2025 never via the API; legacylis CSV/text location UNLOCATED — probe flagged; LegiScan VA-historical is the no-conflict channel), companion tracker PROMOTED to a feature (progress + chamber-to-chamber drift; resolves the companion-sourcing unknown via sasts + our detector). Remaining owner blocker: the LegiScan key + terms check (dual-use with the NY oracle). Verify-at-key-time: whether dataset archives embed full texts or only doc_id references.
answers: how do we find similar bills
---

# Bill-text similarity — rush scoping (front of line after the counter)

> **Why rushed:** owner 2026-07-17 — *"a lobbyist informed me the bill text similarity identifier could be very
> helpful in the coming weeks — rush it in a restaurant way, not a sacrificing-quality way."* Front of the
> queue behind the counter. This page is the sufficient-scoping pass so the build is mechanical.

## CROSS-STATE SCAN — first real run, HB 1515 (2026-12-15)

Owner, on the War Room draft: *"swap the state comparisons of similar bills from diction to percentages similar and
make sure its actually scanning all 50 states or clarify which ones its cross refrencing."* Tool:
`tools/text_corpus/cross_state_scan.py` (manual workflow `cross_state_scan.yml`, run 49637346396).

**Coverage, proved by the run:** every Open States jurisdiction classified `state` — **56** (50 states, DC, Puerto
Rico, American Samoa, Guam, Northern Mariana Islands, US Virgin Islands) — searched for `"data center" moratorium`
and `"data center" rezoning`. 127 API requests. **79 bills found in 31 jurisdictions; 46 compared.** Not compared
(33): owner source rules 7 (PA ×3, CA ×1, VA pre-2025/2027 ×3), omnibus/budget bills over 30,000 words 9, state
text unavailable 17 (NC site 403 ×9, SSL ×2, timeout ×2, 404 ×1, unreadable PDF ×1, no text listed ×2; the
run's JSON names each). 7 + 9 + 17 = 33. Open States' `q` matches titles/abstracts, not full text — so a bill on the subject with an
unrelated title is not found; the phrases are the scope, and the page must say so.

**The finding: nothing anywhere is a copy.** Best match **14%** similar (Oklahoma SB 1488, South Carolina H 5526);
11 of 46 at 10% or more; **0** share an 8-word phrase with HB 1515 beyond 0.6%.

**The baseline that makes the % readable (measured, same day):** two UNRELATED Virginia 2026 bills (120–900
words, `.va_text_corpus/20261`, 163 pairs) are **median 10% similar, p90 16%, max 27%** — legal drafting shares its
function words. Companion pairs (the same bill filed in both chambers) are **78–100%**. So the scale has a floor:
**below ~27% is indistinguishable from unrelated text**; HB 1515's best cross-state match sits inside that noise.
Any page that shows "% similar" must show this baseline beside it, or 14% reads as a finding.

**Unit change (owner, 2026-12-15):** the War Room shows **% similar** (= 100 − `textdiff.difference_pct`), replacing
the words ("near-identical / substantially similar"). The 2026-07-27 "% different" rule was the same measure; the
owner chose the "similar" direction for this surface.

**Research note (internal; title-word match, so NOT for the lobbyist surface — Standard #3):** of the 79 bills, 36
carry "moratorium" in their title across 19 states. Drop Montana SB 239 (2019, a broadband property-tax moratorium)
and HB 1515's own 2027 carry-over record, and **34 other data-center moratorium bills remain. 0 passed a chamber**
(Open States `latest_passage_date` empty on all 34; Wisconsin's two "failed to pass" at adjournment, South Dakota
SB 232 tabled in committee). A structural version of this fact (bill subject codes, not title words) would be a
strong "Other states" line; it needs a subject source first.

**Open:** legislature party per row (owner 2026-09-23) is not sourced yet — left off rather than estimated.
Virginia 2027 prefiled bills (SB 843, SB 850 — data centers, moratorium) were found but not compared: the blob
text approval covers 2025/2026 only.

## OWNER DECISIONS 2026-09-23 — "Tried before", two halves, and statistical backing

**Now statistically justified for Virginia** by [[testing/room_memory]]: a room that killed an idea kills it
again ~80% of the time; one that cleared it, ~26% (exact title, OR 10.8) — and the effect is **~3× stronger in
the same committee** (OR 15.2 vs 5.5, p = 0.013). Measured on TITLES; re-run on TEXT before quoting it for text.

- **Layout (owner):** one War Room section, two halves — **Virginia** (this bill vs earlier VA text) and
  **Other states**. Rows sort by match strength; the calibrated thresholds above decide what shows by default,
  with *partial* behind "more". Mockup: https://claude.ai/artifact/77fFnunDuwuniiXVGMXhKq (v7, example rows).
- **Committee on every VA row**, and a short grey tag — `Same committee · 3×` — only where it applies (owner:
  *"something short… that appears where relevent so we dont scare away lobbyists"*).
- **Other states is a motivator, not a model.** Owner: measuring whether other states predict VA *"would require
  a extensive system of evaluation"*; the value is *"telling legislators that more moderate or even red states
  have passed a policy already."* **Design catch (P20c):** show the **party that controlled the legislature**
  that passed it — a sourced fact — never a label calling a state "red" or "moderate", which is a judgment.
- **Match words stay amber** — the one amber use P20b sanctions on the War Room (a similarity match is our
  probabilistic claim). Everything else on the page spends no colour.

**TERMS — CORRECTED same day:** the **Virginia half** runs on the LIS `LegislationText` API, which has no CSV equivalent and sits under the ToS §2 *personal and non-commercial* clause ([[knowledge/lis_tos_commercial_use]]) — the note below originally checked only Open States. Open States **metadata** (which states, outcomes, dates) is CC0 — clean
for commercial use. But the probe measured that Open States returns **links to bill text, not the text**; the
text lives on **each state's own website under that state's own terms**. So the text half is a per-state terms
question, and a politeness surface on 50 servers. **Deciding question, not yet answered:** does the Open States
**bulk JSON** embed full text? It sits behind the owner's login, so one manual download answers it.

## OWNER DECISIONS 2026-07-25 (supersede the open items below where they overlap)

1. **~~LegiScan = TEMPORARY~~ — REVERSED 2026-07-27, see [[knowledge/legiscan_terms]]. A licence attestation is not a swappable dependency; the corpus is now Open States (public domain, no attestation). The original reasoning is preserved below because the *seam* discipline it produced still applies to the new source.** Original owner proposal: *"Relying on LegiScan long-term is probably not the
   best idea — but at our limited, organization-specific scale it doesn't hurt to temporarily use it until we
   can establish an independent replacement… quietly outsourcing a small part of our backend so we can focus on
   the features that make our site stand out."* Banked as the decision, with the discipline that makes it safe:
   - **Seam requirement (Standard #6):** every LegiScan touch goes behind a `corpus_source` contract (fetcher +
     field map), exactly like the VA source seam — so the swap-out later is mechanical, never a rewrite.
   - **Exit criteria (either fires → replace that slice):** (a) **monetization** (the free tier is
     non-commercial — re-check terms the day we charge); (b) **native onboarding** — each state we ingest
     natively (the NY pattern) replaces its LegiScan slice one state at a time. No big-bang replacement needed.
   - **Dependency honesty:** it's an outage/limit/terms-change exposure on a NON-accuracy-path feature. The
     lobbyist-facing VA data never depends on it.
2. **States: ALL of them** — *"assuming it's free and sustainable, the more data the better."* Feasible within
   the free tier only with a two-stage design (see "corpus at 50-state scale" below); sustainability math inside.
3. **Historical depth: YES** — compare against other states' *past* sessions too, and Virginia's own history
   "to an extent" (the extent is exactly the LIS authorization rule — see the historical section below).
4. **Companion tracker promoted to a FEATURE** (not just calibration data): the companion bill's **progress +
   text-drift, chamber to chamber** (owner: *"think about how important that info is"*). Design below.

## The owner's question, answered first: is cross-state comparison impossible without full per-state datasets?

**Not impossible — but yes, you can only compare against text you HAVE.** The similarity math needs the other
state's bill text on our side. The good news is that does **NOT** mean building 50 state ingests:

| Corpus source | What it gives | Cost / terms | Verdict |
|---|---|---|---|
| ~~**LegiScan API**~~ | 50-state bills incl. full texts | free tier ~30k queries/mo — **but the key requires a BINDING, uneditable attestation of non-commercial + internal-use-only** | ❌ **REJECTED 2026-07-27** ([[knowledge/legiscan_terms]]): both required answers contradict this product's direction, and a licence attestation — unlike an API shape — cannot be swapped out behind a seam. |
| **Open States / Plural Open** | bulk per-session **JSON incl. FULL TEXT** (CSV variant is metadata-only), all 50 states + DC + PR | free, **public-domain dedication**, **no registration, no survey, no attestation** | ✅ **ADOPTED.** Verified 2026-07-27. Bulk-first also matches guardrail #1 far better than per-bill calls. We attribute voluntarily. |
| Per-state native APIs | deepest quality (our VA/NY pattern) | one integration per state | the LONG-term multi-state path — NOT a rush prerequisite |

**Solution shape:** one aggregator (Open States bulk JSON) gives the corpus for *any* target state now; native
ingests replace it state-by-state as we onboard them for real. Per the brain's standing rule
([[knowledge/lis_api_authorization]] §"onboarding state #2"): capture the aggregator's authorization terms as a
sibling knowledge page **before** the first pull.

## What is already confirmed on our side (probed live, 2026-07-17)
- **VA full text is structurally available, inline.** `LegislationVersion/GetLegislationVersionbyBillNumberAsync`
  (a route the worker ALREADY consumes) lists every version with `LegislationTextID`; then
  `LegislationText/GetLegislationTextByIDAsync` returns the **entire bill text** in `DraftText` (HTML; ~19 KB for
  a sample bill). Both public keys authenticate.
- **Bonus discovered in the payload:** the text embeds structural hyperlinks to every affected
  `law.lis.virginia.gov/vacode/§` section — the future "watch a CODE SECTION" feature (ideation B2) gets its
  substrate for free from the same ingest.
- **Ground truth for calibration exists in our own data:** VA House/Senate **companion pairs** (e.g. the
  HB463↔SB402 pattern) are known near-identical pairs — a labeled validation set for tuning and TESTING the
  similarity thresholds. Measure-first applies to the algorithm itself: thresholds are fit to labeled pairs,
  not chosen by feel.

## The corpus at 50-state scale (free AND sustainable — the design that makes "all of them" true)
Naively pulling every US bill text via per-text API calls (~130–180k bills/yr) blows the ~30k/month free tier in
week one. The sustainable shape, same philosophy as [[knowledge/lis_api_safety]] guardrail #1 (fetch less, cache
more):
1. **Bulk datasets first:** LegiScan publishes per-state, per-session **dataset archives** (`getDatasetList` →
   `getDataset`), refreshed weekly — one query returns a whole session's bill metadata. 50 states on a weekly
   check ≈ hundreds of queries/month, trivial. **⚠️ verify at key-time:** whether the archives embed full texts
   or only `doc_id` references (determines stage-2 volume; the docs are ambiguous and I will not assume).
2. **Metadata prefilter → selective text fetch:** shortlist candidates per VA bill on cheap fields (title,
   description, LegiScan's own `subjects`, and `sasts` links), THEN `getBillText` only the shortlist. Text
   fetches become proportional to *candidates*, not to the national corpus.
3. **Fetched text is cached forever ours** (append-only corpus store — the same store decision as
   [[architecture/roster_and_votes_ingestion]]'s votes: NOT Sheets). Re-fetch only on a version change.
4. If a hot use case needs *exhaustive* text coverage for specific states, those states get full pulls first —
   priority-by-need inside an all-states frame.

## Historical depth (owner: "not only recent — also historically; in Virginia's case, to an extent")
- **Other states' history: easy.** LegiScan datasets reach back ~2009–2011 for most states; the mockup's rows
  (TX 2025, CO 2024) were already historical. Same pipeline, older sessions.
- **Virginia's own history — the "extent" IS the authorization rule** ([[knowledge/lis_api_authorization]]):
  the LIS API toolset is authorized for **2025/2026 session data only**; the GA has not authorized pre-2025
  extraction *via that toolset*, and LIS's own instruction is to use **legacylis.virginia.gov CSV download**
  for older sessions. So: **2025/2026 VA text via the API (probe-confirmed, inline); pre-2025 NEVER via the
  API.** Probed legacylis (2026-07-25): the site is up, but its bulk CSV/download area is not linked from the
  homepage and the obvious paths 404 — **where its CSVs live, and whether they include full TEXT vs metadata
  only, is UNLOCATED — flagged, not assumed.** The no-conflict alternative for pre-2025 VA text: **LegiScan's
  own VA historical datasets** — using LegiScan's service under LegiScan's terms does not touch VA's API
  toolset, so it does not collide with the LIS rule (the rule governs extraction *with that toolset*, and
  legacylis remains the blessed native channel if/when its text location is found). When the GA authorizes
  older sessions on the new API ("you will be notified"), the native channel opens and supersedes.

## The companion tracker (owner-promoted feature — and it closes an open unknown)
The owner's point: a companion pair (HB463 ↔ SB402) is **two simultaneous paths to the same outcome**, and what
a lobbyist needs at a glance is (a) **where each copy is** and (b) **whether they are still the same bill** —
after crossover the versions drift, and the drift *is* the negotiation state: your carve-out surviving in one
chamber and not the other tells you whether a conference fight is coming and which chamber's version to defend.
- **Detection — TWO independent sources, and this RESOLVES the companion-sourcing unknown flagged in
  [[architecture/roster_and_votes_ingestion]]:** (1) **LegiScan's `sasts` (same-as) field** — structural
  companion linkage, free with the corpus; (2) **our own similarity core** — companions are near-identical
  same-session opposite-chamber pairs, so the detector finds them even where `sasts` is missing. Each validates
  the other (the reconciliation pattern).
- **Display (War Room bill workspace, LIS region):** the companion row grows from a bare link to: companion
  number + patron · **its current stage** (sourced) · **drift label** (derived → amber): *"in sync"* /
  *"diverged — Senate version dropped the private right of action"* (the drift summary is the version-diff
  substrate, B1). This is an OOUX related-object preview, exactly the pattern the page is built on.
- **Calibration note:** hand-label ~20 known 2026 companion pairs as ground truth FIRST (org knowledge), so the
  detector is *tested against* labels, not circularly generated from them; `sasts` provides an independent
  check set.

## W3 CALIBRATED ON REAL BILLS — 2026-07-27 (measured, not asserted)

Ground truth came from **our own data**: 388 cross-chamber same-title pairs in `Bill_Tracker` — real
House↔Senate companions, not invented examples. Fetched full text for a random **12 pairs (24 bills, 203
versions)** via the native VA scanner and compared richest-version to richest-version.

| Population | min | median | max |
|---|---|---|---|
| **known companion pairs** (n=12) | **0.857** | 0.991 | 1.000 |
| random cross-pairs (n=80) | 0.000 | 0.001 | **0.011** |

**Separation gap: +0.846.** Four pairs scored a perfect **1.000** — byte-identical after normalization, which
is exactly what a chamber-mirrored companion should be, and is direct evidence the normalizer is neither
lossy nor over-aggressive.

**What this licenses, and what it does not.** Any cut between ~0.02 and ~0.85 separates this sample perfectly,
so the exact threshold is not delicate — that insensitivity is itself the finding. Adopted with margin:
**near-identical ≥ 0.80**, **substantial 0.50–0.80**, **partial 0.15–0.50** (also consult containment, which
catches a small bill absorbed into an omnibus), **unrelated < 0.15**. **Honest limit: n=12 same-session VA
pairs.** Cross-STATE text will differ more (different drafting conventions, different code citations), so
these thresholds are validated for the VA companion case ONLY and must be re-measured before any cross-state
label ships.

**Backfill sizing, discovered in the same run:** 24 bills carried **203 versions** (~8.5 each), costing 227
requests. A full-session backfill is therefore ~3,645 bills → **≈35,000 requests**, which the scanner's
9,000-per-run cap deliberately refuses to do in one pass. That is the guard working: a backfill must be
chunked and paced across runs rather than hammering LIS in a single burst.

## The algorithm (quality path, deliberately boring)
1. **Normalize:** strip HTML/anchors, drop state-specific boilerplate (enacting clauses, numbering formats
   differ per state), lowercase, collapse whitespace. Normalization quality is 80% of similarity quality.
2. **Compare:** word n-gram **shingles → MinHash/LSH** for candidate retrieval at corpus scale, **Jaccard** on
   shingle sets for scoring; section-level alignment for the *partial* case (a bill lifting two sections from a
   model act). Standard, proven, cheap — the same family the model-legislation journalism projects used. No ML,
   no embeddings, nothing to hallucinate.
3. **Output: coarse labels ONLY** — `near-identical / substantial overlap / partial / loose` — per the P20b
   honesty rule ([[design/information_display]]); the fake-precise "94%" was already killed on the mockup.
   Labels are the **DERIVED** trust class → amber provisional chips in the Elsewhere zone (already designed).
4. **Where it runs: an offline batch tool + its own workflow** writing a similarity store — **never inside the
   calendar worker.** Zero contact with the accuracy path.

## Build order (after the counter PR; steps 1–3 have NO external dependency)
1. VA text ingest tool (version list → texts; conditional-fetch + cache per [[knowledge/lis_api_safety]]).
2. Similarity core (normalize/shingle/MinHash/Jaccard) — pure, offline, golden-tested.
3. **Calibrate + prove on companion pairs** (known-same) vs random bill pairs (known-different); publish the
   separation in the PR. If the labels can't cleanly separate known-same from known-different, we say so and stop.
4. Corpus pull for the owner's target states via LegiScan (needs the key + terms page).
5. Surface: the War Room **Elsewhere** zone as mocked (amber chips, coarse words, source named per row).

## Deliberately OUT of the rush (recorded so the line holds)
- Version-to-version **redline diffing** (B1) — same ingest, different feature; next in line, not this PR.
- Code-section watch (B2) — substrate lands free, feature later.
- Any similarity-driven *prediction* — that's [[ideas/predictive_lane]] Tier 3, gated on the calibration harness.

See also [[ideas/lobbyist_jtbd_ideation]] §B4/§B5, [[design/object_page_patterns]] §5b (derived class),
[[architecture/roster_and_votes_ingestion]] (sibling ingest scoping), [[ideas/moat_and_competition]].
