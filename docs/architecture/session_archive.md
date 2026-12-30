---
tags: [architecture, capacity, archive, trends]
updated: 2026-12-30
status: active
answers: where do old sessions go when a new one starts | is the finished session saved before the new one replaces it | can I still see last session's bills | where does an old star or link find its bill | how do I get an older version of a sheet back | what if the copy of the old session fails | where are last session's bills | where are the 2026 bills
---

# Session Archive — preserve every session's output for trend analysis

The [[verification_durability|sustainability audit]] CAPACITY check found the live
workbook ("Test Mastermind") at ~79.7% of Google Sheets' **10M-cell-per-workbook**
cap. The resolution is **separation, not deletion**: each kind of data gets the right
home, and every session is kept (owner requirement, 2026-06-14).

## Every state, every tab: saved before it is replaced (2026-12-29)
Each state's sheet holds one session, and a new session replaces every tab. Until now only Virginia's calendar was saved. California's 2025-26 tabs were replaced on 2026-12-14 with no copy.

`session_copy.py` writes every tab that holds a session into the archive workbook, reads each copy back and compares every cell. A copy is locked and named `<State> <session> <tab> <date> <fingerprint>`, the last part being worked out from the data itself, so a good copy proves itself and one left half made is found and finished by the next run. There is no separate list to keep right.
- **By itself:** each bill job (Virginia, Pennsylvania, California, New York) saves the finished session in the moment before a new one replaces it.
- **If the copy is missing, partial or can't be made:** nothing is replaced. The finished session stays on the site, Health's `publish_held_runs` turns red, and the next run tries again. New York also sends Slack a message.
- **The pages' copy:** the sites can read only their own state's sheet, so the bill list is also kept there, whole, as `Bill_Tracker <session>` (for example `Bill_Tracker 2025_0`), under the same proof and the same refusal. A page must check that row 1's summary names the session it asked for: Google answers a missing tab with the first tab. A list that lacks one of its bills never replaces it. New York has no site, so it has none.
- **By hand:** the job `ALL · Archive · Update` (`session_copy.yml`): `save` makes a copy now, `check` reads every copy back and compares it with its name, `history` lists Google's own old versions, and `recover` saves the finished session one of them holds. Google drops old versions within days on a busy sheet.
- **Committee lists, inside a session too:** when a new list would leave a committee with nobody, the old list is saved first (`keep_members`; Virginia and California now, Pennsylvania with its January 1 release). It decides nothing about the new list, which `shape_watch` still judges. A copy that fails makes the run fail, so Slack is told.
- **Virginia, built again:** `rebuild-check` builds a finished session's list from the state's data and writes nothing; `rebuild` also saves it, only when every bill is there with its latest action and its class. A bill LIS's own class list leaves out, even asked for by name, is saved with the class unknown and named in the log (2026: 8 of 3,645, saved 2026-12-30); more than 1% of them, or a class list not read whole, refuses. A bill carried over gets its closing action only in the next session's list, so bills still behind are asked for there too, up to their last action in the finished session's own file. At most 150 single-bill look-ups a run; a run that isn't whole keeps what it read, and the next goes on from there.
- **Afterwards:** every saved tab is read again once a day, and there are steps for putting a damaged one back: [[architecture/session_restore]].
- **Nothing is deleted.** A tab that changed gets a second copy beside the first, so an emptied tab can't replace a good copy.
- **Left out:** our own logs, Virginia's caches, and Virginia's calendar, which its own job saves (below). A tab nobody has listed is copied.
- **Can't see:** another job moving its own tab to the new session before the bill job does. A copy made ahead of time covers that.
- **Room:** the archive workbook is shared by every state. When a tab doesn't fit, it refuses before copying anything of that tab, and the new session waits.

## The two kinds of data (opposite needs)
- **Working / regenerable scratch** — `API_Cache`, the LegEvent cache, `Schedule_Witness`.
  Re-derivable from LIS/HISTORY. Goal: keep **bounded** (session-prune), not preserve.
  This is what actually fills the cap. *(`API_Cache` row-retention is the owner's parked
  "bigger conversation" — see [[ideas/future_improvements]].)*
- **Product output / trend data** — `Sheet1` (the calendar) + structural vote/committee
  records. Goal: **keep every session, forever**, for cross-session trends.

## The archive
- A SEPARATE workbook, **"Mastermind Archive"** (id `1AA-dCUD…`; canonical = `ARCHIVE_ID`
  in `tools/session_archive/archive.py` — the single source of truth), owner-created and
  shared with the worker's service account as Editor. Its own 10M-cell
  budget → **8 sessions ≈ 4 years**, after which the chain rolls automatically (see Capacity below).
- One clearly-named tab per session: `Session_<code>` (e.g. `Session_20261`).
- The one-time PR-C7.1a audit corpus (`C7_1a_*`) also lives here (moved out of the live book).

## Tooling — `tools/session_archive/archive.py` (`🗄️ Session Archive` workflow_dispatch)
| Mode | Effect |
|---|---|
| `verify` | open BOTH workbooks, list archive tabs — confirms the share. Read-only. |
| `snapshot-session` | copy live `Sheet1` → archive `Session_<SESSION_CODE>` (idempotent). |
| `migrate-c7` | copy `C7_1a_*` → archive (preserve), verify present, then ONLY on `CONFIRM=delete` remove from live. |

`_copy_tab` = `copy_to` + a single atomic `batch_update` (delete-old-then-rename by raw
`sheetId`) — no in-loop full-list fetch, no reliance on the gspread `Worksheet`
constructor / `get_worksheet_by_id` typing (version-robust, 6 Gemini rounds). Shares the
`calendar-worker` concurrency group → never races a worker write.

