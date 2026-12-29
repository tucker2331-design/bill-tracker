---
tags: [ideas, organization, naming, multi-state, plan]
updated: 2026-12-29
status: active
open_loop: Phase 1 DONE 2026-12-20 (every workflow title, the title-keyed trigger, alert wording, Health labels; check = pre-push point 20). Next: Phase 2 (workflow FILE renames + their 17 consumers, one PR), then Phase 3, which has owner-only steps (see "Status and owner steps").
answers: how do we name jobs, sheets and checks
---

# Naming standardization — audit and plan (Phase 1 live)

**Owner, 2026-12-17:** "a standardization audit and plan for update … things like section 9, accuracy sentinel etc,
like I don't know what that means, and I don't want a quippy one-liner for each … I want standardized names so I can
look and understand, and I always know how to find certain projects, especially as we add more states and the master
site."

**The goal:** a name should say what the thing is without a glossary. The fix is a schema that every name follows,
not an explanation attached to every name.

## What was already planned (and what it missed)

| Earlier plan | What it standardized | What it left open |
|---|---|---|
| [[ideas/multi_state_org_structure]] (2026-06-25) | Code folders (`core/` + `states/<code>/`); `<state>_<job>.yml` workflow files; one tab-name set per state workbook; branch names; `scope:` tags on docs | It renamed **files**, not what you **read**: workflow titles, alert subjects, check names and Health labels kept their invented names |
| [[workflow/va_worker_rename]] (2026-11-19) | Cloudflare Workers as `bill-tracker-<state>` (PA, CA done; VA waits on the owner's rename in Cloudflare) | Only the Workers |
| Sheets schema (2026-11, in [[state/current_status]]) | Workbooks named `<Jurisdiction> · <Role>` (VA · Live, VA · Archive, VA · Ops) | Only the workbooks; code and alerts still say "Mastermind DB" |

None of the three was applied to the names a person reads every day: email and Slack subjects, the Health page,
workflow titles in GitHub, and the words in these docs.

## How names look today (measured 2026-12-17)

- **Workflows: 42 files** in `.github/workflows/` (`ls | wc -l`).
  - 4 carry a state prefix (`ca_`, `pa_`, `ny_` ×2). Virginia's 30-odd carry none, so a VA job and an all-states
    job look the same.
  - 6 titles are named after the PR that built them ("PR-C7.1a", "PR-C7.1b" ×2, "PR-C7.1d", "PR-C6.3", "PR-C6.4").
  - 4 titles use invented names: "Mastermind Ghost Worker", "Mastermind Ghost Worker 2", and "Mastermind DB" ×2.
  - One check has three names: the file `accuracy_sentinel.yml`, the title "Accuracy Sentinel (Section 9 +
    unclassified guard)", and in emails "Section 9".
- **Coupling:** 17 source files (excluding build output) refer to workflows by **file name**. These include the
  Cloudflare tick dispatcher (`worker/ticks.js`), the cadence table, the Health page and the watchers
  (`trust_surface_guard.py`, the incident ledgers). A file rename that misses one of them silently stops a job or
  blinds a watcher.
- **"Section 9"** appears in 65 files (code and docs). **"X-Ray"** appears 98 times in code.
- **Cloudflare Workers:** `bill-tracker` (VA), `bill-tracker-pa`, `bill-tracker-ca`.

## The schema (approved and live since 2026-12-20; the exact lists are in `tools/workflow_names.py`)

Every name is built from three parts, in this order:

**`<Where> · <What it's about> · <What kind of thing>`**

1. **Where:** a 2-letter postal code (`VA`, `PA`, `DC`, `PR`), `US` (the federal site), `ALL` (every jurisdiction) or
   `MASTER` (the executive site). Always first, so sorting groups by jurisdiction. See "Scale check" below.
2. **What it's about**, from one fixed list of plain nouns: Bills, Calendar, Votes, Team, Health, Archive, Search,
   War Room, Legislators.
3. **What kind of thing**, from one fixed list. Each word has exactly one meaning:

| Kind | Means | Replaces names like |
|---|---|---|
| **Update** | fetches the official source and writes our copy | Ghost Worker, Mastermind, bill tracker (the job) |
| **Check** | compares our copy to the official source; pass or fail | Sentinel, Tripwire, guard, reconciliation |
| **Watch** | checks that the checks themselves ran | trust-surface guard |
| **Incident record** | the running list of failures and how long since the last one | incident ledger, fire drill |
| **Cleanup** | deletes or trims old data | retention prune, trim |
| **Report** | a one-off or on-demand look, writes nothing | dump, histogram, PR-numbered audits |
| **Probe** | a first look at a new source | probe |
| **Site** | a website people use | (Workers) |
| **Sheet** | a Google workbook | Mastermind DB |

