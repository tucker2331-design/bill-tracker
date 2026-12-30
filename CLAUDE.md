# Bill Tracker: how we work here

A bill tracker for advocacy groups that lobby for themselves, staffed by volunteers and inexperienced people. Live sites:
Virginia, Pennsylvania, California. New York collects data only. The owner, Tucker Ward, is not a programmer.

**First, in every thread, even one that is only a question: run the `job` skill.** It is how a thread's notes get saved
before it ends (a lock enforces that). Then read `docs/state/current_status.md`. For anything else, ask the notes before you
research or ask the owner: `python3 tools/brain.py find "<plain words>"`, then `map` if that misses. Open only the lines it
gives.

## Working with the owner
- Plain English, short answers, no jargon. Never ask the owner how to build something; ask only for decisions that are theirs.
- Before a job, post the short brief in `docs/workflow/job_brief.md` and wait for a go. Skip it for a question, a small
  change or fix, or work already approved (the status page's READY list counts). Once approved, keep going until it is done; don't stop to
  check in.
- **Not approved means not built.** Anything that changes what a visitor sees, however small, is a demo first and ships
  exactly as approved: the small details are deliberate (`docs/workflow/approved_designs.md`). A go on the brief is not a go
  on the look. The one exception is a fix that puts a page back to how it was approved.
- Do what was asked. List other problems you notice at the end and leave them alone.
- Every idea the owner raises goes on `docs/ideas/idea_list.md` the same turn. Moving to a new idea never leaves the current
  work half finished.
- Say at once when a file, site or account a job needs is out of reach. Report failures and skipped checks plainly.
- "Research" means reading the whole source yourself, not a summary or a helper's report. If you can't get it, ask first.
- Helper agents only when the owner asks, whatever a skill says (`adhd` included): at most 3 at once, within the budget in
  `docs/workflow/ai_usage_budget.md`.

## What the product must always do
1. **Never guess.** Take values from the official source while running, not typed into the code. When the answer isn't
   known, show "unknown". Write each assumption, how it could break, and the check that would notice, in
   `states/source_register.json` if it is about a source, otherwise beside the code.
2. **Run for years alone, and never fail silently.** Every error, missing value and dropped row leaves a visible, counted
   signal. If a whole feed looks wrong (a sharp drop, a missing column, a frozen date), keep the last good data, stop and
   alert. If one row is wrong, show it as unknown and count it. New data gets an outside check against its source.
   Never quiet a signal because it is usually harmless: tell the real problem apart every time, or keep it showing.
3. **Use the source's own codes and IDs, never the wording of its text,** for anything a user sees. A wrong guess or a hidden
   row costs a lobbyist more than an honest "unknown". Reading text is allowed only for internal checks. Some older code
   still falls back to word lists: keep those correct, and don't add new ones.
4. **Errors say what they are.** Category: `TIMING_LAG` the source hasn't caught up, `PARENT_CHILD` committee and
   subcommittee mixed up, `COMMITTEE_DRIFT` a committee we don't recognise, `API_FAILURE` no usable answer, `DATA_ANOMALY` an
   answer that looks wrong, `UNKNOWN` none of these, so a person looks. Severity: `INFO` expected, `WARN` unexpected but nothing is lost, `CRITICAL` data is wrong,
   lost or at risk.
5. **Sessions, committees and dates come from the source while running.** Fixed settings are only keys, sheet IDs and what
   makes a state itself (its chambers, stages and time zone).
6. **Build for all 50 states, DC, the territories, a federal site and a master site.** How a state works goes in
   its settings (`states/`, `web/src/states/`), what we assume about its data goes in `states/source_register.json`, and neither sits as a quiet assumption
   in shared code. Keep a state's differences; never flatten them (`docs/workflow/the_machine.md`).
7. **Measure before and after.** Every number needs a source and an "out of how many". Check the actual rows, not only the
   count. Never improve a number by hiding or relabelling rows. Mark simulated data as simulated.
8. **No routine work for people.** If a fix is predictable, the system makes it and reports it. Alert a person only for
   something new (`docs/workflow/zero_routine_maintenance.md`).
9. **Names say what a thing is.** On screen: plain words, and no sentence written separately for each case, only one template
   with values filled in. Job titles read `<Where> · <What> · <Kind>` from the lists in `tools/workflow_names.py`.

## Limits that are not ours to bend
- **Virginia (LIS):** nothing before the 2025 session from the LIS API or blob files; use the legacylis.virginia.gov
  downloads, or a source whose terms we have cleared. A lookup you run yourself, outside the scheduled jobs: public pages,
  one request at a time, fewer than a dozen per job, noted in the log (`docs/knowledge/lis_api_safety.md`). Starting a
  scheduled job by hand is fine: its own limits apply.
- **Pennsylvania and California:** bulk files only, never page by page. **Any new source or service:** read its terms and
  pricing first, and add it to the source register.
- **This repo is public.** No keys, emails, team strategy or anything from the owner's personal notes. Team positions and
  notes stay behind the team sign-in.
- Never create accounts, and never ask for a secret in chat. Secrets go straight into Cloudflare or GitHub.

## Doing the work
- **Read the task's page first:** data and sources `docs/knowledge/`; structure `docs/architecture/` (calendar:
  `calendar_pipeline.md`); a bug `docs/failures/` and `docs/testing/`; known silent failures
  `docs/state/open_anti_patterns.md`; New York `docs/ny/README.md` and `docs/ny/project_standards.md` (kept separate until proven
  shared, with its own log and notes).
