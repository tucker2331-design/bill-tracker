---
tags: [audits, product, recommendations, design, marketing, lobbying, training]
updated: 2026-12-20
status: active
answers: what did a designer, marketer, lobbyist and trainer recommend for the product
---

> **Baseline correction:** this memo's initial observations used the older local November 2 main. Actual remote main on December 20 is `9c557a6`; it already includes three live state sites, retries, subway/census guards and PA research. Treat implementation/status claims below as historical observations. Current verified findings live in [[audits/ACTIVE_CODEBASE_AND_PREDICTION_AUDIT]]. The four-perspective recommendations remain advisory; they do not replace owner-approved designs or authorize changes to frozen artifacts.

# Bill Tracker — recommendation memo from four perspectives

**To:** Tucker Ward and the Bill Tracker development team
**From:** Codex, synthesizing the requested design, marketing, chief lobbyist, and youth advocacy trainer perspectives
**Date:** December 20, 2026
**Disposition:** Recommendations for consideration. This memo does not approve implementation, claim a queue item, or replace existing owner decisions.

## Executive recommendation

Make the next milestone a demonstrated, reliable team workflow during live legislative activity: find a bill, verify its next proceeding, inspect the relevant committee, review the team's position and contact history, and record new information. Much of that application is built. The remaining challenge is establishing which capabilities are configured, operating, and proven under session conditions.

The project has a coherent identity: a legislative workspace for organizations that advocate for their own agenda. Its strongest design principle is keeping official records, model estimates, and organization-entered information distinct. Its strongest potential commercial advantage is the combination of reliable legislative observation and a team's accumulated working history. Both depend on a dependable daily experience.

## Evidence and limits

The review followed the AI Brains/Bill Tracker link into the repository and examined its brain, relevant code, and recorded Git history. The open checkout was `claude/member-explanations` at `f312812`, with pre-existing edits. The newer locally recorded `origin/main` was `6dff405`, dated November 2, 2026. Main includes significant work absent from the open research branch: team positions, contact logs, private-app controls, served War Room calls, the v9 redesign, and Pennsylvania screens.

Live-site access and remote repository checks did not establish a newer production state. This is a review of available evidence, not a December 20 production-health certification. Historical accuracy milestones are documented results, not fresh measurements performed for this memo. The four perspectives below are analytical lenses, not reports from four independently consulted experts.

## 1. Design perspective — make the meaning of each screen and number unmistakable

Keep the division between official bill information and the War Room. Search and bill details establish the legislative record; the War Room adds the organization's position, working history, and explicitly identified forecasts. The subway visualization is a sound choice because its crossing tracks explain crossover rather than merely decorating the process. Continue the shared, configurable chamber-map work while respecting states that have different procedures.

The most important interface improvement is distinguishing uncertainty by cause. A low-confidence forecast, an unpublished prediction dataset, an unscheduled hearing, and a failed schedule retrieval are different states. The inspected member-call code uses “can't call” for both abstention and absent data, with explanatory text. Test whether users notice and understand that distinction; use separate wording for missing data if they do not.

Review the War Room's ordering explanation. Its “least likely to pass first” ordering is based on the shortfall in confidently called yes votes, followed by called no and uncalled counts. That is a forecasted vote gap, not a calibrated passage probability or an organization's priority. Label the actual calculation accurately. Consider a later owner-reviewed priority control so imminent deadlines and organizational importance can be considered without silently turning a model ranking into marching orders.

Retain calm visual hierarchy, restrained color, counts with denominators, and progressive disclosure of evidence. Evaluate these choices on a phone, especially the visible separation between official facts and team-entered information. The available records do not establish a complete authenticated mobile usability pass.

**Acceptance evidence:** users can distinguish official fact, forecast, and team note; tell missing data from model uncertainty; explain the list order correctly; and complete the core workflow on a narrow screen.

## 2. Marketing perspective — sell a concrete daily benefit and publish bounded proof

Lead with a promise a prospective user can immediately understand: “Keep your organization's bills, hearings, positions, and contact history together—with visible evidence behind the information.” The multi-state operating-system vision can explain the longer-term ambition after the immediate value is clear.

The project's own moat analysis correctly distinguishes reproducible public records from harder-to-recreate observation history and organization-specific working memory. Treat those as potential advantages whose value must be demonstrated through sustained use. Measure whether teams return, retain useful contact history, and spend less time reconstructing the situation across multiple sources.

Resolve the mismatch between shared team data and personal tracking. In the inspected main-branch code, positions and contact records are shared but stars remain in browser localStorage. A coordinator and another team member may therefore mean different things by “our bills.” Define personal tracking versus the team's portfolio explicitly before marketing the application as a shared organizational command center.

Publish prediction accuracy together with coverage and evaluation context. The recorded served 2026 replay made 14,092 calls among 22,163 ballots, with 13,393 correct and 8,071 uncalled. It is a historical replay, not a verified live-session result. Earlier results were superseded after venue labels were found to leak outcome information. The served replay also records a small mismatch against frozen expected output. Explain that mismatch before using this replay as a public proof point; retire superseded figures wherever they appear.

Keep commercial-source permissions on the existing decision list. This memo makes no new legal determination and does not reverify competitor prices or terms.

**Acceptance evidence:** an unfamiliar user can describe the product's practical benefit; shared-versus-personal tracking is clear; and every public performance claim includes its date, population, coverage, and relevant limitations.

## 3. Chief lobbyist perspective — prove the complete operational loop

