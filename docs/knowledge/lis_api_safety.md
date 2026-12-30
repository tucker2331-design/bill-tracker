---
tags: [knowledge, api, lis, rule, sustainability, cadence]
updated: 2026-11-02
status: active
answers: how often do the scheduled jobs run | how many requests may we make to LIS | can I look something up on LIS by hand | what must I never do with LIS
---

# LIS API Safety & Sustainable Cadence (standing charter)

Sibling of [[knowledge/lis_api_authorization]]: that page governs **what** we may hit
(2025/2026 sessions only); **this** page governs **how hard and how often** — the rule
that keeps us a welcome, invisible API consumer for years of unattended operation, with
nothing to explain to LIS and no path to a ban.

## ⚠ EPISTEMIC STATUS — added 2026-08-04, after the owner caught this page being misused

**Owner, 2026-08-04:** *"i asked you a question about what lis will accept and you refrenced one of our own
rules that was mostly a assumption like do we know lis is looking to ban bots specifically?"*

**He is right, and the correction belongs at the top of this page.** Asked what LIS would tolerate, I quoted
THIS DOCUMENT back as if it were evidence. It is not. Everything below the ToS line is **our own reasoning
about what a government API might dislike** — a self-imposed posture, never validated against anything DLAS
has said or done.

**What is actually EVIDENCE (checked 2026-08-04):**
- **ToS §4** — no "unreasonable or disproportionately large load." Real contract text. The only hard anchor,
  and it is undefined.
- **ToS §9** — at-will termination. Real, and the reason caution is rational for a single-source dependency.
- **DLAS's own stated purpose** — its LIS project page says web services exist so *"programmers can use LIS
  data in their own environments."* They built an API, issue keys, and ask which organization you represent.
  **That is an invitation to programmatic use.** It cuts AGAINST the bots-are-suspicious framing.
- **No published rate limit exists** — not on the Developers Portal, not on dlas.virginia.gov, not in the
  registration material, not findable by search (2026-08-04).
- **Zero enforcement history** — no notice, warning, or contact from LIS or DLAS, ever, including after the
  self-identified pre-2025 violation ([[knowledge/lis_api_authorization]]). We have never even seen a 429.

**What is ASSUMPTION (ours, unvalidated):**
- that a metronome pattern reads as a bot and raises risk
- that the pattern matters more than the volume
- that LIS monitors consumer behaviour at all
- every specific cadence number below

**How to use this page correctly.** It is a **risk posture we chose**, and a good one: the downside of being
wrong is losing the only source of Virginia's legislative record, against an at-will termination clause. Cheap
insurance. But **never cite it as an answer to "what will LIS accept."** That question has exactly one
authoritative answer and it is DLAS's help desk (helpdesk@dlas.virginia.gov, 804-786-9631) — deferred by owner
decision until commercial launch, to avoid drawing attention pre-launch. Until then the honest answer is
*"unknown; here is our conservative guess and here is what it is based on."*

## The standing rule (non-negotiable)
> **Every interaction with LIS — or any upstream source, for any of the 50 states — must
> be provably sustainable for unattended multi-year operation. Our request load must
> correlate with genuine legislative activity, never be a blind metronome. When in doubt,
> fetch less, cache more, and back off harder.**

This is Standard #2 (bank-grade reliability) and Standard #8 (zero routine maintenance)
applied to the *upstream* side: a year-round bot is judged on its pattern, not a single
day. The cadence *number* is downstream of the guardrails below — the number is never the
risk; the **pattern** (predictable metronome) and **unconditional re-downloads** are.

