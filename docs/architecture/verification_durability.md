---
tags: [architecture, verification, reliability, durability, standards]
updated: 2026-09-28
status: active
answers: what guards run every day and week | how do team access and invite links work | how does sign in work
---

# Verification & Durability — How Accuracy Survives the Session Boundary

Owner ask (2026-06-07): *"ensure we're shipping banking-grade software, and next
session it won't lose this level of accuracy because of new data."* You cannot
verify next session's data by hand — it doesn't exist yet. So accuracy is
protected by **three automated, session-agnostic layers** that run forever, catch
regressions themselves, and require no per-session human action (Standard #2 +
#8). All read the **active** session's output (the live sheet / the live APIs),
so 2027 is covered the moment the worker writes to it — no code change, no
re-audit.

## The five layers

| Layer | Cadence | What it guards | Trips when | Where |
|---|---|---|---|---|
| **1. In-cycle circuit breaker** | every cycle (worker) | bad Sheet1 overwrites | `meeting_unsourced` regresses vs rolling baseline (delta) or the abs floor | `calendar_worker.py` |
| **2. Accuracy sentinel** | daily (cron) | the accuracy METRIC | Section 9 > 0, unclassified > 0, **unconfirmed > budget**, sheet collapse, over-derivation, **structural coverage < floor** | `tools/verification/accuracy_sentinel.py` → `🛡️ Accuracy Sentinel` |
| **3. Reconciliation tripwire** | weekly (cron) | DRIFT vs an INDEPENDENT source | committee reports stop matching the official MinutesBook (mis-attribution) above threshold | `tools/reconciliation/reconcile_votes.py` → `🔎 Reconciliation Tripwire` |
| **4. Completeness tripwire** | weekly (cron) | a HIDDEN meeting (the catastrophic failure) | a committee meeting on the LIS Schedule calendar is ABSENT from Sheet1 (join by committee CODE) | `tools/verification/completeness_tripwire.py` → `🗓️ Completeness Tripwire` |
| **5. Sustainability audit** | weekly (cron) | LATENT / future "time-bomb" failures the other four can't see — five enumerable triggers: temporal, capacity, upstream-schema, state-wedge, determinism | a PRESENT danger (over cell-cap, broken retention, an unguarded consumed field, a live dedup collision, a stale wedge marker); trajectory risks WARN, never silently skip | `tools/verification/sustainability_audit.py` → `🧭 Sustainability Audit` |

Layer 5 (added 2026-06-14) is the answer to *"who's to say that's all the bugs, and how do I find them when I step away?"* The other four guard against REGRESSION of known-good state; Layer 5 guards against latent failures wired to a trigger that hasn't fired yet (a year rollover, the workbook filling, an LIS field rename, a wedged baseline, a nondeterministic dedup). It is **convention-driven** — it walks the workbook's ACTUAL tabs and the code's ACTUAL event-field reads — so a future DB addition is auto-covered or auto-flagged. Crucially, it makes [[stress_test_failure_modes]] **executable**: that page had silently rotted (a status claim drifted out of sync with the code, which is how the 2026 text bug hid), and an un-run claim is indistinguishable from a lie once enough time passes. On its first live run it caught a real, unknown finding: the workbook at **79.7% of the 10M cell cap**.

**Why four.** Layer 1 stops bad data from ever being written *this cycle*. Layer
2 re-derives the published accuracy metric from the live sheet using the **same**
`classify_action` as production (now **IMPORTED from `structural_router.py`** — the
single centralized source, post-C8.4c; it was formerly AST-extracted from `ray2.py`,
which this page described until corrected 2026-06-14) and fails if the goal (Section
9 = 0, unclassified = 0) regresses —
the answer to "did new data quietly break it?" Layer 3 is the answer to "who's to
say that's all the bugs?": it diffs our output against a source the pipeline
**never touches** (the official committee minutes), catching *unknown* drift no
internal check could. Layer 4 (PR-C8.3) is the verifiable **no-hidden-meeting**
guarantee — every committee meeting LIS itself calendars must appear in our data
(180/180 = 100% at baseline); a dead Schedule source → `EXTERNAL SOURCE CHANGE`
(exit 2), never a false PASS.

**Two structural-health metrics (sentinel, post-PR-C8).** The classification is now
fully structural (no text patterns). The sentinel reports BOTH: **ROUTER RESOLUTION**
(LegEventRoute / rows, ~83.8% — the original router's reach, the mass-degradation
floor) and **STRUCTURAL COVERAGE** (1 − unconfirmed/rows, ~99.8% — how much is
classified by *any* structural signal: route + RefidClass + ScheduleClass + skeleton).
Coverage is the honest "the 16% is structural now, not text" headline; only the
surfaced `unconfirmed` fail-safe lane is uncovered, and it is never hidden.

## Anti-"homework-grading" invariants (Gemini architectural review, audit #78)

A guard that only watches BAD outcomes is defeated by **graceful degradation**:
if 2027 LIS breaks its schema, the worker cleanly routes everything to the
fallback/Ledger, `meeting_unsourced` / Section 9 stay 0, and a bad-outcome
ceiling reports PASS over a silent catastrophe. So the guards include **positive
invariants** and **dead-source detection**:

- **Structural-resolution FLOOR (sentinel):** non-blank `LegEventRoute` /
  legislative rows must stay ≥ 70% (baseline ~83.6%). Mass degradation
  *collapses* this — that IS the failure being measured, so it can't be gamed by
  the worker "handling" the break. The positive-health complement to the
  breaker's single negative signal.
- **EXTERNAL SOURCE CHANGE (tripwire):** the reconciliation depends on the LIS
  **MinutesBook JSON API** (not HTML/PDF scraping — more stable, but still
  external and versionable). If it returns too few books or the fetch throws, the
  tripwire raises a distinct `EXTERNAL SOURCE CHANGE` failure (exit 2) — an empty
  independent source verifies nothing and must never read as "0 drift / PASS."
- **Structural, not text, identity:** the worker's own diagnostic rows are
  excluded by the structural `Source == "SYSTEM"` flag, never the "System Status"
  committee text (Standard #3).

**Known proliferation (acknowledged, not "fixed"):** the in-cycle **circuit
breaker** watches `meeting_unsourced`, which graceful mass-degradation also drives
to 0 — the same blind spot. Its trip logic is left unchanged on purpose (it is
delicately calibrated; a new input risks freezing the 2027 cold start — audit
#53). The sentinel's structural-resolution floor is its deliberate macro-degradation
complement: the breaker guards per-cycle on its calibrated signal; the sentinel
(daily, non-gating) catches the mass-degradation a single signal can't.

## Why this is session-agnostic (2027-safe)
- The worker derives session code, committee maps, ministerial codes, the modal
  schedule maps, and the convene/adjourned graph from the LIS APIs **each cycle**
  — nothing is hardcoded to 2026 (the one pinned constant, the investigation
  window, raises a WARN when stale: audit #1r).
- All three guards read the **active** output, not a 2026 snapshot. The sentinel's
  only absolute is the partial-sheet floor (5000 rows) — well below any real
  session, well above a collapse.
- The cache self-prunes the prior session on rollover (audit #73), and a cold
  2027 start drains Tier A then self-heals (stress-test S1/S2).

## Is it TRULY session-agnostic? (the honest confirmation)

**YES for all logic and all three guardrails — with ONE deliberate, self-alerting
annual transition point, not routine maintenance.**

Session-agnostic by construction:
- The worker derives session code, committee maps, ministerial EventCodes, the
  modal schedule maps, and the convene/adjourned graph from the LIS APIs **every
  cycle** — re-calibrated from 2027's own data, no 2026 constants in the logic.
- All three guards read the **active** session's live output/APIs, never a 2026
  snapshot, and their thresholds are session-stable invariants (resolution ≥ 70%
  vs ~83.6% baseline; drift ≤ 1%; derived ≤ 25; ≥ 50 minutes books).
- New features degrade safely on a cold 2027 cache (DR1 dry-run: empty maps →
  no derivation, all-Tier-A hydration, no spurious back-fill).
- The cache self-prunes the prior session on rollover (#73); the breaker
  preserves last-known-good through the cold-start spike (#75 clamp + S2).

The one NON-automatic touchpoint (deliberate, self-alerting — Standard #8's
"deliberate annual transition," not "routine maintenance"):
- **`investigation_config.py` window** is pinned (`INVESTIGATION_END=2026-05-01`).
  When the 2027 session starts, the worker raises a WARN that the window is stale
  (#1r); the operator updates it **once** (~5 min). Until then the worker still
  functions on the #75-clamped window.

One session-START watch item (first ~1-2 weeks of a new session only): the
sentinel's absolute row-floor (5000) and resolution-floor assume a populated
sheet. Early in a fresh session the sheet is still ramping; the breaker's
last-known-good preservation covers most of this (the sheet shows carried-forward
data until 2027's cache warms), but confirm the sentinel isn't tripping on a
legitimate early-session ramp before treating it as a regression.

## What "verified" means here (honest scope)
- **Section 9 = 0** and **unclassified = 0** are measured against the FULL live
  sheet every day (the goal, both halves).
- Committee reports are **99.67%** confirmed against the independent official
  minutes (weekly), plus a live-LIS-website spot-check (committee+vote+date exact
  on every bill checked).
- **Not** a row-by-row independent proof of all ~35k rows' every field — that's
  impossible to sustain and unnecessary: the three layers make any *regression*
  fail loudly, which is the bank-grade guarantee (continuous detection), not a
  one-time snapshot.

## If a layer trips
The workflow run fails → GitHub notifies. Triage: (1) read the failing
invariant + its example rows, (2) check whether it's a real regression or an
upstream LIS change (schema canary / new vocabulary), (3) the worker's breaker
has already preserved last-known-good for the in-cycle case. Never silence a
tripped guard without finding the cause — that's the #62/#72/#82 lesson.

## Sustainability honesty — the curation inventory + the path past "detect + ping" (owner 2026-06-28)
Owner pushed hard: *"most of the system relies on dictionaries and our great solution was just pinging me
to fix it instead of building it to a groundbreakingly sustainable level."* Straight accounting:
- **STRUCTURAL / dynamic (zero curation, runtime-derived):** committee maps (Committee API), session +
  date windows (Session API), ministerial codes; vote evidence (VoteTally + VOTE.CSV join), meeting times
  (Schedule API + convene graph), outcomes (BILLS.CSV flags). **The bulk of the pipeline.**
- **CURATED (drift-ALERT, not drift-FIX):** `route_event` status groupings (the 52-status admin/meeting
  split), the ReferenceType sets, the 7–23 business-hours window, the `classify_refid` grammars. These are
  FALLBACKS/refinements, each **empirically justified** (e.g. the 05:00 document-batch-time fix that faked
  meeting times — [[failures/assumptions_audit#74]]), each with drift DETECTION — but a genuinely-new
  category still needs human judgment. The refid shape-drift monitor (#178) is more "detect + ping"
  (sanctioned by Standard #8 for structurally-unprecedented variation — but not the ceiling).
- **THE PATH to groundbreaking sustainability (NOT more groupings):** (1) **meeting = PROVEN** (a vote, an
  in-hours wall-clock time, a Schedule match, or a committee-vote refid), never assumed; (2) everything
  else = **admin by SAFE DEFAULT** — a brand-new category can't fabricate a meeting, so no grouping is
  needed; (3) the **5-layer guard as the SELF-CORRECTING backstop** (esp. reconciliation vs the MinutesBook
  + completeness vs LIS's own calendar — independent ground truth), which lets the curated groupings shrink
  toward zero because the loop catches what they miss. **TWO real gaps drive the low confidence:** (a) the
  guard is **INVISIBLE** — it runs in CI and alerts to the sheet, so the owner never SEES 180/180 or 99.67%
  → **surface it (Health tab #6)**; (b) it **ALERTS, doesn't AUTO-CORRECT** → make LIS's calendar AUTO-WIN
  (the multi-state "bulk grades the scraper" pattern, applied to VA classification). **Sequence:** surface
  first (visibility = confidence), then reconciliation→auto-correct, then shrink the curated groupings
  against the loop. This is the real sustainability track, logged so it isn't lost. See [[ideas/multi_state_data_strategy]].

---

## THE WHOLE APP IS PRIVATE 2026-09-28 — the data goes through the gate, not around it

Owner: *"i need the whole thing gate kept for now only to me and who ever else i add."* The reason is LIS ToS §2
([[knowledge/lis_tos_commercial_use]]): republishing LIS-derived data on the open web is the thing to avoid.

**Before:** the sign-in screen existed (`REQUIRE_SIGN_IN`, off), but the browser read the Google Sheet directly
over public gviz, and the sheet id is in the public repo. A gate on the UI over a public sheet is a curtain.

**Now:**
1. `REQUIRE_SIGN_IN = true`, and the gate wraps the component that loads data, so nothing is fetched before
   sign-in (verified in the browser: zero sheet requests on the sign-in screen).
2. Every sheet read (bills, summaries, calendar, freshness stamps, Health, history, incidents — 7 readers) goes
   to `GET /api/sheet`, which checks the Google token AND the `TEAM_EMAILS` list, then re-issues the same gviz
   query for the one configured spreadsheet (`worker/sheets.js`, 31 tests). Zero direct Google calls remain.
3. With the `GCP_SA_JSON` secret set, that read carries a read-only service-account token, so the sheet itself
   can have link-sharing turned OFF. `/api/health` reports `sheet_auth_configured` (configuration only) and
   every `/api/sheet` answer carries `x-sheet-auth` (what the read actually used), so the mode is never a guess.
4. The internal Streamlit pages (X-Ray, calendar entry) read through `sheet_csv.py` — same CSV, plus the token
   when `GCP_CREDENTIALS` is in their secrets — so they survive the sheet going private.

**Owner steps, in this order** (reversing 3 and 4 breaks the app until 3 is done):
1. `npx wrangler secret put TEAM_EMAILS` — your email(s), comma-separated.
2. `npx wrangler secret put GCP_SA_JSON` — paste the same service-account JSON the GitHub workers use.
3. Deploy (merge), then sign in to the app and check, in the browser's network tab, that a `/api/sheet`
   response carries `x-sheet-auth: service_account`. That is a REAL read with the key; `/api/health`'s
   `sheet_auth_configured` only says the secret is set, not that it works.
4. Google Sheet → Share → General access → **Restricted** (the service account stays as an editor).
5. Streamlit: add `GCP_CREDENTIALS` to the app's secrets, and set the app to private in its sharing settings.

## TEAM GATE 2026-09-28 — identity is not membership

A verified Google token says who someone is. The org-private routes (`/bill-positions`, `/interactions`) also need
to know they are on the team, so `worker/team.js` checks the email against the `TEAM_EMAILS` Worker secret.
It fails closed, and the three answers stay distinct: *not set up yet* vs *not on this team* vs *member*. The
UI shows a different sentence for each. `/me` is open to any signed-in person because it is their own row.
**Owner step:** `npx wrangler secret put TEAM_EMAILS` (comma-separated emails). Until then, positions answer
"not set up yet". Why it exists: [[failures/assumptions_audit]] #143.

## TEAM ACCESS 2026-12-17 — invite links and ask-to-join (the owner list becomes break-glass)

The owner asked not to add every volunteer by hand. Joining still needs a person's yes (a member reads the positions
and contact log), but it is one click and need not be the owner. `worker/teamdb.js`, D1 tables in
`migrations/0005_team.sql` (the Worker also creates them on first use):
- **Owners = `OWNER_EMAILS`** (a new Worker secret, one per state). Always members, the only people who can make
  admins, checked BEFORE the database, never removable from the app. **Owner step:** `npx wrangler secret put
  OWNER_EMAILS` on each state's Worker; until it is set nobody sees the Team tab and everything else works as before.
- **`TEAM_EMAILS` stays the break-glass MEMBER list**: plain members, also checked before the database, changed only
  in Cloudflare. It was deliberately NOT made the owner list: that would have silently given every volunteer already
  on it the power to make admins. If D1 is down, people on either list still get in; nobody else does.
- **Everyone else** is a `team_members` row per (state, email): `active` (member / admin), `pending` (asked to join),
  `declined` (cannot ask again), `removed` (may ask again). Either can come back with an invite link made AFTER the
  admin's no; a link made before it never works for them (2026-12-30), and the links an admin made stop working when they are removed or are no longer an admin.
  Someone taken off a Cloudflare list is not covered: turn their links off on the Team tab. Every request re-checks the row,
  so a removal cuts access at once, cookie or not.
- **Invite links:** an admin picks how many people (1, 5, 25) and how long (1, 7, 14 days; hard caps 100 / 14). Only the
  SHA-256 of the secret is stored. The secret rides in the URL fragment (`/#invite=…`), which browsers never send to a
  server, and the page removes it from the address bar on arrival. The use is spent in one conditional `UPDATE`, so two
  people cannot share the last use. At most 20 live links per state.
- **Who may do what:** admins approve/decline requests, make/turn off links, add members by email, remove members.
  Only owners make or unmake admins or remove an admin. Nobody acts on an owner or on themselves. Every change is
  written to `team_audit`.
- **Screens:** a signed-in non-member sees a join panel (ask to join with a note; pending; declined; a bad link in
  words), never the broken app. Admins and owners get a **Team** tab. A pending page opens by itself once approved.
- **Tests:** `worker/test_teamdb.mjs` (80 route checks, fake D1), `test_team_sql.py` (every statement on real SQLite;
  migration == Worker DDL), `tools/e2e/team_access.mjs` (the whole flow in a browser, on every change).

## AUTH DECISION 2026-07-27 — Cloudflare Access REJECTED on pricing model, not price

**I proposed Cloudflare Access for the F2 write path and did not check how it is priced against our user
base. The owner caught it:** *"there's a 50 seat limit tho… that limits us to 1 person per state at the
fewest."*

**Verified:** Zero Trust free covers **50 users**; beyond that, Standard is **$7/user/month**, no cap.

| Scenario | Users | Annual |
|---|---|---|
| one org, 60 volunteers | 60 | $840 |
| 5 states × 30 volunteers | 150 | $8,400 |
| 50 states × 20 volunteers | 1,000 | **$79,800** |

**The problem is the pricing MODEL, not the number.** Access is built for employees reaching internal tools,
so per-seat pricing matches a fixed headcount. **Our users are volunteers at customer orgs** — the count
grows with adoption, so our cost would scale linearly with our own success, against the segment
[[ideas/lobbyist_jtbd_ideation]] §8a describes as *priced out of incumbents*. A cost curve that punishes
adoption is disqualifying regardless of the rate.

### DECISION: application-level auth in the Worker (Sign in with Google), not network-level access control
- **No per-user cost.** Workers and D1 are priced on requests and storage, not seats.
- **It is not extra work.** We need a `users` table regardless — the interaction log is worthless without
  knowing *who* made contact ("Tom — Mar 3"). App-level auth is that table, done properly.
- **Security is equivalent for our purposes:** we verify Google's signed ID token against Google's published
  keys, exactly as Access verifies its own tokens against Cloudflare's.
- **What we give up:** Access's admin UI for managing who is allowed, its audit log, and device-posture
  checks. We rebuild the allow-list ourselves — but that list is org membership, which is product data we
  own anyway, not infrastructure config.
- **Sessions (2026-12-16).** Google's ID token is verified once, at `POST /api/session`, and traded for a random
  session id in an HttpOnly, Secure, SameSite=Strict cookie (`worker/session.js`; only its SHA-256 is stored, in
  D1 `sessions`). Sliding 30 days, capped at 90 from sign-in; `TEAM_EMAILS` is still checked on every request, so
  removal from the list cuts access at once. Cookie-authenticated writes also need the `x-bt-client` header (CSRF).
  Before this, the browser sent the one-hour token on every call and was signed out an hour after sign-in and on
  every reload ([[failures/assumptions_audit]] #169).

**Access may still be right later for a small internal admin surface** (a handful of staff, well under 50).
It is wrong for the volunteer-facing path, which is the whole product.

**Generalised lesson — a third instance of the same failure.** I recommended a dependency without checking
its terms against our situation: LegiScan (attestation), VPAP (sub-licensing), now Access (per-seat). Each
time the owner asked the question I should have. **Add to the vendor checklist: how does this price, and
does the cost curve bend with OUR growth?** Free-at-our-size is not the same as free-at-our-shape.
