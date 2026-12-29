---
tags: [workflow, meta]
updated: 2026-12-29
status: active
open_loop: a way to file notes without collisions is proposed, not agreed or built (last section)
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

If a future session auto-writes a memory to `~/.claude/.../memory/MEMORY.md` (because the harness does so automatically on certain triggers), treat that as a drift. On the next session, migrate the entry into the appropriate `docs/` page and update [[index]] + [[log]].

## Filing at the same time without collisions (proposed 2026-12-29, not built)
**The problem, measured.** All of the last 40 merged pull requests changed `docs/log.md` at the same spot, and at least 19 had to
merge `main` in again first. Ten real log entries replayed as if filed at once:

| Way of filing | Merges that collide | Entries that arrive whole |
|---|---|---|
| today, one shared file | 9 of 10 | 1 of 10 before anyone repairs it |
| git's "keep both sides" setting on the log | 0 of 10 | 10 of 10 (tested on a copy; not tested whether GitHub's own merge button obeys it) |
| one small file per job | 0 of 10 | 10 of 10 |

**The proposal.**
1. Each job adds its own file in `docs/log/`, named by date and subject. `log.md` stays as the older history. `brain.py` and the merge check read both.
2. Each new bug or review lesson gets its own file too, not the next number, because two threads can take the same number. Existing numbers stay: code cites them.
3. The index and counts at the top of those lists are printed on request, not saved, because they change with every bug and so always collide.
4. The status page, idea list and index stay shared; jobs mostly change different lines there.

**Not tested:** parts 2 and 3, and how search ranks the new files. **Next:** the coordinator thread asked to see this before filing changes; build it on
a branch, prove nothing in the old lists is lost, and switch when no other pull request with notes is open.
