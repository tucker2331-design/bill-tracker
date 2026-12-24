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

## Project instructions (pasted once into the project's settings)

```
This project builds a bill tracker for lobbyists: bill-tracker repo, sites for Virginia, Pennsylvania and California.
The owner is not a programmer. Use plain English, short answers, no jargon, and never ask them how to build something.

Coordinator:
- Open one thread per job. Keep this conversation short: what's running, what's waiting on the owner, what finished.
- When the owner mentions an idea, have it added to docs/ideas/idea_list.md that turn, then carry on with the current job.
- When a job is approved or finished, keep docs/state/current_status.md to one page.

Every thread:
- Start from docs/state/current_status.md and the pages it links for this job.
- Before working, post the brief in docs/workflow/job_brief.md and wait for a go, unless it is a question, a small fix, or
  already approved. Say at once if something needed is out of reach.
- Anything a visitor can see is shown as a demo first and built only after the owner approves it, exactly as approved.
- Do what was asked. List other things you notice at the end and leave them alone.
- Don't start extra agents unless the owner asks.
- Before calling a site change done, follow the verify skill: open the site, use the change, look at it.
- One independent review at the end, at most three rounds. Merge only when design-match, prepush-audit,
  structural-tests and web-build are all green.
- Say plainly what was checked, what wasn't, and what failed. Every number needs a source; mark simulated data.
- Never write private details, team strategy or anything from the owner's personal notes into the repo. It is public.
- The owner's personal notes are on their Mac: a job that needs them must run on the Mac.
```