## Done 2026-06-14 (PR #131)
- `verify` ✅ (share correct) → `snapshot-session 20261` ✅ (`Session_20261`, 37,542 rows) →
  `migrate-c7` copy ✅ (4 tabs, 75,374 rows preserved) → `migrate-c7 CONFIRM=delete` ✅.
- Live workbook **79.7% → 75.3%** of cap (freed ~436k cells; 17→13 tabs).

## Capacity — the archive is a CHAIN, not a workbook (2026-07-31)

Owner: *"is there any way to automate the creation and switching to a new google sheet to make the
archiving last forever?"* **Yes, and it is built.**

**Measured.** Sheet1 is 29 columns; `Session_20261` is 37,837 rows (this page's older PR-#131 figure of
37,542 gives the same answers) = **1,097,273 cells**. Raw division says 9 sessions per workbook; the
250k safety margin costs exactly one, so the number the code acts on is **8** — 8 × 1,097,273 + 250,000 =
9,028,184 fits, a 9th would need 10,125,457. At ~2 sessions/year that is **~4 years**, so the first roll
lands around **2030**. *(This page previously said "scales for years" without a number. It does — 4 of
them.)*

**The roll decision is not a percentage.** "Roll at 80% full" is another magic number and is wrong both
ways: 80% of 10M leaves 2 sessions unused, while a session bigger than the remaining 20% still fails. The
code asks the question the failure actually asks — *does the incoming session fit?* — which is arithmetic
on two measured quantities and needs no constant. `tools/session_archive/capacity.py`, 23 tests.

**The registry is the load-bearing piece, not the creation.** Creating a workbook is one API call; knowing
*which* workbook holds `Session_20351` is the hard part. `Archive_Registry` (a tab in **VA·Ops** — it
cannot live in the archives it indexes, or the index rolls away with them) maps
`Jurisdiction | SessionCode | WorkbookId | WorkbookTitle | ArchivedUTC | Rows | Cols`. **Jurisdiction is
first and is not decoration** (Standard #6): NY archives through the same registry with no per-state code
path. `tools/session_archive/registry.py`, 30 tests.

**Fail-closed everywhere.** `resolve_active` returns `None`, never a default workbook id — a silent
fallback is how session N+1 gets written into a full or wrong book. The genesis id seeds an **empty**
registry only; once any row exists the registry is the sole authority. The registry row is written *after*
`_copy_tab` verifies, so a failed copy never leaves a pointer to a tab that does not exist.

**The worker refuses rather than fails mid-copy.** `_archive_capacity_check` runs *before*
`_archive_completed_session` copies. If the session will not fit it raises, so the session marker does not
advance and nothing is lost — instead of the 2026-04-28 production failure (`APIError [400] … above the
limit of 10000000 cells`) thrown after the whole pipeline had run. At one session of headroom it warns,
giving ~6 months of lead time.

**One step is UNVERIFIED and says so in the code:** `gc.create()` has never been executed here (no
credentials in the dev environment). If a service account cannot own Drive files, creation fails — and the
tool treats that as a hard stop with the exact manual remedy, never as "carry on with the full workbook".
`ARCHIVE_SHARE_WITH` is **required** for a roll: a workbook created by the service account is invisible to
a human until shared, and an archive nobody can open is not an archive.

## The auto-rollover hook (built) — and its quality gate (2026-12-16, open_anti_patterns #19)
The calendar worker archives automatically: when LIS flags a new session, `_archive_completed_session`
(`calendar_worker.py`) copies Sheet1 to `Session_<old code>` and confirms the copy row-for-row before the session
advances (A-2). It first fired 2026-12-15, four weeks early (LIS flagged 20271 on Dec 15) — see
[[knowledge/session_rollover_2026_27]].

**Quality gate.** That first run replaced a good copy (Dec 9: 5 unconfirmed rows) with a sheet caught mid-refill
(5,419 unconfirmed, same 38,123 rows), because the only check was the row count. Now, before replacing an existing
`Session_<code>`, the worker measures both sheets — *unconfirmed* = a non-SYSTEM row whose `Outcome`,
`LegEventRoute`, `RefidClass`, `ScheduleClass` and `Source` classify as unconfirmed under
`structural_router.classify_action`, the same rule as the state cell — and replaces only if the new sheet:

- has at least as many rows, AND
- has an unconfirmed RATE no higher (compared by cross-multiplying, no floats; a larger, better sheet may hold
  more unconfirmed rows).

Otherwise it keeps the existing copy, saves the new sheet beside it as `Session_<code>_<YYYYMMDD>` (a same-day
retry replaces only that beside copy), and raises a `DATA_ANOMALY` WARN alert saying both copies are there. A
live sheet it cannot measure (a column missing) never replaces one it can; a Sheets error while measuring keeps
the existing copy too. With no existing copy it writes the canonical name, as before.

The manual `snapshot-session` tool is NOT gated: a person running it chose to replace (and that is how a better
copy is put back by hand).

**Restoring from version history** (`tools/session_archive/restore_revision.py`, workflow `🗄️ Session Archive —
restore from version history`). Sheets cannot read old versions, but the Drive API can export one (the service
account adds `drive.readonly`). `probe` is read-only: it measures the `Session_<code>` tab in every saved version
by the gate's rule. `restore` (needs a version id + `confirm=restore`) writes that version as
`Session_<code>_rev<id>`, re-reads every cell, and swaps names only if it is as good or better — the current tab is
renamed `Session_<code>_<YYYYMMDD>`, never deleted. Built because the owner asked for the Dec 15 restore to be
done for them (2026-12-16).

**Out of scope.** The **trend-analytics layer** (per-committee survival rates across sessions) READS this archive
and is a separate, later project.
