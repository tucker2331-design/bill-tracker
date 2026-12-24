---
tags: [workflow, archive]
updated: 2026-12-24
status: archived
---

# CLAUDE.md as it stood before the 2026-12-24 trim

Kept whole. Not live: the rules now live where [[workflow/rules_register]] says.

## Project Standards — Virginia Legislative Bill Tracker

### Owner
Tucker Ward — building an enterprise legislative intelligence platform for lobbyists tracking Virginia General Assembly bills.

### Current Goal
Calendar 100% accuracy vs LIS website. The accuracy metric is in X-Ray Section 9: **meeting actions without times = bugs**. Every action that happened in a meeting (vote, report, reading, recommendation) must show the time of that meeting. Administrative actions (referrals, printing, filing) belong in Ledger Updates with no time expectation. When the bug count hits **0** and unclassified hits **0**, we're done. Testing against crossover week (Feb 9-13, 2026) as the hardest edge case concentration.

**Current active focus and bug count:** see `docs/state/current_status.md`. Do not restate here — that file is the live source.

---

### Persistent Memory — Read `docs/` First

The `docs/` folder is the project **brain**. It is an Obsidian vault of markdown files. **All persistent memory (failure lessons, API quirks, workflow rules, architecture notes, live state) lives there, not in global `~/.claude/` memory.**

#### New York work

New York is now a separate state-brain inside this same vault. For any New York
task, read `docs/ny/README.md` and `docs/ny/project_standards.md` after the root
index/current-status pass. Keep New York source facts, assumptions, validation
metrics, and active state in `docs/ny/` until a shared multi-state abstraction is
proven. Do not source-swap Virginia logic into New York without first scoping,
planning, and testing the New York source contract.

#### At the start of every session (read these first)
1. `docs/index.md` — catalog of every page in the vault. Know what exists before you answer.
2. `docs/state/current_status.md` — what's active right now (NOW / NEXT / RECENTLY LANDED).
3. `docs/state/open_anti_patterns.md` — known silent-fallback debt in the code.
4. `docs/workflow/reasoning_doctrine.md` — the 8 process moves that produce bank-grade work here (measure-first, verify-the-row, fail-open, confirm-before-advance, no silent fallback, structural-not-text, notify-only, write-back).

#### Route by task (read on demand)
| Task involves... | Read FIRST |
|------------------|------------|
| API calls, scraping, data parsing | `docs/knowledge/` |
| Data flow, architecture | `docs/architecture/` |
| Debugging, investigating failures | `docs/failures/` + `docs/testing/` |
| Planning next steps | `docs/ideas/` + `docs/state/current_status.md` |
| Workflow / process / branching / PR rules | `docs/workflow/` |

How jobs run (brief first, one job per thread, ideas logged the turn they are said, demo before anything visible is
built, `verify` skill before a site change is called done): `docs/workflow/project_setup.md` and `docs/workflow/job_brief.md`.

Full routing and the 3-phase protocol: `docs/workflow/three_phase_protocol.md`. That page is authoritative; this file summarizes.

#### Write-back: every session ends with knowledge extraction
Nothing learned in a session may be lost. Route every artifact to the right page in `docs/`:

| Artifact | Lands in |
|----------|----------|
| External code review anti-pattern (Gemini, etc.) | `docs/failures/gemini_review_patterns.md` — **extract BEFORE writing any fix** |
| Bot review on an open PR (Codex / Gemini) | follow `docs/workflow/bot_review_fold_in.md` — implement, re-audit, push (bots review commits, not replies) |
| Bug fixed | `docs/failures/assumptions_audit.md` — numbered, append-only; then re-run `python3 tools/reindex_caselaw.py` to refresh the top `## Index` (B-2; same for `gemini_review_patterns.md`) |
| Framework-level lesson | New page in `docs/failures/`, linked from `docs/index.md` |
| API quirk | `docs/knowledge/` |
| Architecture change | `docs/architecture/` |
| Test result / metric delta | `docs/testing/crossover_week_baseline.md` |
| Idea or trade-off | `docs/ideas/future_improvements.md` |
| PR event (opened/merged/closed) | `docs/log.md` — `## [YYYY-MM-DD] pr \| <title>`, newest at top |
| Change in active focus | `docs/state/current_status.md` — **MOVE-only** (B-1): keep NOW ≤3 / NEXT (ordered) / RECENTLY LANDED ≤5; finishing a task MOVES its line NOW→RECENTLY LANDED and evicts the oldest. Never append history here — that goes to `docs/log.md`. |
| New silent-fallback found in code | `docs/state/open_anti_patterns.md` |
| Work left unfinished on a page | that page's frontmatter `open_loop:` + a link from `docs/state/current_status.md` (`tools/open_loops.py` enforces it) |
| User feedback / preference | New page in `docs/workflow/` or update existing |