- **Stuck on an outside system?** Look at what it really returns, not what you remember.
- **Before showing a demo, or proposing a design, name or feature:** follow the `demo` skill.
- **Before calling work done, use it.** A site change: follow the `verify` skill. A data change: run it with
  `--dry-run` where the job has one, or on a copy, and compare the actual rows with the source. A fixed bug gets a test that fails without the fix.
- **Before writing data code:** run `python3 tools/prepush_audit.py` once and read the questions it prints. They are the
  mistakes made here before.
- **Database change:** a new numbered file in `migrations/`. The owner applies it, so list it as their step.
- **Before every commit:** `git add` your files, then `python3 tools/prepush_audit.py --cached`. Fix what fails, and put the
  answers to the questions it prints that apply in the pull request.
- **Changing live data:** copy it, confirm the copy, then change it. Ask before deleting anything you didn't make. When
  unsure, take the choice that loses nothing.
- **Never weaken, skip or edit a check to get past it.** If an alarm limit is truly out of date,
  propose the new one with the measurement behind it, and change it only once the owner agrees.
- **Shipping:** commit, push, open the pull request and merge approved work without asking. Merge only when `design-match`,
  `prepush-audit`, `structural-tests` and `web-build` are all green and every review finding is answered. If the pull
  request is still open, push to its branch; if merged, start a new branch from `main`. Put small related fixes in one.
- **Review:** the review bots on the pull request are the independent review, and nothing merges until one has reviewed its final version, however many rounds that
  takes. If round three still finds new faults, stop patching: simplify the design, then have that reviewed. Answer a valid finding
  with a commit, because they don't read replies. Answer a wrong one with a short reason.

## Saving what we learn
`docs/` is the only memory; never `~/.claude` or project memory. Save as you go, then say so with `python3 tools/brain.py
filed "<what and where>"`; the thread can't stop until you do. Talk and research count: merge their notes too, because
other threads only see `main`. Before a job ends, write down:

| What | Where |
|---|---|
| A reviewer found a real problem | **before** writing the fix: `docs/failures/lessons/<date>-<subject>.md`, opening `## [date] Title` |
| A bug that had shipped is fixed | `docs/failures/bugs/<date>-<subject>.md`, opening `## [date] Title` |
| Its next line | `Labels:`, with the words in `tools/bug_trends.py`, which also prints the counts |
| New silent failure in the code | `docs/state/open_anti_patterns.md` |
| Source quirk, structure change, test result | `docs/knowledge/`, `docs/architecture/`, `docs/testing/` |
| Decision or pull request | `docs/log/<date>-<subject>.md`, new file |
| Owner preference | this file if it applies to every job, otherwise a page in `docs/workflow/`. **Only the owner makes a standing rule:** quote their words and the date in `docs/workflow/rules_register.md`. Your own idea for a rule is a suggestion to them |
| What is active now | `docs/state/current_status.md`: one page, move lines, never pile up history |
| Unfinished work | `open_loop:` at the top of its page, plus a link from the status page |

Every job's log entry answers Decided, Learned, Ideas and Left over (the `job` skill has the form). Every page starts with
a header holding `tags`, `updated`, `status` and `answers:` (the questions it settles, in everyday words, separated by
`|`; and `open_loop:` if it needs one), uses
`[[wikilinks]]`, and is listed in `docs/index.md`. "Standard #N" in older pages means the numbered list above.

## Where the code is
- `bill_tracker.py` writes the bill data; `web/` (the sites) and `worker/` (sign-in, team data) show it.
- `calendar_worker.py` writes the calendar; `pages/ray2.py` is its diagnostic. `pages/ray2.py` and
  `calendar_xray.py` must stay identical, so change both.
- Don't build on `backend_worker.py`, `pages/v2_shadow_test.py` or `xray.py`: old and unused.
- do NOT hardcode a job's schedule in this file or any other page, it goes stale; the one cadence ledger is `docs/knowledge/lis_api_safety.md`.

Why each rule exists, in the owner's words, and what enforces it: `docs/workflow/rules_register.md`.