A **check's** name ends with what it proves, in words. The metric is named for what it counts, not where it sits in a
diagnostic page. For example, "Section 9" would become **"meeting actions with no meeting time"**.

**Spellings of one name:**
- **Display** (email subjects, Slack, Health, GitHub titles):
  `VA · Calendar · Check — meeting actions have a meeting time`.
- **File and identifier:** the same parts, lowercase with underscores: `va_calendar_check_meeting_times.yml`.
- **Cloudflare:** the existing `bill-tracker-<state>` pattern stays.

Sample rows, to show the shape. The full table is the audit's first output.

| Today | Standard |
|---|---|
| 🤖 Mastermind Ghost Worker 2 (`calendar_worker.yml`) | VA · Calendar · Update |
| 🗂️ Bill Tracker (`bill_tracker.yml`) | VA · Bills · Update |
| 🛡️ Accuracy Sentinel (Section 9 + unclassified guard) | VA · Calendar · Check — meeting actions have a meeting time |
| 🗓️ Completeness Tripwire (no hidden meeting) | VA · Calendar · Check — no meeting missing |
| 🔭 Trust-surface guard (watches the watchers) | VA · Health · Watch |
| 🧯 Incident ledger (fire drill + status) | VA · Health · Incident record |
| X-Ray (Streamlit page) | VA · Calendar · Report |
| Mastermind DB | VA · Live (Sheet), already named this way in Google Drive |

## Status and owner steps (2026-12-20)

**Owner, 2026-12-17:** the list "all look good"; **2026-12-20:** "go ahead and que the renamings then i just saw that u
never did them anyway." I had asked a second time ("Should I start Phase 1?") instead of starting, and it stalled.

| Phase | What | Who | Status |
|---|---|---|---|
| 1 | All 43 workflow titles (emoji dropped), the one title-keyed trigger (`accuracy_sentinel.yml` → "VA · Calendar · Update"), Slack/alert wording, Health labels (Bad-data stop switch, Job watch, Incident record, Days since the last failure, "Every meeting action has a time", "Storage limits"); a CI check (pre-push point 20, `tools/workflow_names.py`) | Claude | **Done** (PR on `claude/rename-phase1`) |
| 2 | Workflow FILE names (`va_calendar_update.yml` …) and the 17 files that name them, incl. the Cloudflare tick dispatcher; an alias table for GitHub's run history; a test that every named file exists | Claude | Queued, next |
| 3 | Rename the VA Worker `bill-tracker` → `bill-tracker-va` in Cloudflare and add its new address as a Google sign-in origin ([[workflow/va_worker_rename]]) | **Owner** (Cloudflare + Google Cloud consoles) | Waiting on owner |
| 3 | Delete the paused old bills job (`update_database.yml`, paused since 2026-06-22, replaced by VA · Bills · Update). The old page `pages/v2_shadow_test.py` still has a button that starts it, so settle that page first ([[failures/legacy_calendar_versions]]) | **Owner decision**, then Claude | Waiting on owner |
| 3 | Move six finished one-time jobs, listed under this table, out of the way so they needn't be renamed | Claude | **Done 2026-12-29**, to `attic/jobs/`; nothing deleted |
| 3 | Sheet tab renames (Sheet1 → Calendar, Bug_Logs → Alerts, …), each with its code change | Claude, after Phase 2 | Queued |

**The six one-time jobs (checked 2026-12-29).** Each answered one question while the calendar was being built. None has a schedule, and
their results are in [[failures/assumptions_audit]] and [[log]]. `c7_1a_audit` (last run 2026-05-11), `c7_1d_audit` (2026-05-31), `c7_1b_full_validate`
(2026-06-01), and three with no run on record: `c7_1b_namespace`, `legevent_sizing_audit`, `dump_unrecovered_meeting_outcomes`. Some call LIS
when pressed. Checked before moving: no other job, trigger, alarm, Health page, missed-run check, test or script names any of them. Kept on purpose: the storage cleanups, the calendar catch-up, the day-by-day replay, the Slack test, and `witness_histogram`, which is meant for the 2027 session.

