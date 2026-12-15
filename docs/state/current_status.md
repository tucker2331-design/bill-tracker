---
tags: [state, live]
updated: 2026-12-15
status: active
---

# Current Status

**Owner:** Tucker Ward
**Live site:** https://bill-tracker.tucker2331.workers.dev (Cloudflare Workers static-assets; deploy green). **Sheets:** VA·Live `1PQD…JGKM` · VA·Archive `1AA-d…QeA` · VA·Ops `1X7wa4b…` (naming schema `<Jurisdiction> · <Role>`).
**Project goal:** Calendar 100% accuracy vs LIS website. Metric: [[testing/crossover_week_baseline|X-Ray Section 9 bug count]] → 0 + unclassified → 0. **Achieved + holding (Section 9 = 0 since 2026-06-06).**
**Benchmark window:** Full 2026 VA GA session (2026-01-14 → 2026-05-01). **VA GA is ADJOURNED — HISTORY is static until the 2027 session. Pre-launch: lobbyists are not using the product yet.**

> **MOVE-only page (B-1, 2026-07-06):** ≤3 items in NOW, the ordered queue in NEXT, ≤5 one-liners in RECENTLY
> LANDED. Finishing a task MOVES its line NOW→RECENTLY LANDED and evicts the oldest; nothing is appended
> below. Full history: [[log]] (PR-by-PR) + [[state/status_archive_2026H1]] (frozen pre-B-1 narrative).

## NOW
- **PRODUCT IDENTITY banked (2026-07-15): [[ideas/product_identity]]** — the north star above the specs (a
  multi-state legislative operating system; 3 pillars: complete health-verified data · strategic tools ·
  team coordination; brain-in-HQ + operators; per-state sites + an exec-gated master site LATER). **Sequencing
  (owner-locked): finish VA to the gold standard ENTIRELY, then dupe per state — touch nothing else until
  then.** New standing rule: [[workflow/hardening_is_non_negotiable]] (a direction never leaves in-flight work
  unhardened). Design decision: strategic/whip tools go on a DEDICATED surface, not the crowded bill card
  ([[architecture/strategic_tools_placement]]).
