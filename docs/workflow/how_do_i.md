---
tags: [workflow, reference]
updated: 2026-12-30
status: active
answers: how do I run the tests | how do I test a fix for a bug | how do I look at the live sheet | how do I read the live data myself | which sheets hold what | which spreadsheet belongs to which state | how do I run one job by hand without writing | how do I start a job by hand | how do I read a job's log | where are the passwords and keys kept | which secrets are there | how do I add a database change | which review bots work and how do I ask for a review | how do I open and merge a pull request | where do I write what happened today | how do I write a log entry
---

# How do I...? The everyday commands

Run and working on 2026-12-30, except the database step (the site build was run by GitHub's check). The rules themselves are in `CLAUDE.md`; this page only says how.

## Look at the live data
Each site's spreadsheet can be read without a key while it is still shared by link; the sites themselves read it through their server, behind sign-in (`worker/sheets.js`). Put its id and a tab name in this address:
`https://docs.google.com/spreadsheets/d/<ID>/gviz/tq?tqx=out:csv&headers=1&sheet=Bill_Tracker`

| Sheet | Its id is in |
|---|---|
| Virginia, live | `wrangler.toml`, `SPREADSHEET_ID` |
| Pennsylvania / California, live | `wrangler.pa.toml` / `wrangler.ca.toml`, `SPREADSHEET_ID` |
| New York | only the GitHub secret `NY_SPREADSHEET_ID` (no site reads it) |
| The archive of finished sessions, and Virginia's records of its own jobs | `calendar_worker.py`, `SESSION_ARCHIVE_ID` and `OPS_WORKBOOK_ID` |

- **Trap:** a tab name that doesn't exist gives you the *first* tab, with no error. Check that row 1's summary (column AA) names the session you wanted.
- A finished session: the tab `Bill_Tracker <session>` ([[architecture/session_archive]]). Damaged or gone: [[architecture/session_restore]].
- Before a change that rewrites data, save this file; after it, save it again and compare the rows. That is the proof.

## Run the tests
- Python: each `test_*.py` in the top folder runs by itself, `python3 test_brain.py`. No key is needed. `.github/workflows/golden_tests.yml` lists what GitHub runs.
- The site: `npm ci --prefix web` once, then `npm run build --prefix web`. To use the site as a person would: the `verify` skill.
- Before every commit: `git add`, then `python3 tools/prepush_audit.py --cached`.
- A fixed bug's test must fail on the old code. Prove it: put the old file back, run the test, see it fail, restore the fix.

## Run a job by hand
- What each job does and what red means: [[architecture/scheduled_jobs]]. When each starts: `python3 tools/scheduled_jobs.py`.
- Start one: `gh api -X POST repos/{owner}/{repo}/actions/workflows/<file>.yml/dispatches -f ref=main -f "inputs[mode]=dry-run"`. The file's `workflow_dispatch` part names its inputs.
- `dry-run` writes nothing. Virginia's bill and calendar jobs have no dry run: `inputs[tick]=manual` writes the live sheet.
- Its log: `gh api repos/{owner}/{repo}/actions/runs/<run>/jobs` gives the job's number, then `gh api repos/{owner}/{repo}/actions/jobs/<job>/logs`.

## Ship a change
1. Push, then open the pull request ([[workflow/push_and_pr]]).
2. Comment `@codex review`; `/gemini review` asks the second bot, until its daily limit. Ask again after every push: it doesn't look at new versions by itself. Answering findings: [[workflow/bot_review_fold_in]].
3. Merge when the final version is reviewed, every finding is answered and the four required checks are green ([[workflow/merge_lock]]). `merge-lock` itself shows red while other checks still run.
4. After it reaches the site: [[workflow/deploy_cloudflare_pages]].

## Write things down
What happened goes in a new file, `docs/log/<date>-<subject>.md`; the `job` skill has the form. Bugs, lessons and the rest: the table in `CLAUDE.md`. Then `python3 tools/brain.py filed "<what and where>"`.

## Keys, and the database
- Keys are only in GitHub (Settings → Secrets, used by the jobs) and in Cloudflare (each site's Worker). Never in the code, a note or a chat. The names in use: `grep -rhoE "secrets\.[A-Z0-9_]+" .github/workflows | sort -u`. New York's setup: [[ny/workflow/owner_setup]].
- The team database (sign-in, positions, contacts) is Cloudflare D1, one per site. A change is a new numbered file in `migrations/`, and the owner applies it in Cloudflare, once per site. Until they do, the site must keep working: `worker/positions.js` shows how.