## The five guardrails (the actual safety; cadence rides on these)
| # | Guardrail | What it means | Status (2026-06-17) |
|---|-----------|---------------|---------------------|
| 1 | **Conditional fetch** | Never re-download unchanged data. Use ETag/`If-None-Match` / `Last-Modified` (→ 304) for blobs; content-hash to confirm; skip the download when unchanged. | ✅ **Shipped for HISTORY + DOCKET** (2026-06-17). `safe_fetch_csv` sends `If-None-Match` with the cached ETag; a 304 reuses bytes from `.lis_blob_cache/` (persisted across runs via the GitHub Actions cache) and skips the multi-MB transfer (HISTORY is 4.7 MB; Azure returns 304/0-bytes — verified). Accuracy-identical (304 = Azure byte-identity guarantee); any cache fault falls back to a full GET; kill switch `LIS_BLOB_CACHE=0`. **All three Azure blobs covered** (HISTORY + DOCKET via `safe_fetch_csv`; VOTE.CSV via the same helpers on its ragged-CSV path). Agenda PDFs already cached; LegEvent hydration already incremental; STM events already cached. Cuts upstream **bytes**; request count unchanged (still 1 conditional GET/blob). |
| 2 | **Jitter** | Never hit exactly :00/:15/:30/:45 forever — randomize within the window so we don't look like a bot and aren't trivially rate-limited. | ✅ **Shipped** (2026-06-17). `__main__` delays a SCHEDULED run (`GITHUB_EVENT_NAME==schedule`) by a random `0..JITTER_MAX_SECONDS` (default 180s) before the cycle — manual dispatch / Backfill Burst stay immediate. Decorrelates arrival from the cron tick; tiny vs the 3h interval, and the concurrency lock still serializes cycles at higher cadence. `JITTER_MAX_SECONDS=0` disables. |
| 3 | **Backoff + circuit breaker** | Respect 429/503/`Retry-After`; exponential backoff; halt + alert on sustained upstream errors. Never hammer a struggling source. | ✅ **Present.** `urllib3 Retry(total=4, backoff_factor=2, status_forcelist=[429,500,502,503,504])` on the session adapter; plus the data circuit breaker (W1/X1) halts on anomalous data. (Backoff covers transient throttling; it does **not** replace not-asking via guardrail #1.) |
| 4 | **Hard ceiling** | An absolute per-cycle request cap as a runaway guard, independent of the cadence logic — a bug can never spike us into a ban. | ✅ **Shipped** (2026-06-17). A counting HTTP adapter (`_CountingHTTPAdapter`) tallies every request in `send()` — *before* urllib3's retry loop, so a call that exhausts retries and raises is still counted (a response hook would miss it). If a single cycle exceeds `LIS_REQUEST_CAP` (default 15000, well above the worst healthy cold-start) it raises `LisRequestCapExceeded` (a `BaseException`, so it bypasses inner `except Exception` and aborts to `__main__`) → Slack CRITICAL + non-zero exit; Sheet1 keeps last-known-good. Counter resets per cycle (at the top of `run_calendar_update`, not in the session factory, so multiple sessions in one cycle accumulate). Scope: gspread/Sheets use their own session (uncounted); blob fetches are bare-requests + bounded. `LIS_REQUEST_CAP=0` disables. Per-cycle count logged for calibration. |
| 5 | **Activity-correlated cadence** | Fast **only** when there is genuine activity (a real meeting on the calendar). Slow otherwise. Load tracks the legislature, not the clock. | 🟡 **In review — PR #198** (2026-07-05). Both workers now fire on a FAST cron and SELF-THROTTLE against ONE structural signal: the calendar worker writes last-full-run + forward **meeting windows** to `Sheet1!AC1` each successful cycle (windows built from the same concrete-time rows the site shows — `Origin ∈ {api_schedule, convene_anchor, legislation_event}`, Standard #3, no text); both workers READ AC1 in their scheduled gate and skip cheaply (**Sheets-only, ZERO LIS**) unless active enough for their tier. Tiers (audit #14): calendar **IN_WINDOW every tick (~15m) · IDLE ~hourly · EMPTY ~3h**; bill **EQUALIZED in-window — IN_WINDOW ~15m · IDLE ~hourly · EMPTY ~6h** (owner 2026-07-05: bill floor votes/report outcomes are as time-sensitive as the calendar during a meeting; bill throttles against its own marker `Bill_Tracker!Z1` (U1 until 2026-09-28), shared windows, and now runs in its OWN concurrency group so the calendar's in-window cycles don't starve it). Crons: calendar `0 */3`→`*/15`, bill `40 */6`→`*/15`. Pure decision logic in `cadence.py` (31 unit tests, `cadence_test.py`). Both failure directions are non-catastrophic + gate fails OPEN (a cadence bug can never silence a worker). Flip to ✅ on merge. |

**UPDATE 2026-07-05:** guardrails 1, 2, 4 shipped, and #5 (activity-correlated cadence)
is now implemented (PR #198) — the sequencing gate below is satisfied. Cadence is no longer
a fixed 3h/6h: both workers fire fast and self-throttle to real meeting windows (fast in-session,
slow when quiet), so the "raise cadence only fast, only when active" posture is now the running
behavior, not a fixed conservative floor. The original guidance is preserved below for context.

## Manual probe protocol (added 2026-07-25 — owner pause: "don't go blindly hitting API endpoints")

The WORKERS are gated in code (`lis_authorization.py` — an unauthorized session physically raises). Ad-hoc
scoping probes run by a human or an LLM session are NOT code-gated — they rely on discipline, and discipline
must be written down. **Every manual probe against LIS (or any state's source) must satisfy ALL of:**
1. **Authorized sessions only** — `sessionCode` ∈ the authorized set ([[knowledge/lis_api_authorization]]:
   currently 20251/20261 + the probe-verified active session). Pre-2025 VA = legacylis only, NEVER the API.
2. **Public-read routes only** — nothing matching the write/admin/partner patterns in
   `tools/parity/consumed_endpoints.json`. If unsure which class a route is, don't call it — check the inventory first.
3. **Minimal volume** — single GETs, no loops, no bulk re-downloads; a scoping question should cost < a dozen
   requests. If it needs more, it isn't a probe — design it as a proper ingest with guardrails #1–#5.
4. **Logged in the write-back** — the session's [[log]] entry names what was probed and with which session code,
   so the next session can audit instead of trusting. (Precedent: the 2026-07-17/25 scoping probes — all 20261,
   all public-read, ~two dozen GETs total, audited on owner request.)

## Cadence policy: meeting-driven, not clock-driven (owner proposal, 2026-06-17)
The right design is **not** "fast during business hours" — it's **fast only when a real
meeting is on the calendar**:

- **Trigger = a structural meeting**, from the Schedule API — an entry with a concrete
  time (a committee/floor meeting), **not** an administrative HISTORY action (referral,
  printing, filing). Structural only (Standard #3 — no text parsing to decide cadence).
- **In a meeting window** (the meeting time + a tail afterward, since votes/reports post
  during and shortly after): bump to **4×/hour (~15 min)** to catch actions within ~15 min
  of posting — a real freshness need for lobbyists, not an arbitrary number.
- **No meeting scheduled** (most of the year, and quiet in-session stretches): drop to
  hourly or the 3h baseline.
- **Nothing on the forward calendar**: slowest tier.

Why this is the *most* defensible pattern: our load **rises exactly when LIS is already
serving that meeting's data and activity is real, and falls silent otherwise** — the
opposite of a blind metronome. It also dissolves the off-season objection from
[[ideas/future_improvements]] Step 5: interim committee meetings still appear on the
calendar off-season, so keying off *actual meetings* (not the session-lifecycle flag)
makes us go fast for those too, automatically, and stay quiet when there's truly nothing.

### Is 4×/hour sustainable? (honest assessment)
**Yes — in a meeting window, paired with guardrails 1–4.** Absolute volume is *low*: a
cycle is ~7 small API GETs + a few Azure-blob reads; 4×/hour is trivial for a government
API and Azure storage (a single analyst refreshing pages generates comparable load). The
two things that would make even a *lower* cadence riskier than necessary, and that we must
fix first:
1. **Re-downloading unchanged blobs** (the 4.7 MB HISTORY 48×/day when it changed maybe
   3×) — guardrail #1 collapses this to download-on-change.
2. **Metronome pattern** — guardrail #2 (jitter).
Backoff (#3, present) and a hard ceiling (#4, to add) are the seatbelts. With 1+2+4 in
place, 4×/hour *inside genuine meeting windows* is comfortably sustainable; **24/7** 4×/hour
is **not** the proposal and should never be the default.

### Compute side is already cheap (so cadence is purely an LIS-politeness question)
The incremental STM (shadow-validated 2026-06-17: 3,645 bills reused, 0 recomputed, exact
match) + the Stage-2 short-circuit make an unchanged cycle ~seconds of our compute. So
raising cadence costs *us* almost nothing — the only constraint is upstream politeness,
which is exactly what this charter governs.

## Sequence before flipping cadence up
1. Ship guardrail #1 (ETag/`Last-Modified` conditional blob fetch — Stage 2).
2. Ship guardrail #2 (jitter) + guardrail #4 (per-source daily cap + alert).
3. Ship the incremental-STM flip (in flight) so cycles are cheap.
4. *Then* ship guardrail #5 (meeting-driven cadence) — fast only in real meeting windows.

## Per-job cadence ledger (every scheduled LIS consumer)
| Job (workflow) | Cadence | Guardrails | Notes |
|---|---|---|---|
| **calendar_worker** (`🤖 Mastermind Ghost Worker 2`) | `*/15 * * * *` (15m offer) → self-throttle: IN_WINDOW ~15m / IDLE ~1h / EMPTY ~3h; + jitter + quiet hours | 1✅ 2✅ 3✅ 4✅ 5🟡 | The charter's primary subject. **PR #198**: 15-min cron only OFFERS a tick; `__main__` reads `Sheet1!AC1` (this worker maintains it) and skips (ZERO LIS) unless in a real meeting window. Off-window ticks exit in seconds, so the old "15m backs up vs ~19m runtime" pile-up is gone (full runs queue only IN a window, where the concurrency lock serializes them by design). |
| **bill_tracker** (`🗂️ Bill Tracker`) | `*/15 * * * *` (15m offer) → self-throttle: IN_WINDOW ~15m / IDLE ~1h / EMPTY ~6h; + jitter + quiet hours | 1✅ 2✅ 3✅ 4✅ 5🟡 | Added 2026-06-22; cadence activity-correlated **PR #198**, then **EQUALIZED with the calendar worker in-window (owner 2026-07-05)** — bill floor votes / committee report outcomes post DURING a meeting, so they ride the SAME 15-min track (only the quiet EMPTY floor differs: ~6h, since bill data is static off-calendar). **Inherits 1/3/4** by reusing `get_armored_session()` + `safe_fetch_csv`. Adds **#2 jitter + quiet hours** via `_scheduled_gate()`, now also **#5**: `_cadence_should_run()` reads the SHARED `Sheet1!AC1` window signal + its OWN marker `Bill_Tracker!Z1` (was U1 until 2026-09-28). **OWN concurrency group** (`bill-tracker`, no longer the `calendar-worker` lock): the calendar worker runs back-to-back ~19-min cycles in a window, so sharing its lock would STARVE this worker off the 15-min track. Parallel runs stay ban-safe — LIGHT job (~7 reads, mostly 304s — `Sponsors.csv` + `Summaries.csv` added 2026-09-28 for co-patrons and summaries: one bulk blob on the same `lisfiles` host as BILLS/HISTORY/DOCKET, never per-bill), shared `.lis_blob_cache` (HISTORY not double-downloaded on overlap), both jittered 0–180s, both request-capped, different runner IPs (≈ one analyst with a couple of tabs). **Per-bill event fill (2026-12-19, [[failures/assumptions_audit]] #181):** HISTORY.CSV froze on 2026-07-30, so the job now makes ONE `GetPublicLegislationEventHistoryListAsync` GET per bill that `BILLS.CSV` shows as newer than our history, **capped at 150 per run**, cached in `Bill_Events` keyed by `Last_actid|date` (a bill is refetched only when LIS records a new action). Cold start 2026-12-19: 510 bills → 4 runs. Steady state: the bills LIS changed overnight, fetched once. **Class list paged (2026-12-20, audit #192):** `LegislationSearch` returns at most 1,000 bills per call and the job read page 1 only (1,000 of 3,645 classified in 2026); it now reads pages until one comes back short, bounded by the universe (a full session: 4 POSTs per run instead of 1; off-season 20271: still 1). |
| **War Room lists** (`war_room_calls.yml`) | once a day, `37 10 * * *` (about 5:37 AM Eastern in winter), after the roster job | 1🟡 2🟡 3✅ 4✅ 5✅ | **Added 2026-12-28, not live until the owner approves.** Per run: the session list, the committee list, `HISTORY.CSV` and `VOTE.CSV` once each, then one subcommittee list per House committee and one roster per subcommittee **that has an open bill waiting for its first vote**. So 0 roster calls before the session, and about 14 + 45 a day at its peak. Everything else comes from our own sheet. No ETag reuse and no jitter: one fetch a day at an odd minute. |
| **backend_worker** (`🤖 Mastermind Ghost Worker (PAUSED)`, `update_database.yml`) | ⏸️ **PAUSED 2026-06-22** (was `*/15 * * * *`, 96×/day) | n/a (paused) | Was a **CHARTER VIOLATION — the project's single biggest ban risk:** raw `pd.read_csv(HISTORY.CSV)` (~4.7 MB) + `DOCKET.CSV` + the bill-list API, **UNCONDITIONAL** (no ETag/304), **no jitter, no request cap, no quiet hours** — a blind metronome re-downloading multi-MB blobs 96×/day. LEGACY text-driven backend feeding the OLD front end (`v2_shadow_test`), being replaced by `bill_tracker` + the new front end (B3). **Owner decision 2026-06-22: PAUSE for now** → its `schedule:` is commented out (manual `workflow_dispatch` still works; trivially resumable). Eliminates the ongoing exposure. See [[log]].

### Two tick sources, one gate (2026-11-02)
GitHub's scheduler is not a clock: on 2026-11-02 it delivered the `*/15` cron for both workers only every
4-7 h (no run from 08:15 to 17:30 UTC), so data age was set by GitHub, not the legislature. A second tick
source now offers the same ticks: the Cloudflare cron that already runs the Slack digest (`wrangler.toml`
`*/15`, Workers Free) calls `workflow_dispatch` on `calendar_worker.yml` and `bill_tracker.yml` with the
REQUIRED input `tick=scheduled` (`worker/ticks.js`). The workers treat that exactly like GitHub's cron
(`cadence.is_scheduled_tick`): quiet hours, the activity-correlated floor and jitter all still apply, so
**LIS load is unchanged** -- only the tick arrives on time. Fail direction: the input is required, so a
dispatch that omits it is rejected (422), never run ungated; a human "Run Now" picks `manual` to bypass.
Duplicate ticks (both sources) are skipped: the cadence markers now record when a cycle STARTED, and a
meeting window allows at most one full cycle per 12 min (`cadence.IN_WINDOW_MIN_INTERVAL`; was 0, which
let a duplicate queued behind a running cycle run in full — Codex #270). The calendar's IDLE/EMPTY floors
gained 10 min (65/185) so start-based timing lands on the same 15-min ticks as before (a calendar cycle runs
~8 min); off-window LIS load is unchanged. Needs the Worker
secret `GH_DISPATCH_TOKEN` (fine-grained token, this repo only, Actions: read & write); without it each
tick logs "not configured" and GitHub's cron remains the only source. The trust-surface guard still judges
liveness on GitHub's `schedule` runs.

### The tick gate: a tick starts a GitHub job only when one is due (2026-11-20)
Every Cloudflare offer used to START a GitHub job, and the worker's own gate then skipped almost all of them (at the
"daily" speed ~190 of ~192 a day). Measured over 28.5 h on 2026-11-19/20: the two ticked workflows plus the accuracy
sentinel that follows each calendar run were ~9,000 of ~11,000 billed Actions minutes a month. Free on a public repo; a
private repo gets 2,000 ([[ideas/going_private]] A1). Now, every time a worker's gate decides (run or skip), it also
writes WHEN its next full cycle could run to the **`Tick_Gate`** tab (`cadence.next_due` asks the same
`classify_tier` + `should_run` in 5-minute steps, with quiet hours; one fixed row per workflow). `worker/ticks.js`
reads that tab (with the service account when set, otherwise the link-shared sheet, like every `/api/sheet` read;
the first version required the key and, measured 2026-11-21, offered every job on the keyless VA Worker) and offers only
the jobs that are due (up to a minute early).
**LIS load is unchanged** (the worker's gate still decides every cycle). **Fail direction:** no service account, an
unreadable tab, a wrong header, a missing row, an unparseable time or a row older than 33 h (the 32 h horizon + 1)
-> that job is offered every tick, exactly as before. GitHub's own `*/15` cron stays on as the second tick source.
**The row moves forward only after success (Codex #279):** the gate computes it from the LAST SUCCESSFUL marker, so a
due cycle that fails stays due and the next tick retries; on the success path the calendar rewrites its row from the
cycle's start with the windows it just wrote, and resets the bill row to "due" (the windows may have changed; the
bill's own gate then rewrites its row). The bill rewrites its row after its own successful write.

### The speed switch (2026-11-16; four speeds 2026-11-18)
Owner 2026-11-18: *"once a day should be the longest cadence, then a 4 hour version, then a super fast, then an
instant — all within the terms and rules."* `cadence_profiles.json` (repo root) holds one word per state, read every
tick by `cadence.profile_for()` and baked into the site at build (`web/vite.config.ts` → Health's freshness limits):

| speed | VA calendar + bill | PA job (export hourly) | CA job (pubinfo daily) |
|---|---|---|---|
| **daily** (longest) | one full run a day (floor 1,435 min, every tier) | one a day | one a day |
| **4h** | at most every 4 h, never faster than fast (bill stays ~6 h when nothing is scheduled) | every 4 h | one a day |
| **fast** (was "normal") | in a meeting every 15 min · meetings ahead ~1 h · nothing ahead ~3 h / ~6 h | hourly on weekdays, once each weekend day (2026-12-26) | one a day |
| **instant** | every scheduled tick (≥12 min apart) at all hours outside quiet hours | hourly (its floor) | one a day (its floor) |
| slow (2026-11-16, kept) | hourly · ~3 h · ~6 h / ~12 h | every 6 h | one a day |

The source's own floor always wins. Quiet hours (23:00–06:00 ET), jitter, conditional fetch and the request cap
apply at every speed. A missing/unreadable file or unknown word reads `fast` (printed). **Set 2026-11-18:** VA daily,
CA daily, NY daily (its job is already a daily cron), PA fast. **PA forecast record** (`forecast_log.yml`, 2026-12-29): started at 5:45 am Eastern by Cloudflare (`worker/daily.js`), with GitHub's 10:47 UTC schedule as the backup; one working run a day, the same export through the same hourly cache, never beside the bill job. **Page check** (`page_check.yml`, 2026-12-29): GitHub's daily 06:37 UTC schedule, usually hours late; it reads only our own sheets. Health: a speed with a promised interval sets the
data-age limit to 1.25 × interval + 7 quiet hours (daily → 37 h; a daily source like CA → 37 h at any speed), so a
switch never raises a false "stale"; `fast`/`slow` keep the learned rhythm. `test_states.py` pins that the site's and
the jobs' speed tables agree; `cadence_test.py` (62 checks) pins the floors and their order.

### Measured delivery — PA's "fast" is not what runs (2026-12-15)
GitHub's cron drops most frequent ticks (the reason VA's ticks moved to Cloudflare, 2026-11-02), and the Cloudflare
tick offers only `calendar_worker.yml` and `bill_tracker.yml` (`worker/ticks.js` `TICK_WORKFLOWS`). PA's job
(`23 * * * 1-5`, speed `fast` = hourly on weekdays) ran **31 times in 17 weekdays (1.8 a weekday, promised 24)**,
Nov 23 → Dec 15; in the last 48 h, 2 of 46 expected. Daily and weekly crons arrive, but late.
**A daily GitHub job runs every day, hours late (measured 2026-12-29):** 465 scheduled runs of 8 daily jobs, up to 100 days each. No day was skipped for good, but a run
typically started 4.5 to 9 hours after its time, at worst 22.6, and the longest gap between two runs was 32.9 hours. A job that must run at a certain hour has to be started by Cloudflare's clock, which starts Virginia's two within minutes.
**Health does not flag it:** at `fast`, PA's data-age limit is the learned rhythm (`rhythmLimitHours`: ≥ 2 × the median
gap), which has learned the slow pace. **Owner call, two honest options:** (a) set PA to `daily` in
`cadence_profiles.json` (matches what runs; Health then gets a real 37 h limit) — free; or (b) offer PA's job from the
Cloudflare tick behind a PA `Tick_Gate` row — real hourly, ≈ +450 Actions minutes a month once private (each run is
billed ≥ 1 min). PA's session ended Nov 30 and the next opens Jan 5, so (a) loses nothing until January.

## 50-state scaling
This charter is **per-source**. Every new state's source gets the same five guardrails and
its own activity-correlated cadence, recorded as a sibling of this page. Never assume an
API that *tolerates* a cadence *welcomes* it for years.

See also [[knowledge/lis_api_authorization]], [[knowledge/lis_api_reference]],
[[ideas/future_improvements]] (Steps 4–6), [[architecture/alerting]], [[index]], [[log]].
