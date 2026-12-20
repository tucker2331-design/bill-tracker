---
tags: [audits, active, reliability, coverage, predictions, multistate]
updated: 2026-12-20
status: active
---

# ACTIVE — current codebase, modularity, and prediction audit

**Current baseline:** remote main `9c557a6` (December 20, 2026), fetched into an isolated clone. Shared local checkout is an older research branch with pre-existing edits; it is untouched by this implementation. Active other-agent PR #334 owns the legislator design, approved files, `LegislatorV6.tsx`, Vite design integration, and related data tests; avoid those files.

**Important correction:** the initial read-only review used stale local `origin/main` (`6dff405`, November 2). Current main has VA/PA/CA sites, NY engine, PA prediction research, Sheets quota retries (#271), shared subway (#272), census guards (#273), publish breakers and source registers. November-baseline changes were preserved in an isolated stash and are NOT applied as current fixes. Historical output JSONs remain diagnostics, not current production verdicts.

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
| F1 | P2 | `warroom_rules.members` allows NaN/out-of-range probabilities and aggregate/member inconsistencies. | Current parser-hardening candidate; add fault tests before a new state's calls are served. |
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
