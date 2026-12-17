---
tags: [ideas, organization, naming, multi-state, plan]
updated: 2026-12-17
status: plan
open_loop: Naming standardization — run the audit (full current→standard table for every workflow, Worker, sheet, check, alert and page), get the owner's sign-off on the schema, then rename in the three phases below.
---

# Naming standardization — audit and plan (queued)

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

## The proposed schema (draft — needs the owner's sign-off)

Every name is built from three parts, in this order:

**`<Where> · <What it's about> · <What kind of thing>`**

1. **Where:** `VA`, `PA`, `CA`, `NY`, `All states`, or `Master` (the executive site). Always first, so sorting
   groups by state.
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
- **Display** (email subjects, Slack, Health, GitHub titles): `VA · Calendar · Check — meeting actions have a
  meeting time`.
- **File and identifier:** the same parts, lowercase with underscores: `va_calendar_check_meeting_times.yml`.
- **Cloudflare:** the existing `bill-tracker-<state>` pattern stays.

Sample rows, to show the shape. The full table is the audit's first output.

| Today | Standard |
|---|---|
| 🤖 Mastermind Ghost Worker 2 (`calendar_worker.yml`) | VA · Calendar · Update |
| 🗂️ Bill Tracker (`bill_tracker.yml`) | VA · Bills · Update |
| 🛡️ Accuracy Sentinel (Section 9 + unclassified guard) | VA · Calendar · Check — meeting actions have a meeting time |
| 🗓️ Completeness Tripwire (no hidden meeting) | VA · Calendar · Check — no meeting missing |
| 🔭 Trust-surface guard (watches the watchers) | All states · Health · Watch |
| 🧯 Incident ledger (fire drill + status) | VA · Health · Incident record |
| X-Ray (Streamlit page) | VA · Calendar · Report |
| Mastermind DB | VA · Live (Sheet), already named this way in Google Drive |

## The plan

**Audit (one session, read-only).**
- List every named thing: workflows (file and title), Workers, sheets and tabs, every check and gate inside a check
  (BALANCE, HISTORY WINDOW, …), alert and email subjects, Health labels, Streamlit pages, and vault page names.
- For each one, give its standard name and every place that refers to it.
- Output: one table on this page. The owner signs off on the schema and the table before anything is renamed.

**Phase 1 — what people read (low risk, no identifiers change).**
- Change workflow titles (the `name:` line), email and Slack subjects, Health labels, and doc headings.
- Nothing keys on these, so the jobs and the watchers are unaffected.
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
