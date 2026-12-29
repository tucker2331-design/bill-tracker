---
tags: [audits, active, reliability, coverage, predictions, multistate]
updated: 2026-12-29
status: archived
answers: what did the December 2026 code review by the other agent find | what has been checked in Pennsylvania's data feed
---

# ACTIVE — current codebase, modularity, and prediction audit

> **Closed 2026-12-29.** PR #336, which carried its fixes, merged December 20. Its open work lives elsewhere now: Pennsylvania's member calls ([[ideas/state_baseline_parity]]), Virginia's same-day actions ([[state/open_anti_patterns]] #22), the
> 2027 forecasts ([[testing/forecast_log]]). The word ACTIVE in the title is the December one.

**Current baseline:** remote main `9c557a6` (December 20, 2026), fetched into an isolated clone. Shared local checkout is an older research branch with pre-existing edits; it is untouched by this implementation. Other-agent PR #334 subsequently merged as `3d6a8a5`; this branch was rebased over it, preserving its implementation and log entry.

**Important correction:** the initial read-only review used stale local `origin/main` (`6dff405`, November 2). Current main has VA/PA/CA sites, NY engine, PA prediction research, Sheets quota retries (#271), shared subway (#272), census guards (#273), publish breakers and source registers. November-baseline changes were preserved in an isolated stash and are NOT applied as current fixes. Historical output JSONs remain diagnostics, not current production verdicts.


## Execution ledger — what is actually delivered

| Work | Status |
|---|---|
| Four-perspective recommendation memo + state-specific implementation map | Saved in brain and pushed in PR #336 |
| Native session keys; failed-alert retention; malformed served-call validation | Implemented, tested, pushed |
| PA truncated bulk archive protection | Implemented, tested, pushed |
| Approved UI #7 date vocabulary + legislative timezone boundary | Implemented, all three builds and pixel check pass, pushed |
| VA VOTE.CSV publication-stamp liveness | Implemented independently of HISTORY, tested, pushed; content freshness still open |
| PA chronological/source-ID coverage experiments | Executed and result JSONs pushed; not served live |
| Live PA calls | Still open: validate actual upcoming roster, first-event state, source age and native session/chamber keys before serving |
| VA 2027 frozen arms | Wait for 2027 first votes; do not manufacture future labels or change frozen code/cutoff |
| Same-day VA richer signal | Join/readiness audit executed; chronology must be proven before model fitting/serving |
| Remaining content referees, UI findings, naming, rollover, NY | Still queued; no completion claim |
| Production release | PR only; Cloudflare CA branch-build failure unresolved, dashboard login unavailable. Do not treat local tests as deployment proof. |

## Execution queue actually assigned to this agent

1. PA member calls: live permitted source, a cutoff frozen on an earlier session, a served-calls tab, and the PA War Room integration.
2. VA coverage: preserve the existing cutoff (owner rejected lowering it); score frozen 2027 arms when votes exist; re-test same-day room signals on corrected venue rows.
3. Content liveness referees + VOTE.CSV, carried-bill classes, naming phase 2, PA rollover (owner source URL), NY site.
4. Approved UI standardization #1–9/#11–12. #10 paused; #13 placement declined. Legislator design changes remain with the other agent, except the separately approved width amendment.

## Confirmed concerns on current main

| ID | Priority | Evidence | State / disposition |
|---|---|---|---|
| M1 | P1 | `web/src/data/gviz.ts` accepts only a five-digit LIS session, rewriting PA `2025_0` and CA native session codes into inferred VA-style years. Team records then disagree with backend alert keys. | Current bug; fix underway. Preserve the authoritative native session as an opaque ID. Existing wrong-key records require a read-only census before any migration. |
| R1 | P2 | `bill_tracker.flush_alerts_to_metrics_history` still clears its alert buffer in `finally` after an exhausted append failure. | Current bug. Existing quota retries do not remove the need to retain failed-to-persist alerts. |
| P1 | P1 | PA research `pa_batch3.t_first_vote` includes undated final co-sponsors, actual motion kind, and actual first-vote committee/floor context in the full model. `prior()` shrinks against `A[col].mean()` over the full corpus, including later sessions. | Research/display boundary: the 89.2% / 97.7%-on-top-two-thirds result cannot be treated as a validated prospective model without removing unavailable-at-decision inputs and re-testing. Do not serve these claims unqualified. |
| P2 | P1 | PA `t_first_vote` picks the first event by sorting day-level dates and `groupby.first`; equal-date events have no proven sequence. It defines first vote per bill AND chamber, unlike VA's first-vote unit. | Preserve state-specific target definition and exclude ambiguous ties unless the source supplies order. |
| P3 | P2 | PA historical voter IDs are often absent. Research resolves names to sponsor rolls; production legislator stats instead uses a structural person-ID bridge and withholds incomplete sessions. | Audit collision and denominator differences before reusing either loader for member calls. Raw export missing-ID counts do NOT equal unresolved counts after the research resolver. |
| P4 | P2 | `guaranteed_calls.py` exact-binomial bounds assume independent trials; ballots within one bill cluster. | Do not describe a ballot-level bound as a universal next-session guarantee. Use bill-cluster diagnostics and explicit drift limits; keep frozen specs unchanged. |
| F1 | Fixed in PR #336 | `warroom_rules.members` accepted invalid probabilities and aggregate/member inconsistencies. | Reader now rejects malformed whole rows and duplicate keys; 29 rule regressions pass. |
| F2 | Checked | `warroom.ts` now caches per refresh epoch and keeps a last-good read after failure. | Earlier page-lifetime concern is already fixed on current main. Audit remaining last-good age/session behavior before PA activation. |

## Measured local diagnostics

Owner-provided PA exports: six ZIPs, 26,146 bills, 22,909 vote events, 2,104,407 ballot rows. Five regular sessions match the PA research inputs; special 2023–24 is separate. Raw IDs are entirely absent in 2017–18 and 2019–20; later gaps and 91 duplicate vote/member keys in 2021–22 require reconciliation. Export organization classes are chamber-level, while PA research recognizes committee events from explicit motion labels; that distinction is INTERNAL parsing, not a structural source contract for the live product.

VA corrected-venue arm C cache reproduces the recorded baseline: 14,096 of 22,163 called, 710 wrong. Threshold-only exploration demonstrates a tradeoff, not same-reliability improvement; it will NOT be adopted (current READY explicitly preserves cutoff .31). The proper next experiment is same-day signals on corrected rows, with whole-bill splits and source-backed chronology.

## Verification and limits

The stale-baseline isolated work passed 43 offline Python suites, worker functional tests and VA/PA builds, but those results are NOT verification of current main. Current-main checks will be logged separately. No model has been published, no frozen artifact edited, no live worker dispatched, and no production database modified.

Source diligence: Open States bulk data and people license/terms reviewed December 20 (public-domain dedication; respect service limits, no implied endorsement). PA official data page re-read; bulk ZIPs and RSS remain the permitted collection route. LIS developers page returned only an app shell: no renewed legal/authorization claim is inferred from that shell. Use the existing stricter authorization gate pending a verifiable terms review.

Related: [[architecture/state_source_register]] · [[workflow/the_machine]] · [[testing/pa_replication]] · [[testing/first_vote]]

## State portability inventory

See [[audits/STATE_BOUNDARIES_AND_ONBOARDING]] for code locations, state-specific rules and onboarding tests. Especially: native session keys, PA per-chamber prediction targets, VA-only calls codec, actual ballot versus legal passage threshold, PA Senate election parity, CA daily timing/timezone, and separate NY calendar scope.

## Current-main validation (December 20)

VA, PA and CA production builds pass. Native-session regressions (8), bill-outcome/ledger fault-injection tests, state contract tests, PA intake and CA intake tests pass. Mechanical staged pre-push audit passes. Lint exposed two existing React Fast Refresh export errors in `web/src/views/Legislator.tsx` (lines 30/35); this branch does not edit that file or the other agent's legislator work. New session helper was corrected to satisfy its lint rule. Build tooling came from existing local dependencies, so CI's clean lockfile install remains the authoritative dependency verification.

## Executed follow-up research and audits

`tools/coverage/pa_prospective_baseline.py` runs locally against the owner's five regular-session Open States ZIPs. Fixed smoothing, strictly earlier-day history, no actual motion/venue/final co-sponsor features; exact normalized names remain research-only. 2023 chooses each confidence cutoff; 2025 applies it unchanged. Four fault tests prove same-day exclusion, future-label invariance, prior-day updates and PA legislative-day timezone handling. Full results: `docs/testing/pa_prospective_baseline_2026-12-20.json`.

| PA variant | 2023-selected edge | 2025 calls / eligible ballots | Accuracy called |
|---|---:|---:|---:|
| Member prior | .22 | 15,066 / 20,792 (72.5%) | 95.30% |
| Member/sponsor blend | .29 | 11,738 / 20,792 (56.5%) | 95.93% |
| Member/sponsor/pair blend | .30 | 12,773 / 20,792 (61.4%) | 96.49% |
| Sponsor prior | no qualifying cutoff | 0 | abstains |

These are conditional research results, **not an improvement claim against the original model's different cohort**. 2025 has 1,498 first-bill/chamber units; 529 have ambiguous earliest-day events and are excluded. Surviving binary targets are overwhelmingly committee votes (20,590/20,792); floor coverage is inadequate for a general claim. 2017 has no organization table and contributes no known-chamber events. Whole-bill bootstrap intervals are in the JSON. The richer variants still use undated primary-sponsor exports; the member-only variant avoids that input. Actual event membership is a retrospective target, not a validated live roster. Production identity/roster/freshness contracts must precede serving.

Current structural CI list: 23 suites pass locally. Worker functional audit: all nine `worker/test_*.mjs` suites pass, including state dispatch isolation, Sheets, session, contacts, team and auth behavior. NY/source-policy suites: 77 pass in an isolated environment with declared requirements. This tests functional correctness; no production endpoint is modified.

Additional state-specific concern: scheduled NY workflow and engine defaults remain pinned to `2025` (`ny_bill_tracker.yml`, `ny_bill_tracker.py`). A January 2027 source-backed rollover must update/discover the native session without silently reading the completed term. This is separate from PA's owner-supplied future CSV URL requirement and from VA annual LIS discovery.

Frontend date boundary finding (fixed on this branch): `WarRoom.tsx` calculates today/week using the viewer's local `Date`, while the backend's state clock is explicit (CA Los Angeles, VA/PA New York). A traveler can see a different legislative-day bucket near midnight. Fix adds a frontend timezone contract and shared legislative-day helper; date display locale and legislative timezone are separate concerns. Do not globally force all states to Eastern time.

### PA explicit-source-ID experiment

The same earlier-day replay was repeated with only explicit Open States `voter_id` and primary-sponsor `person_id` keys, never name matching. Result file: `docs/testing/pa_structural_id_baseline_2026-12-20.json`.

| Variant | 2023-selected edge | 2025 calls / identified targets | Accuracy called |
|---|---:|---:|---:|
| Member prior | .30 | 12,222 / 20,791 (58.8%) | 97.40% |
| Sponsor prior | .48 | 1,496 / 20,791 (7.2%) | 96.32% |
| Member/sponsor blend | .32 | 8,955 / 20,791 (43.1%) | 96.20% |
| Pair blend | .30 | 12,215 / 20,791 (58.8%) | 96.49% |

The member-only candidate's whole-bill bootstrap accuracy interval is 96.86–97.88%. It avoids the undated sponsor input entirely. One eligible 2025 target lacks a voter ID (20,792 including that abstention); older sessions have much worse ID gaps and the report counts them. This is a promising **production-compatible identity direction**, not a completed live service: next prove the upcoming roster, first-event state, session/chamber key, source freshness and issuance time. The original 97.7%-on-two-thirds research figure and this 97.4%-on-58.8% use different cohorts and cannot be ranked as direct improvements. No frozen VA cutoff or served call changed.

## Runtime sustainability audit

26 workflow files pin Python 3.10; baseline main had two pinning Node 20 (`structural_tests.yml`, `design_match.yml`). At the December 20 audit date both are end-of-life: [Python's supported-version table](https://devguide.python.org/versions/) lists 3.10 EOL October 1, 2026; [Node's release table](https://nodejs.org/en/about/previous-releases) lists v20 EOL. Local system Python 3.9 also emits dependency EOL/LibreSSL warnings. This is support/security maintenance debt, distinct from a reproduced app defect.

Move frontend CI to a supported LTS already exercised by these builds (Node 24). Plan Python migration per workload: pure structural/source checks and live ingestion first; numerical/frozen experiments require pinned dependencies and exact replay comparison before changing their runtime. A blanket upgrade could invalidate stored pickles or the frozen forward-test reproducibility contract. Preserve frozen artifacts and explicitly record any environment pin exception with its retirement date.

## Live deployment and rendered-design audit

December 20 read-only `site_probe.py`: all six checks pass (site + deployment for VA, PA, CA). VA serves main `3d6a8a5`; PA/CA serve main ancestor `f55b9ff` with no newer applicable site changes. Assets, security headers, unauthenticated 401, deep links and district JSON verified. No private data is exposed by this probe and no writes occur. Public endpoint health does not prove the authenticated data's semantic accuracy.

After shared date changes, every frontend golden command passes. VA/PA/CA builds and changed-file lint pass. Approved legislator v7 is pixel-identical at 1440, 1180 and 390 widths (zero pixels different). UI standardization #7 is implemented in PR #336; other UI findings remain queued. Node 24 is now selected for the two frontend CI workflows; Python migration remains open.

### PA feed integrity fix

`states/openstates_csv.py` now rejects PK-prefixed truncated ZIPs before cache replacement and serializes same-process downloads. PA member-stat regressions verify the last valid cached archive survives. No additional external feed was introduced. Existing daily current-session download in `pa_legislators.py` is a reuse path for PA calls: a separate manual-refresh downloader is unnecessary, but vote-content progression still needs its own liveness check.

### VA vote-feed publication check — queued item implemented

The calendar worker's conditional VOTE.CSV read was gated by nonempty HISTORY. It now runs independently and publishes `vote_blob_age_min`; stale, missing or future source stamps create an explicit Health alert. `feed_liveness.vote_stamp` tests fresh empty-session headers, stale/missing/future stamps, and the exact two-day boundary. A scope regression ensures the fetch stays outside the nonempty-HISTORY branch. Worker output logic version bumped so incremental caches do not hide the new behavior. Source register updated; content progression remains open.

## VA same-day signal — corrected-venue readiness census

Executed `tools/coverage/va_sameday_readiness.py` against trusted corrected-venue caches and committed authorized 2025/2026 CSVs; no network, no fitting and no calls issued. Full counters: `docs/testing/va_sameday_readiness_2026-12-20.json`.

| Year | First-vote ballots | Unique bill/day/count join | Current abstentions | Abstentions with a proxy-earlier room event |
|---|---:|---:|---:|---:|
| 2025 | 17,553 | 14,140 | 7,258 | 5,494 |
| 2026 | 22,163 | 20,668 | 8,067 | 6,810 |

**These are possible evidence opportunities, not recovered calls or validated accuracy.** Full modern room prefixes include five digits (`H01001V…`); an initial diagnostic capped the root at four digits and understated opportunity (3,899 in 2026), corrected before publication. Do not bake legacy room-ID width into a state-neutral key. Nonunique history/target joins and anomalous room ballot counts are excluded; duplicate source IDs are checked (none in these inputs).

The old `first_vote_sameday.py` randomly split ballots from the same bill across folds and matched multiple same-day votes by choosing minimum sequence. It cannot validate a live same-day arm. Next: independently prove within-day source order, then evaluate a richer signal using earlier-session fitting and whole-bill grouping on corrected venues. An ID suffix is only an order proxy; even its retrospective usefulness does not establish that it was available live before the target vote. VA .31 cutoff stays unchanged; frozen 2027 code/spec files remain untouched.

## Release and continuation notes

All changes are on PR #336, not merged. GitHub CI passed at both `c24243a` and feed-guard head `d9224a4`, including clean build, golden/structural/NY/source-policy tests, types/security scans and design-match. Later documentation/research commit checks must still be read at their own head. Cloudflare CA's branch build failed, exposing only a build link through GitHub. Dashboard access reaches a sign-in screen; no credentials or terms were entered/accepted. Resolve that diagnostic before release. Local live-site probe passed for all three current main deployments; it does not verify deployment of this PR.

Next execution priority remains live PA calls: reuse the existing daily permitted Open States bulk fetch, validate source-ID bridge to upcoming committee members and first-vote/session/chamber scope, freeze a prospective model contract, then serve with explicit age/abstention gates. The member-prior source-ID experiment is a candidate, not authorization to relabel the old richer research model's result as prospective. Other approved UI tasks remain in READY; #7 is implemented. Content referees, PA future export URL, NY rollover/site, and naming phase 2 remain open.