Decided by default (say if not): emoji dropped from titles (they don't sort or search); vault page names stay as they
are, only what the product, jobs and alerts show follows the schema. "Section 9" inside code and vault notes changes
with Phase 2/3, not here: Phase 1 is what a person reads on GitHub, in email, in Slack and on Health.

## The plan

**Audit (one session, read-only).**
- List every named thing: workflows (file and title), Workers, sheets and tabs, every check and gate inside a check
  (BALANCE, HISTORY WINDOW, …), alert and email subjects, Health labels, Streamlit pages, and vault page names.
- For each one, give its standard name and every place that refers to it.
- Output: one table on this page. The owner signs off on the schema and the table before anything is renamed.

**Phase 1 — what people read (low risk, but not zero).**
- Change workflow titles (the `name:` line), email and Slack subjects, Health labels, and doc headings.
- **Some titles are keys.** GitHub's `workflow_run` trigger matches a workflow by its TITLE:
  `accuracy_sentinel.yml` starts after each calendar run via `workflows: ["🤖 Mastermind Ghost Worker 2"]`.
  Renaming that title alone would silently stop the after-each-cycle accuracy check (PR #306 Codex review).
  Every title-keyed reference is updated in the same PR as the title.
- The same PR adds a check that every `workflow_run.workflows` entry names a workflow title that exists, so a later
  rename can't break it silently.
- Slack text in `calendar_worker.py` names the job ("Mastermind Ghost Worker 2 (calendar)"); it changes with the title.
- One PR.

**Phase 2 — identifiers (needs care).**
- Rename workflow files and update all 17 consumers in the same PR. The Cloudflare tick dispatcher matters most,
  because a missed rename stops a job.
- Old names that must stay (GitHub keeps run history by file) are listed in a single alias table.
- A test fails if any consumer names a workflow file that doesn't exist.
- Folds into the `core/` + `states/<code>/` restructure in [[ideas/multi_state_org_structure]] where they overlap,
  so files move once.

**Phase 3 — owner-side renames.**
- The VA Worker → `bill-tracker-va` ([[workflow/va_worker_rename]]).
- Any sheet tab renames. These change the gviz readers, so each lands with its code change.

**Keeping it standard (so state 5 and the master site don't drift).**
- A naming check joins `tools/prepush_audit.py`.
- It fails CI on any new workflow, check or alert subject that doesn't follow `<Where> · <What> · <Kind>`, or that
  uses a Kind outside the list.
- New states and the master site then get standard names by default, not by memory.

## Owner decisions before Phase 1
1. The three-part schema and the Kind list above: keep, change, or add words.
2. Emoji in titles: keep as a visual cue, or drop. They don't sort and don't search.
3. Whether the vault's own page names follow the schema too, or only what the product and its alerts show.

## Draft rename list (2026-12-17, for the owner's review)

Owner liked the direction and asked for the full list. Display name first, then the file name it implies. Two kinds
were added to the Kind list while drafting: **Test** (code tests that run on every change) and **Restore** (manual
recovery). Three "What" nouns were added: **Code**, **Source** (the state's official feed) and **Storage** (our sheets).
Marked *(owner)* = only the owner can do it; everything else is a repo change.

### GitHub jobs (42)
1. 🛡️ Accuracy Sentinel (Section 9 + unclassified guard) --> VA · Calendar · Check — every meeting action has a time (`va_calendar_check_accuracy.yml`)
2. 🗂️ Bill Tracker --> VA · Bills · Update (`va_bills_update.yml`)
3. 🧮 Derived Classifier Math Audit (PR-C7.1a) --> VA · Calendar · Report — inferred-meeting math (`va_calendar_report_inferred_math.yml`)
4. ✅ Structural Router Full Validation (PR-C7.1b) --> VA · Calendar · Report — action sorting, full re-check (`va_calendar_report_sorting.yml`)
5. 🔠 EventCode Namespace Dump (PR-C7.1b prereq) --> VA · Calendar · Report — LIS action code list (`va_calendar_report_action_codes.yml`)
6. 🔬 Structural Audit of Section 9 Flagged Rows (PR-C7.1d) --> VA · Calendar · Report — actions missing a meeting time (`va_calendar_report_missing_times.yml`)
7. CA bill tracker (California site) --> CA · Bills · Update (`ca_bills_update.yml`)
8. 🤖 Mastermind Ghost Worker 2 --> VA · Calendar · Update (`va_calendar_update.yml`)
9. 🔍 Cell Count Audit (Mastermind DB) --> VA · Storage · Check — sheet under Google's size limit (`va_storage_check_size.yml`)
10. 🛡️ Code Scan (Semgrep + mypy) --> ALL · Code · Test — security and type scan (`all_code_test_scan.yml`)
11. 🗜️ Compact Session Archive --> VA · Archive · Cleanup — compact old sessions (`va_archive_cleanup_compact.yml`)
12. 🗓️ Completeness Tripwire (no hidden meeting) --> VA · Calendar · Check — no meeting missing (`va_calendar_check_completeness.yml`)
13. 🗺️ Cross-State Bill Scan --> ALL · Bills · Report — similar bills elsewhere (`all_bills_report_similar.yml`)
14. 🩺 Dump Unrecovered Meeting Outcomes (PR-C6.3 triage) --> VA · Calendar · Report — meeting outcomes not recovered (`va_calendar_report_unrecovered.yml`)
15. 🛰️ LIS Endpoint Parity Audit --> VA · Source · Check — LIS feeds return what we expect (`va_source_check_feeds.yml`)
16. 🧪 Golden Tests (worker logic) --> ALL · Code · Test — worker results unchanged (`all_code_test_golden.yml`)
17. 🧯 Incident ledger (fire drill + status) --> VA · Health · Incident record — monthly test (`va_health_incident_record.yml`)
18. ⏩ LegEvent Backfill Burst (one-shot) --> VA · Calendar · Update — one-time catch-up (`va_calendar_update_catchup.yml`)
19. 🔎 Reconciliation Tripwire (Sheet1 vs official minutes) --> VA · Votes · Check — committee votes match the minutes (`va_votes_check_minutes.yml`)
20. 📐 LegEvent Sizing Audit (PR-C6.4) --> VA · Calendar · Report — data size (`va_calendar_report_size.yml`)
21. 📈 Metrics_History Retention Prune --> VA · Health · Cleanup — trim alert history (`va_health_cleanup_alerts.yml`)
22. New York Bill Tracker --> NY · Bills · Update (`ny_bills_update.yml`)
23. New York Calendar Probe --> NY · Calendar · Probe (`ny_calendar_probe.yml`)
24. 🔎 Open States Probe --> ALL · Source · Probe — Open States (`all_source_probe_openstates.yml`)
25. PA bill tracker (Pennsylvania site) --> PA · Bills · Update (`pa_bills_update.yml`)
26. 🗄️ Session Archive (preserve + roll over) --> VA · Archive · Update — save the finished session (`va_archive_update.yml`)
27. 🗄️ Session Archive — restore from version history --> VA · Archive · Restore (`va_archive_restore.yml`)
28. 🔔 Slack Webhook Test --> ALL · Alerts · Test — Slack delivery (`all_alerts_test_slack.yml`)
29. 🔍 State outside checks (PA, CA, NY) --> ALL · Bills · Check — outside checks; each state's run is labelled `PA · Bills · Check` etc. (`all_bills_check.yml`)
30. 🔭 State trust-surface guard (PA, CA, NY) --> ALL · Health · Watch; runs labelled per state (`all_health_watch.yml`)
31. 🧯 State incident ledger (PA, CA, NY) --> ALL · Health · Incident record; runs labelled per state (`all_health_incident_record.yml`)
32. 🔬 STM Order-Invariance Oracle --> VA · Calendar · Check — same result in any data order (`va_calendar_check_order.yml`)
33. 🎬 STM Replay Sim (2026 validation) --> VA · Calendar · Report — 2026 day-by-day replay (`va_calendar_report_replay.yml`)
34. ✅ Structural Tests (golden + drift guards) --> ALL · Code · Test — structure and drift (`all_code_test_structure.yml`)
35. 🧭 Sustainability Audit (time-bomb sweep) --> VA · Storage · Check — capacity, schema, retention (`va_storage_check_limits.yml`)
36. ✂️ Trim API_Cache Columns --> VA · Storage · Cleanup — cache columns (`va_storage_cleanup_cache_columns.yml`)
37. 🔧 Trim API_Cache rows (one-shot) --> VA · Storage · Cleanup — cache rows (`va_storage_cleanup_cache_rows.yml`)
38. 🔭 Trust-surface guard (watches the watchers) --> VA · Health · Watch — every job ran on time (`va_health_watch.yml`)
39. 🤖 Mastermind Ghost Worker (PAUSED) --> delete (paused since 2026-06-22; replaced by VA · Bills · Update) *(owner decision)*
40. 🎯 War Room calls (frozen arm C) --> VA · War Room · Report — vote-call test (`va_warroom_report_calls.yml`)
41. 📊 Docket-drop Histogram --> VA · Calendar · Report — dropped docket entries (`va_calendar_report_docket_drops.yml`)
42. 🧹 Witness Retention Prune (L3b) --> VA · Calendar · Cleanup — trim schedule change record (`va_calendar_cleanup_changes.yml`)

### Sites and sheets
43. Cloudflare `bill-tracker` --> `bill-tracker-va` *(owner: rename in Cloudflare, add the sign-in origin; [[workflow/va_worker_rename]])*
44. "Mastermind DB" / "Mastermind Database" (in code and titles) --> VA · Live (the workbook already has this name in Drive)
45. Tab `Sheet1` --> `Calendar`
46. Tab `Bug_Logs` --> `Alerts`
47. Tab `Metrics_History` --> `Alert_History`
48. Tab `API_Cache` --> `LIS_Cache`
49. Tab `Schedule_Witness` --> `Schedule_Changes`
50. Tab `Guard_Status` --> `Job_Watch`
51. Tab `Incident_Log` --> `Incidents`
52. Tab `Tick_Gate` --> `Job_Schedule`

Tabs 45–52 are read by name by the site and the jobs. Each rename has to land together with its code change, so they
are phase 3. Nobody outside the team sees them, so leaving them is also an option.

### What the Health page, emails and Slack say
53. Section 9 --> Meeting actions missing a meeting time
54. UNCLASSIFIED legislative rows --> Actions not yet sorted
55. UNCONFIRMED (surfaced fail-safe lane) --> Actions waiting for confirmation
56. BALANCE (row conservation) --> Every row read is written or explained
57. ROUTER RESOLUTION (LegEventRoute) --> Actions sorted by LIS's own codes
58. HISTORY WINDOW --> Every history row counted
59. STRUCTURAL COVERAGE --> Actions sorted by codes or meeting links
60. DERIVED volume --> Inferred meetings (cap)
61. STALENESS --> Newest action is recent
62. Circuit breaker --> Bad-data stop switch
63. Trust-surface guard / "watches the watchers" --> Job watch
64. Fire drill --> Monthly incident-record test
65. Days clean --> Days since the last failure
66. X-Ray (Streamlit page) --> VA · Calendar · Report — diagnostics page

## Scale check (owner 2026-12-17: "assuming you've audited for future capacity ... all the other states and a federal site without causing overlap")

Checked the draft against 50 states + DC + 5 territories + a federal site + the master site. Three problems were found
and fixed in the list above; the rules below keep them fixed.

**1. "Where" values: one per jurisdiction, no overlap.**
- A state, DC or a territory: its 2-letter postal code (`VA`, `DC`, `PR`). The 56 codes are all different.
- The federal site (Congress): `US`. No state or territory uses it.
- Every jurisdiction at once: `ALL`. The draft said "All states", which would have been wrong the day the federal site
  exists. File prefix `all_`, which can't be confused with Alabama's `al_`.
- The executive site: `MASTER`.

**2. No lists of states inside a name.** The draft had "PA CA NY · Health · Watch". At 50 states that name grows to
47 codes and changes every time a state is added. A job that runs the same steps for many states is ONE job named
`ALL · <What> · <Kind>`, run once per state from the state registry. Each state's run is labelled
`PA · Health · Watch`, so the per-state result is still findable by its own name.

**3. Capacity: the job folder can't hold one copy per state.** GitHub keeps every workflow in one flat folder (no
subfolders). Today it holds 42 files, 28 of them Virginia-only. Copying Virginia's depth to 56 jurisdictions would mean
roughly 28 × 56 = 1,568 files. So the rule is: one `all_` job with a per-state run whenever the steps are the same;
a state gets its own file only when its source needs different code (today: the four bill jobs, which read four
different sources). The names work either way, because a per-state run and a per-state file share the same display
name.

**Also checked:**
- Workbook names `<Jurisdiction> · <Role>`: each state has its own workbooks, so the same tab names repeat safely
  (`US · Live` works the same way).
- Cloudflare: `bill-tracker-<code>` gives `bill-tracker-us` for the federal site and `bill-tracker-master` for the
  executive site; no two collide.
- "What" nouns fit Congress unchanged (Bills, Calendar = hearings and floor schedule, Votes, Source).
- Sorting: names start with the jurisdiction, so a list of 300 jobs groups by state, then by subject.

**Not yet solved, needs a decision later:** the federal site has two chambers that publish separately. If its jobs
need to be split by chamber, the chamber goes in the descriptor after the dash (`US · Votes · Update — House`), never
as a new "Where".
