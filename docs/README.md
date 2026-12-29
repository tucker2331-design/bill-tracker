---
tags: [meta, vault]
updated: 2026-12-29
status: active
answers: how is the notes folder organised | where do I start in the notes
---

# Project Brain — Vault Entry

This folder is an **Obsidian vault**. It's the single source of truth for everything the project has learned about itself: architecture, domain knowledge, failure lessons, workflow, and live state.

Open this vault in Obsidian (point Obsidian at this `docs/` directory). Start at [[state/current_status]].

## How this vault works

The pattern is the **LLM-Wiki** approach (a general convention for persistent, LLM-maintained knowledge bases — not a specific repo or library):

- **You** curate sources, ask questions, direct exploration.
- **The LLM** reads sources, writes wiki pages, cross-references them, keeps the index and log current, flags contradictions.
- **Obsidian** is the visual interface — graph view, backlinks, Dataview.
- **Git** is version control — the whole vault is markdown files committed to the repo.

## Entry points

1. [[state/current_status]] — start here; then `python3 tools/brain.py find "<plain words>"` or `map`; [[index]] is the full catalog.
2. [[state/open_anti_patterns]] — known silent-fallback debt in the code.
3. `docs/log/` — one page per job, named by date; [[log]] holds the older entries.

For New York work, start at [[ny/README]] after this page. The NY section is
intentionally separate while the New York engine is being scoped and validated.

## For the LLM maintaining this vault

Read [[workflow/persistent_memory]] first. The short version: **this vault is THE brain for this project**. Not global `~/.claude/` memory. All persistent memory writes land here.

The operating lifecycle is in [[workflow/three_phase_protocol]]:
- **Phase 1 — Context routing:** read [[state/current_status]] first, then the specific pages relevant to the task.
- **Phase 2 — Pre-push audit:** run `python3 tools/prepush_audit.py --cached` before every commit; the full points are in [[workflow/three_phase_protocol]].
- **Phase 3 — Write-back:** every lesson, API quirk, failure, metric delta, and PR event gets filed back into the vault before the session ends.

## Vault structure

| Folder | Holds |
|---|---|
| `state/` | what is active now, and known problems in the code |
| `log/` and `log.md` | what happened, one page per job; older entries in the one file |
| `workflow/` | how we work, and why each rule exists |
| `architecture/` | how the system is built |
| `knowledge/` | sources: what they give, their quirks and their terms |
| `testing/` | measurements and what they showed |
| `failures/` | bugs (`bugs/`), review lessons (`lessons/`) and post-mortems |
| `design/`, `ideas/` | how screens should look; what to build next |
| `legal/`, `audits/`, `research/` | legal notes, past audits, background reading |
| `ny/` | New York's own notes, with its own index and log |

[[index]] lists every page.

## Conventions

- **Wikilinks:** `[[page_name]]` or `[[folder/page_name]]` (not markdown links, unless linking to an external URL). Obsidian's graph view and backlinks need this syntax.
- **Frontmatter on every page:**
  ```yaml
  ---
  tags: [category, subcategory]
  updated: YYYY-MM-DD
  status: active | archived | stub
  ---
  ```
- **One concept per page.** Split if a page covers two things.
- **Cross-reference, don't duplicate.** If a fact belongs on page A, link to it from B rather than copy.
- **Update on touch:** bump the `updated:` field when revisiting a page.
- **Log every structural change:** add a page in `docs/log/` (`<date>-<subject>.md`, no header needed) that opens with the `## [YYYY-MM-DD] <kind> | <title>` prefix.

## Obsidian settings recommendations (optional)

- **Files and links → Attachment folder path:** `raw/assets/` (for clipped images — not yet used in this vault).
- **Hotkey:** bind "Download attachments for current file" (useful for future web-clipped sources).
- **Dataview plugin:** install to generate dynamic tables from the frontmatter. Example query:
  ````
  ```dataview
  TABLE updated, status FROM "failures" SORT updated DESC
  ```
  ````
- **Marp plugin** (optional): for generating slide decks from wiki pages.

## When the user asks "where do you log mistakes?"

Answer: **inside this vault.** Specifically:
- Line-level bug fixes → a page each in `docs/failures/bugs/`; older ones are numbered in [[failures/assumptions_audit]]
- Code-review anti-patterns → a page each in `docs/failures/lessons/`; older ones are numbered in [[failures/gemini_review_patterns]]
- Framework-level lessons → a new page in `failures/`, linked from [[index]]
- Live debt → [[state/open_anti_patterns]]

## Relationship to the codebase

The codebase at repo root (`calendar_worker.py`, `pages/ray2.py`, `backend_worker.py`, etc.) is the **raw** layer — immutable to this vault's LLM. The vault describes the code; it does not duplicate it. When the code changes, the vault is updated to reflect new reality — but the code is not edited from the vault.