**Do NOT write persistent memory to `~/.claude/.../memory/`.** If the auto-memory system writes there, treat it as drift and migrate to `docs/` on the next session. See `docs/workflow/persistent_memory.md`.

#### Obsidian conventions when writing vault pages
- **Wikilinks:** `[[page_name]]` or `[[folder/page_name]]`. Not markdown links (except for external URLs).
- **Frontmatter on every page:**
  ```yaml
  ---
  tags: [category, subcategory]
  updated: YYYY-MM-DD
  status: active | archived | stub
  ---
  ```
- **Update [[index]] whenever a new page is created.** Orphan pages (no inbound link) are a maintenance smell.
- **Append to [[log]]** for every structural vault change, PR event, or decision.

---

### Pre-Push Audit (21 points)

Before every commit. Full version in `docs/workflow/three_phase_protocol.md`. **The mechanical half is now
enforced by a script (B-3): run `python3 tools/prepush_audit.py` before commit; CI runs it on every PR
(`structural_tests.yml` → `prepush-audit`) so an output-value change with no `WORKER_OUTPUT_LOGIC_VERSION`
bump (audit #96), a `ray2.py`/`calendar_xray.py` divergence (point 4), an untagged silent-fallback
literal (points 6/9), or a stranded `open_loop` unlinked from `current_status.md` (point 16, via
`tools/open_loops.py`) FAILS CI. The judgment-only points (2/5/7/11/14/15) print as a checklist — still yours.**

Points 1-9 are the original audit. Points 10-15 were codified in PR-C7.0.5 after the PR-C7 work block surfaced six distinct bug classes during cold-start validation; each entry below cross-references the assumptions_audit lesson that justified codifying it. Point 16 (stranded-work) was codified 2026-07-10 after the §9 residual sat unreachable from the to-do (see [[log]]).

1. **Verb Forms.** For every pattern/keyword list changed, verify ALL conjugations (base, past, present, plural).
2. **Function Scope.** Functions defined BEFORE all call sites. Never inside a conditional / try / loop body.
3. **Doc Version Sync.** Grep `docs/` for any stale version references.
4. **Duplicate File Check.** `pages/ray2.py` and `calendar_xray.py` must stay diff-identical. Streamlit serves `pages/`.
5. **Architecture Conformance.** Matches `docs/architecture/calendar_pipeline.md`. Update the doc if the flow changes.
6. **Zero-Trust Data.** No silent failures. No bare `except: pass`. No bare `continue` without a categorized alert.
7. **Cross-List Validation.** Classification lists — no accidental overlap between NOISE/EVENT/MEETING/ADMIN/FLOOR lists.
8. **Import Resolution from Subpage.** Any new top-level import touched by `pages/*.py` must be validated with `cd pages && python -c "import <module>"`. Parse-clean ≠ import-clean.
9. **Source-Miss Visibility.** Grep the diff for `"Journal Entry"`, `"Ledger Updates"`, `"Time TBA"`, `"TBA"`, bare `continue`, `except: pass`. Each one must have a visible tag / alert / counter beside it. Rule: `docs/workflow/source_miss_visibility.md`.
10. **Function-Scope Shadow Check.** For any function with a local `from X import Y` or `Y = ...` assignment where `Y` is also imported at module level, grep the function body for ALL references to `Y` and confirm every reference appears textually AFTER the local binding. Preferred fix: delete redundant local imports — Python's local-binding rule makes early references raise `UnboundLocalError` regardless of where the local appears textually. See `docs/failures/assumptions_audit.md` #50.
11. **Side-Effect Gating Check.** For any state-carrying side effect (cache persist, state cell write, idempotent re-publication) inside an `if`/`else`/`try`/`finally`, ask: *can this gate ever be permanently true?* If yes AND the side effect is required to RECOVER from that state, the side effect must hoist OUT of the gate to run unconditionally. Grep EVERY enclosing `if` above the call site, not just the immediately surrounding one. See `docs/failures/assumptions_audit.md` #51.
12. **Fallback Liveness Check.** For any `try X, fallback Y` pattern, periodically verify X is still the right primary. A WARN log line that fires every cycle for >24 hours is a bug signal, not a transient. Either delete the dead path or invert the order so the working URL is primary. See `docs/failures/assumptions_audit.md` #52.
13. **Dead-Path Resurrection Check.** When dropping a fallback or simplifying a defensive pattern, grep EVERY function-scope variable that was bound only on the path being removed. Confirm each is either re-bound unconditionally on the surviving path or no longer referenced downstream. Removing dead code can resurrect previously-dead error paths. See `docs/failures/assumptions_audit.md` #52 (Codex fold-in).
14. **Threshold Calibration Check.** Whenever a PR's diff is architecturally significant (changes the worker's row processing pipeline, classifier, recovery surface, or breaker inputs), grep every existing absolute threshold against the new steady-state and flag any that would now trip on healthy operation. Treat any cycle-stable breaker trip as a CRITICAL calibration bug, not a transient. Prefer delta-vs-rolling-baseline thresholds for metrics whose floor depends on system behavior. See `docs/failures/assumptions_audit.md` #53.
15. **Sentinel-Value Collision Check.** For any state cell read or persisted-value load with a default-on-failure path, ask: *"is the default ever a legitimate runtime value?"* If yes, track presence as a separate boolean flag (not encoded by the value being zero / empty / etc.). Same root class as `Optional` / `Maybe`-type-confusion bugs. See `docs/failures/assumptions_audit.md` #53 (Codex P2 fold-in).
17. **Undefined-Name Gate (mechanical, audit #105).** `tools/prepush_audit.py` runs `python3 -m pyflakes` on
    changed worker `.py` files and FAILS on `undefined name`. **Why it exists:** the 0→66 regression was an
    `UnboundLocalError` inside a broad `except`, so it reached production wearing an API-outage costume and
    survived three wrong diagnoses. Pyflakes catches that class statically, before a cycle ever runs.

16. **Stranded-Work Check (mechanical, B-7).** Unfinished work must be reachable from the to-do. A vault page carrying a residual declares `open_loop: <one line>` in its frontmatter, and `tools/open_loops.py` FAILS the audit unless `docs/state/current_status.md` wikilinks that page; a page marked `status: shipped` (or `archived`) may not declare one. Runs on EVERY push — a diff-scoped check would never see the page that *dropped* the link. **Rationale:** `NEXT` was defined as "needs owner infra / a decision", so an unblocked engineering residual had no lane (not NOW, not NEXT) and survived only inside `docs/ideas/`, invisible to every "is the to-do clear?" check — that is exactly how the §9 relative-time residual sat. The new `READY` lane + this check close it. Never trust `status:` alone as a signal: nearly every vault page says `active` (measured 2026-07-10: 65 of 80), so the field carries almost no information.

18. **Secret Scan (mechanical, going private).** `tools/secret_scan.py` FAILS on a live credential shape in any tracked
    file or in any commit the push adds (a key added then removed stays in history). Repo-wide, every push: GitHub's free
    secret scanning stops covering the repo once it is private. See `docs/ideas/going_private.md` A7.
20. **Workflow Names (mechanical, 2026-12-20).** `tools/workflow_names.py` FAILS unless every workflow title reads
    `<Where> · <What> · <Kind>` (fixed lists; Where = one of 56 jurisdiction codes, US, ALL or MASTER), titles are
    unique, and every `workflow_run` trigger names an existing title. **Why:** the owner couldn't tell what "Section 9"
    or "Mastermind Ghost Worker 2" meant; and a `workflow_run` trigger keys on the TITLE, so a rename that missed one
    would silently stop the job it starts. Plan: `docs/ideas/naming_standardization.md`.
19. **Workflow Token Rights (mechanical, 2026-11-22).** `tools/workflow_permissions.py` FAILS unless every
    `.github/workflows/*.yml` declares a `permissions:` block (top level, or in every job) and none uses `write-all`.
    **Why:** 25 of 38 workflows inherited the repo default; when the owner sets the default to Read, a job leaning on the
    old default would break with nothing in the diff to explain it. Declared rights make the setting irrelevant.
21. **Source Register (mechanical, 2026-12-20).** `tools/source_register.py` FAILS when pipeline code reads an outside
    source (a URL on a non-infrastructure host, an LIS blob file, a bulk-file name) that `states/source_register.json`
    does not list with what the shared code assumes about it, how that breaks, and the check that would notice (or a
    plain `unwatched` reason). It also fails on a watcher file that no longer exists and on a stale entry. **Why:** LIS's
    HISTORY.CSV froze for 4.5 months because "the history file keeps up" was an assumption no check owned, and our
    outside checks compare our copy with the source, so a frozen source passes them. The owner's machine image: one
    machine shipped to 50 states, each set up a little differently; the register is the record of what moves per state.
    See `docs/architecture/state_source_register.md` and `docs/workflow/the_machine.md`.

---

### Non-Negotiable Engineering Standards

#### 1. ZERO ASSUMPTIONS
- Never hardcode values derivable from an authoritative source at runtime.
- Static values must have runtime validation that alerts when they drift.
- Every heuristic documented: what it assumes, how it breaks, what runtime check validates it.

#### 2. BANK-GRADE RELIABILITY
- Must run autonomously for years without manual intervention.
- No silent failures. Every exception produces a visible alert in Bug_Logs or the status dashboard.
- Circuit breakers: on anomalous data, stop and alert — don't write bad data.
- Reconciliation: periodically diff output against LIS to catch drift.

#### 3. DATA-DRIVEN, NOT TEXT-DRIVEN
- Structural identifiers (API codes, primary keys, refids) over text parsing.
- **Text parsing is forbidden on the lobbyist-facing path. Structural determinism is required, not preferred.** Text parsing may be used for INTERNAL diagnostics only, validated against structural data. (Sharpened 2026-05-12: the lobbyist surface must be both complete AND structurally correct — never a probabilistic guess, never a hidden row.)

#### 4. SELF-DESCRIBING ERRORS
- No suppressed warnings. Categorize + route.
- Categories: `TIMING_LAG`, `PARENT_CHILD`, `COMMITTEE_DRIFT`, `API_FAILURE`, `DATA_ANOMALY`, `UNKNOWN`.
- Severities: `INFO`, `WARN`, `CRITICAL`.
- `UNKNOWN` → human review.

#### 5. DYNAMIC CONFIGURATION
- Session codes, committee maps, date ranges — derived from LIS APIs at runtime.
- Static config only for API keys and Google Sheet IDs.

#### 6. SCALABILITY TO 50 STATES
- Every VA-specific pattern must be isolated and swappable.
- No logic assuming VA committee structure, naming, or calendar.

#### 7. NO VIBE CODING
- Every change justified by data, not intuition.
- Match rates, edge case counts, before/after metrics.
- If you can't measure it, you can't ship it. **And your metric must have a denominator** — see `docs/workflow/source_miss_visibility.md`.

#### 8. ZERO ROUTINE HUMAN MAINTENANCE
- Architecture must absorb routine variation autonomously. Human notification is for genuine anomalies (data integrity violations, upstream contract breaks, structurally unprecedented variation, security events), not for "X happened, please update the table."
- "Routine" means the variation is predictable in shape, and the architecture has a deterministic way to interpret it. "Anomaly" means it doesn't.
- Operational expression of Standard #6: scaling to 50 states means zero ongoing per-state maintenance, not just isolated patterns. Full statement and architectural options in `docs/workflow/zero_routine_maintenance.md`.

---

### Architecture (at-a-glance)

Full version: `docs/architecture/calendar_pipeline.md`.

1. **bill_tracker.py (backend) + `web/` (React+Vite+TS SPA → Cloudflare Workers static-assets, `wrangler.toml` `[assets]`)** — the lobbyist PRODUCT. `bill_tracker.py` writes the `Bill_Tracker` tab; the SPA reads it via gviz. The old `pages/v2_shadow_test.py` + `backend_worker.py` ("Mastermind Ghost Worker") path is **PAUSED/legacy**, not the product (its job is titled "VA · Bills · Update — old version (paused)").
2. **calendar_worker.py + test_auto_calender.py** — calendar subsystem (job title "VA · Calendar · Update", formerly "Mastermind Ghost Worker 2"); merges into the product at the calendar↔product merge once at 100% accuracy.
3. **pages/ray2.py** (+ `calendar_xray.py` backup) — X-Ray diagnostic. Streamlit serves `pages/ray2.py`. Root `calendar_xray.py` is diff-identical backup. `xray.py` is deprecated.

**Cadence:** do NOT hardcode a worker interval here — it drifts. Both scheduled workers fire on a fast cron and SELF-THROTTLE to real legislative activity (LIS-safety guardrail #5). Authoritative per-job cadence ledger: `docs/knowledge/lis_api_safety.md`.

**File map (what Streamlit serves):**
- `test_auto_calender.py` — Streamlit entry
- `pages/ray2.py` — X-Ray (edit here for X-Ray changes)
- `pages/v2_shadow_test.py` — v2 shadow test
- `calendar_xray.py` — backup of `pages/ray2.py` (NOT served)
- `xray.py` — DEPRECATED

**Data sources (gold standard: LIS)** — magnitudes below are illustrative (2026 session), not contracts; the code derives them at runtime:
- Schedule API — the ~thousands of scheduled meetings, authoritative for meeting times
- HISTORY.CSV — the per-action history blob (~tens of thousands of rows), Azure blob
- DOCKET.CSV — committee meeting bill assignments (Senate committees confirmed)
- Committee API — authoritative committee list (House H## / Senate S## codes)
- Session API — session lifecycle

**Key code concepts:** `build_committee_maps()`, `COMMITTEE_CODE_MAP`, `LOCAL_LEXICON`, `PARENT_COMMITTEE_MAP`, `NORM_TO_CODE`, `resolve_committee_from_refid()`, `find_api_schedule_match()`, bill state machine (`bill_locations`), convene time graph, location resolution priority, noise filter, action classification.

Resolution priorities, full signatures, and history are in `docs/architecture/calendar_pipeline.md`.
