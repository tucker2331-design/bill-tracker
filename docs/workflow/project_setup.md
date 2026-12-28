---
tags: [workflow, process]
updated: 2026-12-28
status: active
answers: how is the Claude project set up | what does the owner paste into project settings | what are the owner's next steps to start the project | how do threads work here | how are notes saved before a thread ends | does the job skill load in a project thread | why is a skill unknown in a project thread | how does the filing lock run in project threads | what is the filing lock plugin | what if the filing lock stopped working
---

# One Claude project, one thread per job

Approved by the owner 2026-12-24 ("yes set it up"). Why: one conversation ran from Nov 22 to Dec 24 and 70.8% of its usage
was re-reading itself ([[workflow/how_we_work_audit]]).

## Owner's steps (project created 2026-12-28; the owner says it is working; step 4 not confirmed)
1. claude.ai/code, then Projects, then New project. Add the `bill-tracker` repo, turn the coordinator on, and pick the
   environment named `bill-tracker`.
2. Paste the block at the bottom of this page into the project's instructions.
3. Send this as the first message: *"Start the redlines test. First confirm the filing lock works in this project. Then post
   the brief and help me set the pass mark before anything runs."* Sent 2026-12-28; don't send it again, that test is called off
   ([[ideas/drafting_war_room]] §12).
4. In Cloudflare, set `OWNER_EMAILS` on each site ([[ideas/state_admin_role]]). The tester then refreshes and signs in.
5. After the first few jobs, Claude compares usage with the old thread ([[workflow/how_we_work_audit]]). Expected saving:
   25 to 40%, a guess; 50% only if threads average under about 70,000 tokens.

**What the screens really do (owner's screenshots, 2026-12-28).** "Start from a repository" attaches the repo but sends its own first message, "Start from my recent work", and starts at once: pause it.
The environment is set to **Default**, not `bill-tracker`: change it under the gear, Environment. "Your computer" is on; the redlines test doesn't need it. Instructions go in the settings, not the chat.
**Two look-alike environments exist.** `bill-tracker` is the right one: it can reach the state sources. `design/bill-tracker`, made by accident that day, had an empty website list when checked. If a project
thread is refused by a state site, check which one the project uses. A thread outside the project cannot see that, or message the project.

**What the owner does.** Talk in the one project conversation. Claude opens a thread for each job and lists what needs the
owner. Nothing is pasted per job.

**What Claude does.** Brief first ([[workflow/job_brief]]), one job per thread, every idea on [[ideas/idea_list]] the turn it
is said, [[state/current_status]] kept to one page.

**Project threads in the cloud do not run `.claude/settings.json` hooks.** So the rule that mattered most, no merge unless the
site matches the approved designs, has to be enforced by GitHub on `main`. **On since 2026-12-24** (the owner's ruleset "Checks must pass"): `design-match`, `prepush-audit`,
`structural-tests` and `web-build` must pass, nobody can bypass it, and `main` can't be deleted or force-pushed. Changing it
is an owner step: repo Settings > Rules > Rulesets.

## What saves tokens here, and what could waste them
- Measured on the long session: 70.8% of usage was re-reading and it carried 238,000 tokens on average. A short thread per job is
  what fixes that. The one-page start and short `CLAUDE.md` are the smaller part.
- Anthropic's own guide says a project uses a plan **faster** than one session, because threads can run side by side and the
  main conversation reads their reports. So: one job at a time unless the owner asks for more, small questions answered without
  a thread, and a fresh thread for new work rather than an old idle one.
- Not proven yet. Compare after the first few jobs (Project settings > Usage) with [[workflow/how_we_work_audit]].

## How nothing gets lost when a thread ends
Two locks, because many threads never push code. Neither can judge whether the notes are complete; the sweep in the `job`
skill is for that.

| Lock | When | What it refuses |
|---|---|---|
| Inside the thread (`tools/hooks/filing_gate.py`) | every time it tries to stop | nothing filed since the last message, or notes not yet pushed |
| GitHub (`prepush-audit`) | every merge | no log receipt, an answer that names a page the job didn't change, a page nobody lists, a dead link, a new page that doesn't say what it answers |

- **Where the inside lock runs:** one script, called from two places. `.claude/settings.json` calls it in a session started on
  this one repo. A plugin (`tools/filing_lock_plugin/`), turned on for the owner's Claude account, is for what that file
  can't reach: project threads, and cloud sessions holding several repos. The plugin holds no rules; it finds this repo and
  calls the same script, so changing the lock never needs a new plugin. In any other work it does nothing.
- **It never checks twice.** Each caller notes the message it saw. If `settings.json` noted the same one, the plugin's call
  stays silent; if `settings.json` stops being read part-way, the plugin takes over.
- **How it knows something is unfiled:** it notes the time each message arrives, and compares that with the last `Filed`. The
  conversation file is only an extra, for messages sent mid-work, because project threads were seen without one.
- **Proven in real project threads, 2026-12-28.** A fresh thread posted its last message without filing at 20:31 UTC and was
  stopped with "Not filed yet: nothing was filed since the last message you were sent". It filed, and its second finish went
  through as far as we can see (it said nothing more). The thread that built the plugin was stopped too: it had started before
  the plugin was turned on, and picked it up while running. Not seen in a real thread: the let-go after three refusals, and a
  session holding several repos. Both passed only in tests.
- **If the lock goes quiet,** check that `bill-tracker-filing-lock` is still on at claude.ai/customize/plugins. To put it back,
  zip the contents of `tools/filing_lock_plugin/`, name it `.plugin`, and use Add > Upload plugin. Nothing alerts when it is off.
- **After three refusals it lets go** and shows "NOT FILED", so a stuck thread can't burn the plan.
- **What no lock can do:** stop someone closing a thread by hand, or read a thread's mind. `brain.py start` lists notes that
  other jobs pushed but never merged, so those are found by the next job.
- **The hook came out of the `job` skill (2026-12-28, the owner's call).** Two project threads got "Unknown skill: job" while
  the other four repo skills were listed, and `job` was the only one with a hook. **It worked:** the first thread started
  after the merge (#378, same day) listed `job` and loaded it by name. So projects very likely leave out any skill that
  carries a hook. That is one before-and-after, and the docs don't say it. Don't put a hook in a skill that project
  threads need.
- The GitHub lock is on as well (read from GitHub 2026-12-28: all four checks required).

## Project instructions (pasted once into the project's settings)
The working rules are in `CLAUDE.md`, which every thread reads. This block holds only what the main conversation needs, so
there is one copy of each rule.

```
The owner is not a programmer. Plain English, short answers.
Every thread follows CLAUDE.md in the bill-tracker repo, which starts from docs/state/current_status.md.

Running the project:
- Every thread's first action is the `job` skill, even for research or a question. It turns on the filing lock.
- Don't mark a thread done until it says "Filed" and its notes are merged. If it says "NOT FILED", send it back to file.
- Before starting a thread, and before telling the owner something isn't known, search the repo's notes with
  python3 tools/brain.py find "<plain words>".
- One thread per job, and one job at a time unless the owner asks for more. Answer small questions here without a thread.
- Start a fresh thread for new work instead of waking an old one. Close a thread when its job is done.
- When the owner mentions an idea, get it onto docs/ideas/idea_list.md that turn, then carry on with the current job.
- Post only when something finishes, is blocked, or needs the owner. Keep a short list of what is waiting on them.
- A job that needs the owner's personal notes must run on their Mac.
- Threads here don't run the repo's local hooks, and GitHub refuses a merge until the checks pass: merge only when design-match,
  prepush-audit, structural-tests and web-build are all green.
```
