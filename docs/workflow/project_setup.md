---
tags: [workflow, process]
updated: 2026-12-24
status: active
---

# One Claude project, one thread per job

Approved by the owner 2026-12-24 ("yes set it up"). Why: one conversation ran from Nov 22 to Dec 24 and 70.8% of its usage
was re-reading itself ([[workflow/how_we_work_audit]]).

**What the owner does.** Talk in the one project conversation. Claude opens a thread for each job and lists what needs the
owner. Nothing is pasted per job.

**What Claude does.** Brief first ([[workflow/job_brief]]), one job per thread, every idea on [[ideas/idea_list]] the turn it
is said, [[state/current_status]] kept to one page.

**Project threads in the cloud do not run `.claude/settings.json` hooks.** So the rule that mattered most, no merge unless the
site matches the approved designs, has to be enforced by GitHub on `main`. **NOT ON YET (2026-12-24):** Claude's access
cannot change repo settings, so the owner turns it on: repo Settings > Rules > Rulesets > New branch ruleset; enforcement
Active; target the default branch; "Require status checks to pass" with `design-match`, `prepush-audit`,
`structural-tests` and `web-build`. All four reported on every pull request checked (#342 to #347), and nothing pushed to `main` outside
a pull request in the 60 days before. Until then the instructions below are the only guard in cloud threads.

## What saves tokens here, and what could waste them
- Measured on the long session: 70.8% of usage was re-reading and it carried 238,000 tokens on average. A short thread per job is
  what fixes that. The one-page start and short `CLAUDE.md` are the smaller part.
- Anthropic's own guide says a project uses a plan **faster** than one session, because threads can run side by side and the
  main conversation reads their reports. So: one job at a time unless the owner asks for more, small questions answered without
  a thread, and a fresh thread for new work rather than an old idle one.
- Not proven yet. Compare after the first few jobs (Project settings > Usage) with [[workflow/how_we_work_audit]].

## Project instructions (pasted once into the project's settings)
The working rules are in `CLAUDE.md`, which every thread reads. This block holds only what the main conversation needs, so
there is one copy of each rule.

```
The owner is not a programmer. Plain English, short answers.
Every thread follows CLAUDE.md in the bill-tracker repo, which starts from docs/state/current_status.md.

Running the project:
- One thread per job, and one job at a time unless the owner asks for more. Answer small questions here without a thread.
- Start a fresh thread for new work instead of waking an old one. Close a thread when its job is done.
- When the owner mentions an idea, get it onto docs/ideas/idea_list.md that turn, then carry on with the current job.
- Post only when something finishes, is blocked, or needs the owner. Keep a short list of what is waiting on them.
- A job that needs the owner's personal notes must run on their Mac.
- Threads here don't run the repo's local hooks, so nothing stops a bad merge for you: merge only when design-match,
  prepush-audit, structural-tests and web-build are all green.
```