Prioritize the sequence from a bill's current location to its next published proceeding, relevant committee, team position, prior contact, and new factual record. Hearing times and changes must arrive reliably enough for that workflow to be useful. Forecast improvements cannot compensate for a stale schedule or a missing action.

Keep bill-fate analysis separate from member-vote analysis. A bill may never receive a decisive roll call, be withdrawn, be incorporated, or miss a deadline. A model of individual ballots answers a narrower question. The separate fate research addresses that distinction and should not be merged into a single unqualified “chance of passing.”

Separate a recorded commitment from a favorable conversation or a predicted yes. A commitment needs attribution, date, bill, and the proceeding to which it applies. Neither contact tone nor a model output is a pledge. The September personal-brain coding handoff already describes an owner-approved commitment-check concept; reconcile it against newer implementation before treating it as new scope or scheduling it.

The inspected implementation establishes positions and contact records more clearly than shared assignments, follow-up ownership, or commitments. Evaluate whether the current log lets the team reliably answer who last handled an item and what still needs follow-up. Any expansion should preserve attribution and the boundary between official records and organization assertions.

**Acceptance evidence:** the team can reconstruct a bill's current operational situation without hunting through disconnected notes, and no forecast or friendly response is displayed as a confirmed commitment.

## 4. Youth advocacy trainer perspective — teach interpretation without diminishing the user

Preserve the owner's distinction: volunteers may be inexperienced in lobbying, not unintelligent. Provide professional information with enough context to interpret it. Avoid turning the interface into an automated strategist or replacing source evidence with persuasive generated prose.

Use neutral civic-process tasks to evaluate learnability. A new user should be able to identify the responsible chamber and committee, locate the next published proceeding and its source, distinguish an official vote from a forecast or team note, record a factual note with attribution and date, and recognize missing or stale information.

Use contextual explanations for unfamiliar procedural concepts and clear recovery when information is absent. Any plain-language translation layer should follow the project's existing requirement for structural coverage and an honest absent state; do not revive the earlier text-matching approach without resolving its known weaknesses.

For the hallway use case, verify readable text, usable touch controls, accessible labels, and clear save confirmation. Assess whether the experience helps someone carry out and document an ordinary task accurately on a phone. Training success is independent completion with correct interpretation, not merely viewing a tutorial.

**Acceptance evidence:** new users complete the neutral tasks accurately, explain where the information came from, and know when to seek clarification rather than treating an estimate as fact.

## Recommended sequence — subject to current ownership and owner decisions

| Order | Work | Evidence required before calling it complete |
|---|---|---|
| 1 | Worker resilience and delivered freshness | Sheets quota failures are handled; publishing failures preserve visible alerts/heartbeats; the merged Cloudflare tick mechanism is configured and its execution verified. |
| 2 | Source-to-output coverage checks | Remaining PA committee/agency, action-shortening, action-location, outcome-vocabulary, and empty-meeting buckets are reconciled against their source inputs. |
| 3 | Deployment completion | Private data access, team/service-account configuration, contact migrations, and optional Slack configuration are verified in the actual environment. |
| 4 | Coherent shared workflow | Personal stars and team portfolio are clearly distinguished; uncertainty and ranking labels reflect their real meaning; remaining coordination needs are scoped. |
| 5 | Session proof | Rollover, populated PA meeting/bill joins, Change Ledger integration, and preregistered prediction evaluations are validated as their data becomes available. |
| 6 | Adoption and positioning evidence | Representative users complete the core workflow; repeat use and practical time savings support the product promise. |

These are recommendations synthesized from recorded residuals, not newly assigned work. Do not duplicate an active agent's task or execute an owner-gated item based on this table.

## Brain maintenance and handoff

Reconcile contradictory status statements before relying on the older backlog. Even the newer main-branch status still contains obsolete statements that routing, write paths, and the redesign remain unbuilt. Resolve each against code, dated records, and current ownership; preserve historical decisions as history. Do not overwrite the live queue with this memo.

The owner subsequently identified `docs/state/current_status.md` → `READY` as the intended execution queue. Use that section rather than looking for a separate Codex-named assignment. Its newer locally recorded main-branch version starts with Sheets 429/heartbeat resilience, followed by Virginia's shared subway migration and the census guards. The first item contains both ready engineering work and separate owner-gated configuration/design decisions. The shared checkout's older version instead starts with research residuals. Check the applicable revision and overlapping work before implementation; neither the older VA queue nor the September handoff establishes current ownership.

## Source map

- [[state/current_status]] and [[state/va_build_queue]] — recorded status and backlog; contains stale sections requiring reconciliation.
- [[log]] — dated implementation history; newer main-branch entries through November 2 were read via Git without switching the shared checkout.
- [[ideas/product_identity]], [[ideas/product_vision]], [[ideas/moat_and_competition]], [[ideas/lobbyist_jtbd_ideation]] — intent, audience, owner decisions, and commercial hypotheses.
- [[design/information_display]], [[design/dashboard_and_visual_language]], [[design/pipeline_brief]] — design principles and pipeline decisions.
- [[testing/first_vote]], [[testing/bill_fate]], [[testing/what_we_left_off]] — research, corrections, abstention, and evaluation limitations.
- Main-branch source at `6dff405`: `web/src/views/WarRoom.tsx`, `WarRoomBill.tsx`, `web/src/components/MemberCalls.tsx`, `web/src/state/tracking.ts`, and `worker/index.js`.
- Personal Brain: `10 Professional/career/bill_tracker_code_handoff.md` (September 24; historical handoff, not a fresh assignment).
