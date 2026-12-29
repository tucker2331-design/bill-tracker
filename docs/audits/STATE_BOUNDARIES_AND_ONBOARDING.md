---
tags: [audits, architecture, multistate, onboarding]
updated: 2026-12-20
status: active
answers: checklist for adding a new state | which code is shared and which belongs to one state
---

# State boundaries — where specific code belongs

Audit baseline: main `9c557a6`. Owner request: prevent state-specific assumptions becoming shared bugs. This is a code inventory and onboarding checklist, not a claim that every state's legal rules have been independently verified. See [[audits/ACTIVE_CODEBASE_AND_PREDICTION_AUDIT]] for confirmed defects and queue status.

## The existing boundary

| Concern | Shared contract / consumer | State-specific implementation and required validation |
|---|---|---|
| Session identity | `states/base.py`, `web/src/data/gviz.ts`, team/tracking keys | VA `20271`; PA `2025_0`, special `2023_1`; CA `20252026`. IDs are opaque. Preserve state AND full native session in joins, persistence, caches and URLs. An annual/biennial label is not an identity codec. Native-session reader fix is implemented and tested in PR #336. Never migrate persisted keys by guessing. |
| Session discovery and rollover | Adapter interface, source register | `states/va_lis.py`, `pa_adapter.py`, `ca_adapter.py`; NY separate engine. Session discovery does not prove the new session's vote export, roster, elections, histories or frozen model are available. Test these independently. |
| Chamber / bill type | `StateConfig.chambers`, `two_chamber_bill_re`, frontend `billIdPattern` | `states/{va,pa,ca}.py` and `web/src/states/{va,pa,ca}.ts`. CA lower chamber is Assembly; HR originates there. PA HR/SR adoption is terminal in one chamber. Do not use first-character H/S or a generic HB/SB validator outside its contract. |
| Lifecycle and deadlines | `Stage`, `pipeline_rules.ts`, outcome vocabulary | VA annual crossover; PA no crossover deadline, plus concurrence; CA house-of-origin deadline, concurrence and chaptering. Per-session dates belong in state configuration sourced from that legislature. Do not treat inactivity as death or a universal carryover rule. |
| Carryover | `bill_tracker.py` provenance; adapter outcome fields | VA currently resolves simultaneous carried/failed flags to dead by explicit owner decision. That resolution and display wording are VA evidence, not a national rule. PA's pending-between-years behavior differs. Preserve original flags and provenance. |
| Event time / room | Calendar contract and evidence | VA `calendar_worker.py`, `structural_router.py`, `states/va_lis.py`; PA `pa_calendar.py`; CA `ca_calendar.py`; NY calendar contract remains separate. Referral destination is not meeting venue. Meeting held, notice published, action dated and vote recorded are distinct clocks. A date alone supplies no within-day order. |
| Source rhythm | `cadence.py`, `sourceMinIntervalHours`, Health | CA daily pubinfo cannot support an hourly freshness promise. PA hourly bulk rebuild does not mean every field updates hourly. VA events and HISTORY.CSV have different liveness. Distinguish transport stamp, content progression, expected legislative activity and model feed freshness. |
| Geography / dates | `StateConfig.timezone`, district exporter, date display | CA Los Angeles; VA/PA New York. Frontend and Python timezones now have a parity check; `data/dates.ts` supplies legislative-day keys. UTC job windows are not local legislative dates. District vintage, redistricting and chamber boundaries need state/session validation; never use a current map for an old legislator without an effective-date rule. |
| People / tenure | `states/members.py`, `legislators/*`, `legislator_detail.ts` | PA IDs joined through source links; VA native member IDs; Open States historical/current memberships differ. Party, chamber, district, leadership and committee memberships are time-dependent. PA Senate electoral parity is state-specific (`LegislatorPageWords.byParity`); do not infer tenure from election cycle. |
| Source rights / access | `states/source_register.json`, source fetch guards | `pa_fetch.py`: bulk/RSS only, hourly limit and halt statuses; CA bulk only; VA authorized session gate; NY OpenLeg key and scoped endpoints. A permitted host is not permission for every path. No challenge bypass, session-gate bypass or inferred license expansion. |
| Dispatch and storage | Worker state binding, workflow concurrency | `worker/ticks.js` explicitly VA-only, already protected; `wrangler*.toml` separate state resources. New state must not dispatch VA jobs or default to VA sheet/KV/database. NY requires its own workbook explicitly. Test absent/mismatched bindings. |
| Prediction target | Shared rendered calls schema only | `tools/calibration/serve_calls.py` is VA frozen replay, not a generic predictor. `pa/pa_batch3.py` first vote is per bill AND chamber; VA target/venue rules differ. Committee/floor, procedural/final, quorum and availability are separate dimensions. New state requires an explicit target and population denominator. |
| Passing threshold | `BillCalls.yesNeeded`, War Room ranking | VA serving currently computes `n // 2 + 1` from modeled ballots. This is a display calculation, not a verified constitutional passage rule for every motion. Full membership, members present, abstentions, vacancies, ties and supermajorities can change the denominator. Do not port this rule to PA/CA. Render an unknown threshold until supplied by a proven source/rule. |
| Prediction session join | `warroom_rules.callsFor` | Current VA-only `YYYY1 -> YYYY` mapping intentionally rejects specials. PA needs its own explicit mapping, and chamber dimension where two calls exist for one bill. Simply enabling `features.predictions` would not make PA correct. |
| Feature switches | `web/src/states/types.ts` | Capability flags gate screens, not data correctness. Enabling a screen requires source, read authorization, freshness, abstention and representative fixture checks; don't inherit VA permissions or explanatory copy. |

## Coverage and model portability gates

1. Define what is being predicted and when the prediction would be issued. Availability of the actual first-vote room, roster or motion cannot be inferred merely because it appears in the final historical export.
2. Fix a stable identity bridge. Report missing source IDs, unresolved people, ambiguous matches, excluded events and no-history members separately. A name-resolved research estimate cannot silently become the production ID bridge.
3. Preserve full state/session/bill/chamber/event keys. Special sessions are separate; names and bill numbers repeat. Check duplicate source events before training or counting.
4. Replay chronologically. Same-day outcomes are unavailable without proven ordering; never randomly split ballots from one roll call across train/test. Training labels must have been available by the fitting date, not simply belong to an earlier bill introduction year.
5. Fit preprocessing, priors, thresholds and abstention cutoffs on training/validation only. Freeze on an earlier session before opening the later test. Report both accuracy and coverage over the entire intended population, including excluded or uncallable rows.
6. Report whole-bill uncertainty and subgroup behavior (chamber, venue, new members, minority-sponsored bills, close/contested votes). One million ballots do not supply one million independent legislative tests.
7. A retrospective result is not a live service. Source age, missing roster, unknown venue, changed session and unsupported motion must visibly withhold calls. Preserve VA's owner-approved .31 cutoff while exploring additional evidence.

## New-state release checklist

Supply a native session fixture (regular + special + rollover), each measure family, chamber vocabulary, lifecycle/end-of-session rules, timezone/DST examples, source-cadence floor, data-rights record, source failure behavior, effective-dated member bridge, and resource-isolation test. Run Python and frontend contract tests together. Verify rendered source labels, empty states and absence wording for the actual state. Register new feeds plus the assumption, failure mode and independent detection method before scheduling them.

NY-specific findings and validation remain in [[ny/testing/quality_audit]] and [[ny/failures/assumptions_register]] until a common contract is proven. Its bill engine should not imply both-chamber meeting parity. See [[ny/project_standards]].