- **WAR ROOM BUILD-OUT UNDERWAY (owner 2026-07-17: "go for the max while it's shut down for building").** Mockup v3 owner-approved; roster/vote ingest **SCOPED via live LIS probe** — chair (`CommitteeRoleTitle`), party (`PartyCode`), district, and member votes (`ResponseCode`+`LegislationNumber`) ALL confirmed structural ([[architecture/roster_and_votes_ingestion]]). Storage finding: member votes exceed the Sheets 10M-cell ceiling → D1/blob, not a tab. **Predictive lane opened as a 3-tier plan** ([[ideas/predictive_lane]]): measured-history + deterministic-math build first; individual prediction (Tier 3) gated behind a calibration harness, owner's go/no-go. **MAINTENANCE WAVE — COMPLETE, 8 of 8 (2026-07-27)** (not complete: W1 is unbuilt — an earlier version of this line said "COMPLETE" while listing W1 as not built, which was self-contradictory). Everything below except W1 is merged to main with green CI, goldens, and — where the rate limit allowed — a bot review folded in.
  **W0** owner-reported bugs — calendar clipping fixed + LIVE, accuracy ring lands on the failing metric, `outcome_origin` provenance so the adjudication verdict survives, bill-worker alerts reach the Health panel (#227).
  **W1** incident counter — **SHIPPED (#235)**: module, guard wiring and ledger workflow were already in place; the Health-tab display was the missing piece. Denominator always shown, an OPEN incident reads red from its start, an unseeded ledger says so rather than showing a reassuring 0, genesis/drill rows never break the streak. Six goldens run the real TypeScript through node so the Python and TS cannot drift on the honesty rules.
  **W2** VA native text scanner (#232) · **W3** comparer CALIBRATED on real bills (+0.846 separation) · **W4** companion detection + drift (#233) — remaining text-corpus residuals tracked in [[architecture/text_similarity]] (cross-state corpus is blocked on Open States' bulk downloads requiring a login; VA-only work is done) · **W5** VOTE.CSV answered — the whole per-member matrix (318,282 pairs) is already in a blob we fetch · **W6** Open States adopted over LegiScan (public domain, no attestation) with a hard request budget · **W7** CLAUDE.md cadence-drift guard.
  **Reviewer bench rebuilt** ([[workflow/reviewer_strategy]]): Semgrep + mypy added as deterministic layers — mypy immediately caught a gspread signature bug that would have broken the trust counter's first write, and the house rules caught our own new code swallowing a corrupt-file error (#234). **Gemini is permanently OUT** — Google shut the free consumer GitHub reviewer down 2026-07-17; review is enterprise-paid only. **CodeRabbit is the only free LLM reviewer for a private repo.**
  **ROSTER INGEST — SHIPPED (#236), the last hard blocker under the War Room.** Live-verified on session 20261: 148 members, 25 committees, H21's chair correctly identified (C.E. Cliff Hayes Jr.), party split 16D/9R, district resolved, zero misses, 4 requests. The live run caught a bug the goldens could not — the member-detail payload is WRAPPED under `Members`, so districts came back empty on real data while a flat fake passed; the fake now mirrors the wire. Votes deliberately excluded (VOTE.CSV already holds all 318,282 pairs).
  **NEXT: the War Room.** Its three stated blockers are now down to one — roster ingest ✅ shipped, the mockup ✅ drawn and approved; remaining are the **roster-row fact/intel boundary** (the one unresolved design spot) and the **MVP cut (D4)**. Then the write path (Worker+D1+Access) and build.
- **🟡 HEALTH (2026-12-14): all three fixed in PR #284 — VA session choice, CA new-session export, NY OpenLeg contract change; PA green.** VA: newest flagged session, never backwards past Sheet1!V1 (#163); the LegEvent cache is still refilling (500 bills/cycle) — §9 = 1 should clear by ~Dec 20, before the Jan 13 rollover, which will re-archive `Session_20261` from Sheet1. CA: builds the 2027-28 session (140 bills, #164). NY: summaries + per-bill detail cache (#165); **restored 2026-12-15** — the first fill finished in 4 runs, 25,557 bills published and read back, same shape as Dec 1 ([[ny/log]]). After merge: watch each state's next run. Owner: the `cloudflare-ticks` GitHub token expires **Dec 16**. Detail: [[log]] 2026-12-14, [[knowledge/session_rollover_2026_27]], [[state/open_anti_patterns]] #16 (half open) / #17.

## NEXT (needs owner infra / a decision — then I execute)

- **🔒 GitHub repo goes private (owner, 2026-11-19, next up) — DON'T FLIP YET.** No live keys anywhere in the code or
  its 1,894 commits; 0 forks. Actions minutes measured ~1,840/month after the tick gate (2,000 free; was
  ~11,000); the Health page no longer reads GitHub; every workflow declares its token rights (audit point 19). ~15 min of owner checks (sheets Restricted, Streamlit private, workflow
  permissions, commit email), then my fixes, then the flip: [[ideas/going_private]].
- **Per-state admin role** (owner, 2026-11-19, to-do): state leads manage their team's sign-ins and each person's districts; admins see the full Health page — needs F1 (clients) first: [[ideas/state_admin_role]].
- **Executive site** (owner decided the shape 2026-11-19: two halves, tiered health, exec site for 2+ states; groundwork behind session-critical tracking): [[ideas/executive_site]] §7.
- **Every state at Virginia's baseline** — PA bill documents done; PA bill-fate stats level with VA (round 3); full Health next; summaries + PA vote predictions are your calls: [[ideas/state_baseline_parity]].
- **Rename the Virginia site to `bill-tracker-va`** (owner, 2026-11-19, parked for later) — owner renames the Worker in Cloudflare + adds the new sign-in origin first, then I change `wrangler.toml`: [[workflow/va_worker_rename]].
- **🇵🇦 PA screens, items 3-5 of the owner's 2026-11-01 list (1 War Room + 2 Calendar merged #258/#259; 3 built):**
  **3. What's new — DONE (#260, #261):** one line per bill on both sites; VA brackets on 100% of rows (refid first, LIS chamber code second, validated each run). **4. Health for PA — DONE (#266):** one Health screen, PA fed by its own checks; `HealthIntake.tsx` retired.
  **5. PA leftovers — DONE (#267).** **PA deploys itself (2026-11-01):** `bill-tracker-pa` is connected to Cloudflare Workers Builds on `main` (build `npm run build:pa`, deploy `npx wrangler deploy --config wrangler.pa.toml`, preview builds OFF); first automatic build Ready. Never merge a Cloudflare "update wrangler.toml name" PR — `wrangler.toml` is VA's. [[architecture/multi_state_config]] · [[knowledge/pa_bill_history_xml]].

- **🔒 The whole app goes private — 5 owner steps, in order:** team list secret → service-account secret → merge
  → set the Google Sheet to Restricted → Streamlit secret + private. Until step 4 the data is still readable by
  anyone with the sheet id (it is in the public repo). [[architecture/verification_durability]] ·
  [[failures/assumptions_audit]] #143.
- **📝 Contact log (name · date · note per bill) needs one command after merge:**
  `npx wrangler d1 migrations apply bill-tracker-db --remote` (0002: tone and legislator optional; 0003: the Slack
  alert snapshot table).
- **💬 Slack alerts are built (free) — two owner steps:** make a Slack incoming webhook for your channel, then
  `npx wrangler secret put SLACK_WEBHOOK_URL`. Alerts cover bills your team has a position on. [[state/va_build_queue]] E8.
- **🖼️ Site redesign demo — FINAL for now (v8, owner 2026-10-27)**: https://claude.ai/artifact/NrFnTFW9MEB3yhnL52GxKg (Today with 5 pipeline options incl. the Gemini round, Calendar, Search with bill pages, sorted War Room list, visual Health). **Do not implement until the owner directs it** ("once we have spare compute"). The artifact is the source of truth (the build files were in a session scratchpad). Pipeline notes: [[design/pipeline_brief]].
- **🎨 Site-wide design refresh — MOCKUPS FIRST, and only with the owner's explicit go-ahead** (owner 2026-09-28:
  "wait until later ... ask explicit permission we should do mock ups first"). Direction: the War Room v10 look
  (iOS grouped lists, sheets for detail, no initials), keeping every screen's location and abilities the same.
  Also pending the owner's review of v10: the contact log gains "who was contacted" (legislator picker) and "how"
  (call / meeting / email) — not built until approved. Member-card data: [[testing/first_vote]].

- **📊 HISTORICAL DATA — SOLVED, pending one owner step: [[knowledge/openstates_bulk_va]].** Open States
  publishes **20 Virginia sessions (2017–2027) under CC0 with no commercial restriction** — against the 3
  LIS still serves. Takes the calibration base from 2 usable sessions to ~10, and takes the *historical*
  half of the product off the disputed LIS channel entirely. **Owner must create a free account**
  (assistants may not register). **Then: measure fidelity against our cached LIS 2023/2024 BEFORE trusting
  any pre-2023 session** — it is a scraped compilation, not the authoritative record.
- **⚠️ LIS ToS §2: "personal and non-commercial use only"** ([[knowledge/lis_tos_commercial_use]], owner
  supplied the text 2026-08-01). We disqualified LegiScan for this exact clause. §6 contemplates paid
  access, so a commercial arrangement likely exists — **one question to DLAS settles it.** Pre-revenue
  blocker, not a stop-work order.

- **VA build queue** — [[state/va_build_queue]]. **2026-07-27: all 3 gating probes RESOLVED, M1 drawn, and E1/E2/E3/E5 built.** What remains needs the owner:
  - **F2 write path** (Cloudflare Worker + D1 + Access) and **F3 accounts** (Google OAuth) need infra only you can provision. Everything org-asserted — positions, notes, contacts — is blocked on F2.
  - **F1 routing** — `web/` has no router; 6 routes needed. Pure code, but large enough to deserve its own focused session/PR.
  - **D2 MVP cut** — your call. ORCA says cut by downgrading OBJECTS, not by trimming features.
  - **C2 Open States** bulk download needs a login. **C1 legacylis** CSV is unprobed and unblocked — good next task.
  - ~~**E6 co-patrons**~~ — ✅ **NOT BLOCKED (2026-08-01):** `Sponsors.csv` is a bulk blob with a structural `PATRON_TYPE` vocabulary. No endpoint discovery, no 148 calls. [[knowledge/legacylis_csv_route]].
1. ~~Enable A-2 Part 2 manually~~ **NO LONGER OWNER-GATED — the worker auto-shards the witness itself at 6M** (`_autoshard_witness_if_full`, zero-touch, fail-closed). Nothing for the owner to run. `archive.py shard-witness` + `WITNESS_WORKBOOK=ops` remain as manual overrides only. [[audits/fable_2026-07/autonomy_upgrades]].

2. **C-8 Part 2** — NY independent oracle (reconciliation) ([[audits/fable_2026-07/codebase_longevity_audit]]). **RE-SCOPE NEEDED (2026-07-27): it assumed a LegiScan key, and LegiScan is rejected** ([[knowledge/legiscan_terms]] — its free key demands a non-commercial + internal-use-only attestation). Re-point at **Open States** NY data (public domain, key already set as `OPENSTATES_API_KEY`). No longer owner-blocked.
3. **Multi-state — ONE STATE AT A TIME (owner directive 2026-07-07; notes preserved, do NOT lose):** tackle each new state as its own scoped project. Notes are banked and safe:
   - PA ingestion plan → [[audits/fable_2026-07/multistate_ingestion_pa]]
   - CA + FL research → [[audits/fable_2026-07/multistate_ingestion_ca_fl]]
   - 50-state decoupling (CDN inversion + Omni-Schema + Fleet) → [[audits/fable_2026-07/50_state_scaling_architecture]]
   - NY is the live 2nd state (its own brain: [[ny/state/current_status]]); C-8 Part 2 (LegiScan oracle) is its next step.
4. Optional/low-value: **S-3** (attic-move deprecated repo-root files — cosmetic, breaks the paused worker's manual dispatch; do only if you want the cleanup); ~~**B-4 finish**~~ **DONE 2026-07-27** — the mechanical half shipped as W7 (a pre-push guard that fails if CLAUDE.md re-acquires a hardcoded cadence).
5. **Incident counter — UNBLOCKED + fully scoped, the NEXT ENGINEERING PR** (owner 2026-07-17: "we need to prove it"). Definition = the owner's sentence (manual interventions count); Health-first; guards = sentinel/tripwire/reconciliation. Verification = **fire drills on the real ledger** (owner killed the sandbox idea) — a `_drill` class runs the full production write path, excluded from the clock like `_genesis`. Scoping pass 2 in [[architecture/incident_counter]]: open-incident dedup (a 3-day outage must be ONE row, closed on recovery-PASS), guard-creds decision (all three guard workflows are creds-free today), denominator display ("N days clean · monitoring for M"), **genesis seeded the same day as the PR — every un-seeded day is thrown-away provable trust**.
6. **WAR ROOM — MOCKUP v1 DRAWN, awaiting owner review:** https://claude.ai/code/artifact/ef78b6ce-4d68-410d-918d-20db9ad6605c (two screens, product's real tokens, nothing built). **IA DECIDED by owner 2026-07-17: it IS its own tab, named the War Room** — "bill page" is dead as a name (owner: *"call it the war room… it's cross data from other states even"*; and *"we have a bills tab, it's called Search"*). My "two places" argument for folding it into a bill page was **wrong and is retracted** (a War Room tab can show LIS context itself — there is no split). Shape = **your bills → drill in**; the all-bills dashboard is redundant because **the landing timeline already is the portfolio view** (owner's point). Decisions banked ([[ideas/war_room_scoping]]): star = binary tracking (D5); write path = Worker+D1 (D2, verified free-tier, portability/canary/decoupling as design law); identity = Access, 1-month session, no name-pick. **Design research CLOSED** ([[design/object_page_patterns]]; rules → [[design/information_display]] §5b/P20–P20a, §5c/P21–P22). **Design reading CLOSED 2026-07-17** (to the limit of free primary sources; the books are paid + marked 🔒). It answered *"what is the bill page?"* — **there is no bill page: verified in code, `web/` has NO routing at all, so a bill has no URL.** In ORCA terms the card + the lists are two of the Bill object's representations and we **never built its detail** — that's the "page". Input canon also landed ([[design/information_display]] §5c/P21–P22) because the war room is the product's first WRITE surface and had none. Blocking the BUILD: (a) the **mockup** (owner's standing rule: mock up before code) — next action; (b) **member/committee roster ingestion — we ingest none of it, though it is confirmed AVAILABLE on our LIS key** ([[architecture/strategic_tools_placement]]): an unbuilt ingest, not a missing source; (c) the roster-row fact/intel boundary (the one unresolved design spot); (d) the MVP cut (D4) — ORCA says make it by downgrading OBJECTS, not by trimming features.
- Also open (owner-triggered): `/code-review ultra`. ~~co-patrons backfill~~ — superseded, see above.

## READY
- **📋 OWNER LIST 2026-11-16/18:** ✅ Sheets retry (#271) · ✅ VA on the chamber subway (#272) · ✅ census guards +
  speed switch (#273) · ✅ Cloudflare ticks verified · ✅ PA stats batches 1–2 + element-value + drafting tests
  ([[testing/pa_replication]], plan [[testing/pa_predictive_plan]]) · ✅ batch 3 (member votes, 2026-11-18) · ✅ party position tested ([[testing/pa_party_position]] — owner decision on memos) · drafting room + legislator page **v5 desktop mocks (2026-11-20, owner feedback folded; PA election source is your call)** · 🇨🇦 California: bills (#274) + calendar + committee members (#275) + stats ([[testing/ca_replication]]) — **owner steps: Worker secrets + Google sign-in origin + turn off non-main branch builds** ([[knowledge/ca_pubinfo]])
  ([[ideas/drafting_war_room]], [[knowledge/district_profiles]]) · portfolio mock needs the same redo
  ([[ideas/legislator_portfolio]]).
- **🕒 Jobs: dropped GitHub ticks (found 2026-11-02, [[log]]):** (1) Sheets 429 — DONE 2026-11-16 (`sheets_retry`,
  case law #160). (2) GitHub delivered the `*/15` cron only every 4-7 h (none 08:15→17:30 UTC on 11-02) —
  a Cloudflare cron tick (gated like the cron) is built — PR "Cloudflare offers the workers' ticks"; live once
  the owner adds the `GH_DISPATCH_TOKEN` Worker secret ([[knowledge/lis_api_safety]]).
  (3) Owner decision pending: clients see a one-line "last checked with LIS" status, the full Health stays ours
  ([[design/health_operator_tab]] §4 says operator-only; the gate was never built).
- [[knowledge/pa_bill_history_xml]] — PA intake built and tested on a real download; the next-meeting join is unproven on a populated schedule (capture one in session, Jan 2027). Scheduled job, sheet tab and screens are owner-scheduled for later.
- [[architecture/multi_state_config]] — bill pipeline + SPA split behind a per-state config (VA byte-identical). Residual: the calendar worker's inline VA logic (split it at the calendar↔product merge, golden-first) and a no-crossover Timeline drawing before PA screens.
- [[testing/influence_and_sources]] — transcripts exist but every copy is robots/terms-blocked; relationships add nothing to fate forecasts, but **the chair co-sponsoring the bill: 92% vs 70% advance, same patron**. Testimony lineup predicted bill fate 2022–2025 (z 3.9) but **did not replicate on 2026**; chair co-sponsorship and chair alignment DID replicate on 2026. Open: fiscal-statement cost analysis (collection running).
- [[testing/first_vote]] · [[testing/bill_fate]] — **2026 locked test scored once: 85.9% (84.9–86.8), room outcome 91.5%, Leans 66 in 100 (lower than validation).** Bill-fate model accepted (2026: advance AUC 0.80 vs 0.68). Open: HB 1515 carried-over bills lack a wording score; confidence-rank labels idea awaits an owner mockup decision ([[ideas/future_improvements]]); 2027 forward test.
- [[testing/content_votes]] — content predicts which opposite-party legislator crosses (AUC 0.51 -> 0.70, held out). Next: full text, wider coverage, owner's Tier-3 call on display.
- [[testing/room_memory]] — committees remember ideas (OR 15.2 same room vs 5.5 elsewhere, p=0.013). Needs the owner's Standard #3 call on exact-title equality, and a demo bill with a prior attempt (HB 1515 has none).
- [[testing/continuance]] — FORWARD TEST FROZEN 2026-09-24 (430 bills, predict <=~1% move in 2027). Score after the 2027 session convenes; check the Nov 2026 "Left in" date first.
- [[knowledge/campaign_finance_ingest]] — the ELECT committee->legislator join resolves only 54 of 158 sitting patrons; needs a join on committee identity, not the free-text office field.

## RECENTLY LANDED (newest first; full detail in [[log]])
- **2026-11-19 — California at parity (#275).** Calendar (every hearing with its bills and votes, floor sessions),
  committee members (Open States CC0, 100% of bills joined), What's new "In the Assembly", and Virginia's tests re-run
  on CA ([[testing/ca_replication]]: Appropriations is the gate; the author's record is the strongest signal).
- **2026-11-18 — California + four speeds (#274).** CA intake from Legislative Counsel's daily pubinfo export (public
  domain; bulk files only): 5,040 measures, 0 unclassified, resolutions adopted never signed, fail closed on a
  malformed bill row (Codex fold-in, case law #162). One speed switch: daily · 4h · fast · instant — VA/CA/NY daily, PA
  fast ([[knowledge/ca_pubinfo]], [[knowledge/lis_api_safety]]).
- **2026-11-17/18 — PA statistics + the pre-introduction drafting room.** Virginia's tests re-run on 9 PA sessions
  (batches 1–2), element-value test, ten drafting tests; district profiles for every PA/VA seat (count + share,
  facilities, overlap); mock v2 in the v9 language ([[testing/pa_replication]], [[ideas/drafting_war_room]]).
- **2026-11-16 — Sheets retry + Virginia on the chamber subway.** All three jobs wait out a Sheets 429 instead of
  losing the write (#271, case law #160); ticks only from Virginia's Worker. Virginia's map is now the shared chamber
  subway: ended = dead (incl. tabled), parked = carried over, idle 31 d (measured), Crossover label
  ([[architecture/multi_state_config]]).
- **2026-11-01 — PA War Room + PA Calendar** (#258, #259). War Room without vote predictions, with committee rosters
  from PA's own bulk RSS (0 of 5,184 bills unmatched); Calendar from the schedule RSS + 214 past session days from the
  export's floor actions. Why the 7 meetings list no bills: hearings, agencies and unannounced slots in the lull
  ([[knowledge/pa_bill_history_xml]]). Case law #154.

## Watch items
- **🔁 Session rollovers: CA Dec 1–7 (convenes Dec 7), PA Jan 5, NY Jan 6, VA Jan 13.** Checked 2026-11-20: CA now
  picks the newest session and stops plainly on an empty export; PA and VA find the new session themselves. What to
  look at on each day: [[knowledge/session_rollover_2026_27]].
- **⏰ 2027 SESSION OPEN → activate the gated build-wave features.** When the worker detects the 2027 regular
  session (session rollover), the Change-Ledger live feed + Changes tab become validatable and the docket-drop
  histogram becomes measurable. To do at session open: (1) dry-run `tools/change_ledger/` per
  [[architecture/change_ledger]]'s validation plan, verify rows vs LIS, then ship the Changes tab; (2) re-run
  `witness_histogram.yml` for the real docket-drop hour → update [[ideas/lobbyist_jtbd_ideation]] §2/A2. This
  is the standing reminder the "2027-gated" work points back to.
- **⚠️ REVIEWER BENCH IS DOWN TO ONE — audited 2026-07-27.** Evidence from PR #232's own comments:
  **Gemini** — *"the consumer version of Gemini Code Assist on GitHub has been sunset"* → **dead**.
  **Codex** — *"You have reached your Codex usage limits for code reviews"* → **out of quota** (it said this
  again after an explicit `@codex review`). **Qodo** — *"reviews are paused because your trial has…"* →
  **the permanent free tier is gone**; it is a 14-day trial now. **CodeRabbit** — *"Review limit reached…
  next review available in 3 minutes"* → **alive but rate-limited** (free tier ≈ 4 PR reviews/hour, 200
  files/hour), and it is the ONLY one left.
  **Consequence I caused: PR #232 merged with ZERO review coverage** — I opened three PRs in quick succession
  and outran the one remaining reviewer. Re-requested after the fact.
  **Rule going forward: space PRs to CodeRabbit's cadence, and never merge on green CI alone when the review
  slot was skipped** — CI proves the tests pass, not that the design is right.
  **Full strategy + the measurement plan: [[workflow/reviewer_strategy]]** — key finding: LLM reviewers are
  CORRELATED, so stacking them has diminishing returns; catch rate rises with DIVERSITY OF METHOD. Our own
  56-lesson record shows the real gaps are **security (≈0 findings), performance (1), concurrency (3)**, so
  the ranked free adds are **Semgrep (security) + mypy (types) ABOVE another LLM bot**, plus **mutation
  testing** as the only honest way to answer "what IS our catch rate?". All three await an owner decision.
  **Free options for a PRIVATE repo (researched 2026-07-27):** *PR-Agent* (open-source, self-hosted, no
  licensing cost) and *Semgrep* (security-focused, free ≤10 contributors) are the only genuinely free adds;
  *Sourcery* is free for OPEN-SOURCE repos only and *Greptile* has no free tier, so neither helps us.
- ~~**Gemini Code Assist bot sunsets 2026-07-17**~~ (consumer install blocked since 06-18; still reviewing PRs until then). Replacement bench (CodeRabbit + Qodo + Codex) already live. No action unless a gap appears after 07-17.

## What changes this page
Anything that changes "what is Tucker working on right now?" — opening/closing/merging a PR, shifting the goal, pausing/resuming a thread. Updated every session per the MOVE-only rule above; historical narrative goes to [[log]], never here.
