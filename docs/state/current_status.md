---
tags: [state, live]
updated: 2026-12-20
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
- **WHERE WE ARE (2026-12-15).** Live: VA, PA and CA sites (bills, search, timeline, calendar, War Room list + bill
  page with positions and contact log, Health); NY is a data engine only (25,557 bills in a sheet, no site).
  **War Room:** built on VA (2026-10-31) and PA (#258); the redesign (v8 demo, and the v4 change list in
  [[ideas/war_room_scoping]]) is NOT built — waits on the owner's go-ahead, the MVP cut (D4), the votes store (D1 vs blob,
  [[architecture/roster_and_votes_ingestion]]) and the Tier-3 prediction call ([[ideas/predictive_lane]]). **Drafting room** (paused by owner). **Legislator page = the approved v6 file itself (2026-12-19)**, checked pixel for pixel by
  `design-match` CI with a merge gate ([[workflow/approved_designs]]). **2026-12-20: LIVE for every VA member (#330
  merged; first Member_Stats write 11:07 UTC, 162 members)** — no file per member: the daily "VA · Legislators · Update"
  job writes one tab and the site assembles each page when it opens. **PA LIVE 2026-12-20** ("PA · Legislators ·
  Update", #331 merged; first Member_Stats write 15:16 UTC, 288 members) — owner calls left in
  ([[ideas/legislator_portfolio]] §0.1, [[ideas/drafting_war_room]]). **Gaps across sites:**
  [[ideas/state_baseline_parity]] (PA/CA basic Health, no summaries, no vote calls; CA no bill link; NY no site).
  **Full Health for every state — DONE (#285, #286); publish breaker built for all four bill jobs (2026-12-19), read-back
  after VA's first in-session weeks:** [[architecture/state_health]], [[architecture/publish_breaker]]. **Forward-looking health (2026-12-19):** every state's bill tab is profiled each guard
  run and fails when it stops looking like itself; calibration read-back after VA's first in-session weeks —
  [[architecture/shape_watch]]. The live sites themselves are probed too (works for a visitor, runs main's code); **VA's non-production
  branch builds turned off by the owner 2026-12-19 (confirm on the next PR); CA's setting is on a different page, its
  PR builds fail before deploying** — [[architecture/site_probe]].
  Cross-state text-corpus residual (Open States bulk needs a login): [[architecture/text_similarity]].
  **HB 1515 draft v11 (2026-12-15):** every number windowed, similar bills as % across all 50 states —
  [[ideas/war_room_scoping]] (two owner calls listed there).
  History of the July build-out: [[log]] 2026-07-15 → 2026-10-31.
- **🔴 HEALTH — VA HISTORY BEHIND LIS (found 2026-12-19): LIS's `HISTORY.CSV` froze on 2026-07-30; 510 of 510 bills were
  missing dated actions (67 new bills had none).** Fix built (per-bill LIS events for behind bills, 150/run; Health
  instrument "Bills where LIS has a newer action than our history"), PR pending owner OK. Before Jan 13: decide how
  same-day actions reach the bill card in session — [[state/open_anti_patterns]] #22, [[failures/assumptions_audit]] #181. LIS events can name the wrong committee (#23, case law #182).
  **🟡 Earlier (2026-12-15 23:45 UTC): VA ROLLED OVER TO 2027 TODAY — four weeks before Jan 13, the date the plan assumed.** LIS now flags 20271 (with 20262, 20261), so both VA workers followed it, as #163 designs: the bill job (19:45) wrote **501 bills** (443 continued from 2026 with their history, 58 new prefiles; a WARN fired for the 58 prefiles' keyword-fallback outcomes), and the calendar (23:02) archived 2026 and now shows 0 meetings (2027 has none yet; its DOCKET.CSV is 404 until committees meet). **The 2026 archive is restored (2026-12-16):** the early rollover had saved a mid-refill copy (5,419 unconfirmed rows); a new gate stops a repeat and `Session_20261` is back to the Dec 11 copy (38,120 rows, 5 unconfirmed). Owner: delete the kept bad copy `Session_20261_20261216` when convenient — [[state/open_anti_patterns]] #19. CA (#164) and NY (restored, 25,557 bills) green; PA green, now maps vetoes (#293). Cloudflare tick: owner renewed the token 12-15; dispatches at 19:45, 23:00, 23:15 verified. Detail: [[log]] 2026-12-15, [[knowledge/session_rollover_2026_27]]. **Accuracy Sentinel red since Dec 15 = a false alarm** (0 history rows read as "0.0% router"); fix makes ratios three-state and the worker count every history row it leaves out ([[failures/assumptions_audit]] #172). The vote check now follows Sheet1's session (fixed 2026-12-20, [[state/open_anti_patterns]] #20).

## NEXT (needs owner infra / a decision — then I execute)

- **🧭 STANDING ORDER (owner 2026-12-20):** "keep working indefinetely until youve finished everything in the que except
  predictions for states outside of pa and va." Then, in this order: (1) a **UI standardization audit** by design
  principles (e.g. the War Room vs bill-card mismatch): list what to fix and **demo the fixes, do not implement** — DEMOED
  2026-12-20, 12 findings, awaiting owner yes/no: [[design/ui_standardization_audit]];
  (2) the **drafting room** redesigned through every legislator-page critique, **old and new side by side**
  ([[ideas/drafting_war_room]]) — SHOWN 2026-12-20 (§9), awaiting owner review. First in the queue: the legislator pages ([[ideas/legislator_portfolio]]).

- **🔔 BRING BACK (owner 2026-12-20): the Search ↔ War Room visual-consistency conversation, and "what full bill page".**
  Owner: "for the search and war room consistencey delay that convo for later where we can focus on it soley. bring it
  back and remind me." Raise it at the start of the next session that has room for it alone; nothing is built until then.
- **Team view across states — ON HOLD (owner 2026-12-20):** "dont do master yet no point in it honestly if we dont
  have demo design and know what we want on it where." Comes back with a master-site demo design first:
  [[ideas/executive_site]]. **Also paused (owner 2026-12-20): CA and NY prediction stats** ("they wont be in use in the
  near future"; PA is level with VA): [[testing/ca_replication]].

- **⏸️ GitHub repo going private — ON HOLD (owner 2026-12-16: "not going private rn").** Repo stays public, so Actions minutes stay free; prep is done and the secret scan keeps running. Revive from [[ideas/going_private]].
- **Per-state admin role** — invite links, ask-to-join and state admins BUILT 2026-12-17 (Team tab). Still open: admins editing a member's districts, full Health by role, and F1 (clients): [[ideas/state_admin_role]].
- **Executive site** (owner decided the shape 2026-11-19: two halves, tiered health, exec site for 2+ states; groundwork behind session-critical tracking): [[ideas/executive_site]] §7.
- **Every state at Virginia's baseline** — PA bill documents done; PA bill-fate stats level with VA (round 3); full Health done (#285, #286); summaries + PA vote predictions are your calls: [[ideas/state_baseline_parity]].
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
- **⭐ TOP OF THE SHARED QUEUE, FOR THE OTHER AGENT (owner 2026-12-20: "do queue the individual legislator predictions.
  Put that probably at the top of the queue, for the other agent"): Pennsylvania member vote calls**, the same feature
  Virginia has (the War Room member bar: one call per member, shown only when the model is confident; the confidence
  cutoff is fixed on one year and carried unchanged into the next — [[testing/first_vote]]). PA's model is already
  tested: 89.2% vs always-yes 87.5% (2025–26), 97.7% on the most confident two thirds, crossover AUC 0.822
  ([[ideas/state_baseline_parity]], [[testing/pa_replication]]). What it takes: a live member-vote feed (Open States
  CSVs are refreshed by hand today), a frozen cutoff, a served-calls tab like VA's `War_Room_Calls`, the War Room bar on
  the PA site. CA/NY stay paused. **IN PROGRESS: Codex PR #336** — native-session isolation and calls-reader guards pushed; earlier-day/source-ID PA ablations executed. Live roster/first-event/freshness contract and serving still open. Current findings: [[audits/ACTIVE_CODEBASE_AND_PREDICTION_AUDIT]]; state-specific map: [[audits/STATE_BOUNDARIES_AND_ONBOARDING]].
- **QUEUED, RESEARCH — closing Virginia's "can't call" gap (owner 2026-12-20: "queue everything … make sure it hasn't
  been tested before").** Today: 14,092 of 22,163 member votes called (64%), 13,393 right (95.0%), 2026 replay
  (`War_Room_Calls`, frozen arm C, cutoff |p−.5| ≥ .31 — the cutoff stays; owner rejected lowering it). Each idea from
  the 20:27 call, checked against [[testing/first_vote]] first:
  | idea | already tested? | queue? |
  |---|---|---|
  | how members voted on similar bills / same subject | YES — in the model (room's record on similar bills and subject, Round 3; own-sponsored similar bills rejected z −0.8 / −4.1) | no |
  | co-patron networks | YES — relationship networks (Round 6) and co-patron ties: no gain | no |
  | chair and leadership cues | YES — chairs 2019–25, chair as patron, Rules members as co-patrons, leadership bills first: all rejected | no |
  | amendments / substitutes before the vote | YES — not testable: under 0.5% of ballots carry one before the FIRST vote | no |
  | caucus positions | YES — party-position model rejected (`theta.py`); no public record of caucus lineups | no |
  | the team's own contact log / War Room intel | NOT tested — no data: the team keeps no contact log today (owner 2026-12-20), and on 2026-09-29 the owner kept it out of the model ([[log]]) | no |
  | AI bill-reading checklist | YES and it HELPS on the honest baseline: 84.91 → 86.03% (2026), ~940 more calls at the same number of wrong calls; frozen in `frozen/prereg_2027_venuefix.json`, NOT served | **yes, 1st:** score the frozen 2027 arms once 2027 first votes exist; if the gain holds, the owner decides on serving it (AI spend per bill) |
  | what this room did earlier the same day | YES — 86.4% / hard third 68.7%, but measured on the old leaky venue labels; usable only during a hearing | **yes, 2nd:** re-test on the fixed venue rows; if it holds, propose a live in-hearing update |
  Also queued from the call: score the frozen bill-fate and continuance 2027 forward tests once the session runs
  ([[testing/bill_fate]], [[testing/continuance]]). Already done, not re-queued: Virginia and PA back-tests on past
  sessions ([[testing/first_vote]], [[testing/pa_replication]]).
- **QUEUED FOR THE OTHER AGENT (owner 2026-12-20: "queue all of them"), after the two above, in order:** content referees
  for feed liveness in session (meetings held vs actions dated) + VOTE.CSV liveness ([[architecture/state_source_register]]);
  the class for carried bills ([[state/open_anti_patterns]] #21); naming Phase 2 file renames ([[ideas/naming_standardization]]);
  PA's January session rollover (needs the new Open States session URL — owner); NY site. Owner decisions still open (not
  to build until answered): PA bill summaries (AI read vs memo title), a Virginia election-results source, "Laws they
  work on" source, PA 2023–24 votes, same-day VA actions before Jan 13.
- [[design/ui_standardization_audit]] — **APPROVED, TO BUILD — SHARED QUEUE, FOR THE OTHER AGENT (owner 2026-12-20:
  "Approve all of them and put them in the shared queue for the other agent to work on").** Build, in this order:
  #1 Search pop-up and War Room bill page draw their shared parts the same (demo: https://claude.ai/artifact/Uio9DB5eLTVdW5P7mS8a5D;
  each view keeps its own content) · #2 one start for list cards · #3 three heading levels (title 30 / section 21 sentence
  case / label 12 caps) · #4 fewer boxes · #5 one page width (the `.main` 1,180 frame, incl. the bill page `.wb`, the
  legislator list, and the approved legislator page by a manifest amendment) · #6 back label "‹ <page you came from>" · #7 three date forms from one
  function · #8 one per-state bill-number function, "First Last D" in lists · #9 three empty-state cases · #11 shape =
  function (segmented for one-of, pills with counts for filters, one text pager) · #12 sources: desktop (i) + foot line,
  phones no (i) and one bottom drop-down. NOT to build: #10 (on hold), #13 placement (declined; the "Full GA" → "All"
  rename is already on branch `claude/youthful-gauss-9lr2zy`). Every finding's detail and demo: the audit page + https://claude.ai/artifact/H93hQrJMZ36BTL1HhJACvn.
  The legislator page (approved file now v7.html) is being changed in parallel by this session — touch its files only through #5's amendment.
- [[ideas/legislator_portfolio]] — **v7 comparison shown 2026-12-20 (https://claude.ai/artifact/JzGFT85zVtKWfYMkDkrtAQ). Owner:
  "1-3 from the mock up approved" → SHIPPING (approved file `v7.html` = v6 + changes 1–3: "Delegate/Representative/
  Senator since <year>" + next general election in the header; capitol office room · phone · email, "no email published"
  when none, district office dropped; the key number names its session). Data side merged (#333).** Still the owner's
  call, not built: change 4 (Dead / Vetoed / Carried over status words), 5 (co-signer tables beside the voting chart),
  6 (one sentence when no co-signing pattern). **Change 7, owner rule:** "dont remove [Elections] unless you confirm there
  is no source viable we could use in that state. until then keep it in and try to find a way to fill it" → Elections
  stays on every state's page; **READY (this session): find a results source per state, VA then PA** ([[knowledge/election_results_sources]]: PA: OpenElections CSVs checked — usable with credit, 2024 winners match PA's member feed (172/200, every miss explained), holes: Philadelphia districts labelled NA, some uncontested seats absent. VA: **owner yes (2026-12-20)** to a plain scheduled job (not an AI agent) downloading ELECT's historical results; build it, then demo the filled section) — what it
  publishes, licence/terms, bulk vs per-page, our allowed hosts; a state's section comes out only on a confirmed "none
  viable". Known gap: PA's 2025–26 session ended Nov 30 (bills died), but the legislator pages keep it "so far" with
  open bills until the Jan 5 rollover lists the 2027_0 export (`pa_job.codes` treats the newest listed export as open).
- [[architecture/state_source_register]] — **owner 2026-12-20: every outside source registered with what we assume
  about it; a push that reads a new unregistered source fails (point 21).** **Liveness BUILT 2026-12-20
  (`feed_liveness.py`):** VA's five bill-job LIS files are judged against their siblings and the clock (Health row "LIS
  files that stopped updating": reads 1 of 4 today, HISTORY.CSV 143 days behind); PA and CA get a 4th outside check
  (liveness). 8 of 22 feeds now freshness-watched. Open: content referees in session (meetings held vs actions dated),
  VOTE.CSV, NY. Principle: [[workflow/the_machine]].
- [[ideas/carryover_session_display]] — **option D BUILT 2026-12-20 (PR open):** LIS flags all 443 carried bills carried over AND failed; when both are set, Failed wins and the chip reads "Dead · carried over from last session".
- [[design/owner_design_voice]] — **legislator page v6 published (two owner reviews 2026-12-17 applied). QUEUED for idle time (owner 2026-12-17): the full-source design reading pass** ([[workflow/research_full_sources]]).
- [[ideas/naming_standardization]] — **QUEUED (owner 2026-12-17): one name schema `<Where> · <What> · <Kind>` for every workflow, check, alert, sheet and site** (today: 42 workflows, 4 state-prefixed, 6 named after PRs; "Section 9" in 65 files). Next: the read-only audit table → owner signs off on the schema → rename in 3 phases → a CI naming check.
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
- [[knowledge/pa_bill_history_xml]] — Jan 2027: capture a populated committee schedule (the next-meeting join is unproven), and re-run `tools/verification/pa_action_dates.py` on the closed 2025_0 export (PA's `<date>` is the ENTRY date on 1,299 live actions; 0 on closed 2023_0 — rewrite at close?).
- [[architecture/multi_state_config]] — bill pipeline + SPA split behind a per-state config (VA byte-identical). Residual: the calendar worker's inline VA logic (split it at the calendar↔product merge, golden-first) and a no-crossover Timeline drawing before PA screens.
- [[testing/influence_and_sources]] — transcripts exist but every copy is robots/terms-blocked; relationships add nothing to fate forecasts, but **the chair co-sponsoring the bill: 92% vs 70% advance, same patron**. Testimony lineup predicted bill fate 2022–2025 (z 3.9) but **did not replicate on 2026**; chair co-sponsorship and chair alignment DID replicate on 2026. Open: fiscal-statement cost analysis (collection running).
- [[testing/first_vote]] · [[testing/bill_fate]] — **2026 locked test scored once: 85.9% (84.9–86.8), room outcome 91.5%, Leans 66 in 100 (lower than validation).** Bill-fate model accepted (2026: advance AUC 0.80 vs 0.68). Open: HB 1515 carried-over bills lack a wording score; confidence-rank labels idea awaits an owner mockup decision ([[ideas/future_improvements]]); 2027 forward test.
- [[testing/content_votes]] — content predicts which opposite-party legislator crosses (AUC 0.51 -> 0.70, held out). Next: full text, wider coverage, owner's Tier-3 call on display.
- [[testing/room_memory]] — committees remember ideas (OR 15.2 same room vs 5.5 elsewhere, p=0.013). Needs the owner's Standard #3 call on exact-title equality, and a demo bill with a prior attempt (HB 1515 has none).
- [[testing/continuance]] — FORWARD TEST FROZEN 2026-09-24 (430 bills, predict <=~1% move in 2027). Score after the 2027 session convenes; check the Nov 2026 "Left in" date first.
- [[knowledge/campaign_finance_ingest]] — the ELECT committee->legislator join resolves only 54 of 158 sitting patrons; needs a join on committee identity, not the free-text office field.

## RECENTLY LANDED (newest first; full detail in [[log]])
- **2026-12-20 — The approved legislator page runs on the site, checked pixel for pixel in CI (#322); every job,
  alert and Health label renamed to `<Where> · <What> · <Kind>` with a CI check (#325).** No stored file per member:
  the page asks for its data when it opens. Owner steps for the rest of the renaming: [[ideas/naming_standardization]].
- **2026-12-19 — The live sites are probed the way a visitor sees them (#321).** Each guard run checks every site
  loads, is built for its own state, keeps sign-in shut, and runs code that is on main; it found VA's PR builds going
  live before review (owner fix in Cloudflare, [[architecture/site_probe]], case law #180).
- **2026-12-19 — The legislator page shows the district, in every state (#320).** A map of the district with its
  bordering districts named and linked, residents, income, counties, school districts, places, the other chamber's
  overlap, and where it differs most from the state (PA, VA, CA census profiles; [[knowledge/district_profiles]]).
- **2026-12-19 — Virginia gets committee seats; every bill tab gets a publish breaker.** VA now writes the
  `Committee_Roster` PA and CA had (LIS committee API, with roles: 25 committees, 466 seats), so its legislator page
  shows seats ([[architecture/roster_and_votes_ingestion]]). No bill job replaces its list with a smaller one inside a
  session (#317, [[architecture/publish_breaker]]).
- **2026-12-19 — Health that looks ahead, and member ids for PA and CA.** Shape watch (#313) judges each state's
  published tab against its own history (no rows, a column gone or emptied, a shrink, a value the site cannot show)
  and found PA's committee roster empty since Dec 2 ([[architecture/shape_watch]], #178). Sponsors now carry member
  ids in PA (0% → 99.9%) and CA (0% → 100%), with a Legislators tab in all three states ([[architecture/members]]).
  The legislator page is live-built (#315, [[ideas/legislator_portfolio]] §0). No published tab is emptied before it
  is rewritten any more: one request per replace, and a CI rule against the old shape ([[failures/assumptions_audit]] #179).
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
