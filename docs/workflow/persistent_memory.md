---
tags: [workflow, meta]
updated: 2026-12-29
status: active
open_loop: new entries are still accepted in the three old lists; close that once no open pull request adds one (last section)
answers: where do I save what I learned | does Claude have its own memory | why do merges collide on the log | how could threads file notes at the same time
---

# Persistent Memory Routing

**For this project, `docs/` is the brain.** Not global `~/.claude/...` memory. Not chat history. Not CLAUDE.md buffers.

## The rule

When the LLM would ordinarily save a persistent memory (user preference, project fact, failure lesson, workflow rule, API quirk), it writes to a page in `docs/` instead. See the routing table in [[workflow/three_phase_protocol#PHASE 3: Write-Back Mandate]].

When the LLM starts a new session, it reads [[state/current_status]], then only the pages that job needs.

## Why

1. **Visibility.** Obsidian is the visual interface. The user browses `docs/` in Obsidian with graph view and backlinks — not `~/.claude/`.
2. **Version control.** `docs/` is git-tracked. Knowledge changes have diffs, history, and can be branched/reverted.
3. **One source of truth.** Two memory systems means facts drift. One vault, one answer.
4. **Portability.** If the project ever moves to a different LLM or a different machine, `docs/` travels with the repo. Global memory doesn't.

## Migrated entries (2026-04-16)

Two entries from `~/.claude/projects/-Users-tuckerward-Documents-Projects-bill-tracker/memory/` were moved into this vault:

| Old location | New home |
|--------------|----------|
| `feedback_always_push.md` | [[workflow/push_and_pr]] |
| `project_tba_discovery.md` | [[knowledge/tba_times]] |

The old global files are left in place (the Claude auto-memory harness may re-write them) but this vault is now canonical. If content diverges, `docs/` wins.

## If the auto-memory system writes to global memory anyway

If a future session auto-writes a memory to `~/.claude/.../memory/MEMORY.md` (because the harness does so automatically on certain triggers), treat that as a drift. On the next session, migrate the entry into the appropriate `docs/` page and update [[index]] and `docs/log/`.

## Filing at the same time without collisions (built 2026-12-29)
**The problem, measured.** All of the last 40 merged pull requests changed `docs/log.md` at the same spot, and at least 19 had to
merge `main` in again first. Ten real log entries replayed as if filed at once:

| Way of filing | Merges that collide | Entries that arrive whole |
|---|---|---|
| today, one shared file | 9 of 10 | 1 of 10 before anyone repairs it |
| git's "keep both sides" setting on the log | 0 of 10 | 10 of 10 (tested on a copy; not tested whether GitHub's own merge button obeys it) |
| one small file per job | 0 of 10 | 10 of 10 |

**Built: one page per job.** Each job adds `docs/log/<date>-<subject>.md`: the same receipt, no header, no index line. [[log]] keeps the older entries, unmoved.
- The merge check refuses a job with no entry, a half-written one, or a page named so that search would miss it.
- An entry added to `log.md` still counts, so a branch started before the change isn't refused.
- The thread lock needed no change: it looks for saved and pushed notes anywhere in `docs/`.
- `find` treats every page in `docs/log/` as part of the log. Tested on all 519 old entries (493 here, 26 New York), searching each by its own title: every one found
  before and after, and the same results in the same order when the 493 were split into their own pages on a copy.

**Built: one page per bug and per review lesson (2026-12-29).** `docs/failures/bugs/<date>-<subject>.md` and `docs/failures/lessons/<date>-<subject>.md`, opening with
`## [date] Title`; a bug's next line is its `Labels:`. Cite one by its page name. The numbered entries (#1 to #227, #1 to #104) stay where they are, because code cites them.
- The counts by kind, and the list of all titles, are printed on request (`tools/bug_trends.py`, `tools/reindex_caselaw.py --list`), not saved, because they changed with every bug.
- Refused before a commit and on GitHub: a bug with no labels, a badly named file, a missing title, a file search can't see. A numbered entry added the old way still counts.

**Left to do:** stop accepting new entries in the three old lists once no open pull request adds one there. New York's own log and register are unchanged.
The status page, idea list and index stay shared; jobs mostly change different lines there.
