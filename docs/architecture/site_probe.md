---
tags: [architecture, health, verification, deploy]
updated: 2026-12-29
status: active
answers: how do we know the live sites are up | is the live site running the newest code | what files is a site built from
---

# Site probe — the live site, read the way a visitor reads it

**Code:** `tools/verification/site_probe.py` · **Tests:** `test_site_probe.py` (80 checks; mutants caught, including each bot fix) ·
**Runs in:** the trust-surface guard (`trust_surface_guard.check_live_site`): VA's guard (every 6 h) and each state's
guard (`state_guard.yml`) for every state with a site (PA, CA; never NY, `site: False`).

## Why (owner, 2026-12-19)

> "we need a way to ensure health into the future without knowing what exactly will break"

Every other check reads the sheets. None looked at the site a lobbyist opens. A deploy that ships a broken bundle, a
Worker that throws, a sign-in gate left open, PA's site built as VA, or a deploy that quietly stopped running would
each leave the sheets perfect and every guard green. [[architecture/shape_watch]] asks "does the data still look like
itself?"; this asks "does the site still work, and is it the code we reviewed?". Neither predicts *which* part breaks.

## Two rows per state (Guard_Status → Health page → incident ledger)

| Row | Passes when | Fails on |
|-----|-------------|----------|
| `check:site` — *Live site works for a visitor* | the page loads with this state's **build stamp**; every script and stylesheet it names loads with its own content type; the 5 security headers equal `worker/headers.js`; `/api/sheet?tab=<bill tab>` without a session is 401/403; `/legislators` answers with the app; `/districts/{lower,upper}.json` are this state's JSON (when the repo has `web/districts/<st>/`) | any one of those; the sign-in gate answering anything else is marked CRITICAL. An unreachable site is `unknown`, never a pass. |
| `check:deploy` — *Live site runs the code on main* | the stamp's commit is on main, and the files the site is built from (`SITE_INPUTS` plus the state's wrangler file) are the same as main's now, or as main's at some point in the last 3 h | a commit that is **not on main** (a branch build reached production); a commit GitHub does not know; a site change waiting > 3 h (the deploy did not run or failed); no stamp. GitHub unreadable → `unknown`. |

Non-OK rows reach the Health page through the generic guard-row path (the label splits at " — " into name and what it
proves) and open an `unverified` incident (`trust_surface:check:site` / `:check:deploy`). No front-end change.

## Why it compares files, not commit dates (2026-12-29)
It used to ask GitHub for commits newer than the live one that touch the site. A branch written before the last merge has older commits, so its merge was invisible: 2 of the last 5 merges that changed the Virginia site (PRs 390 and 422)
would have been missed had their build not run. Every push used to build, so the next one hid it. Once notes-only pushes are skipped, nothing would. Now it compares GitHub's content ids, and dates a change by when it reached main.
`SITE_INPUTS` is proven complete on every pull request by `site_inputs_check.py`; the skip list is on [[workflow/deploy_cloudflare_pages]].

## The build stamp

`web/vite.config.ts` `buildStamp(state)` writes `<meta name="bt-build" content='{"state","commit","built"}'>` into
`index.html`. The commit is `WORKERS_CI_COMMIT_SHA` (Cloudflare Workers Builds), else `git rev-parse HEAD`, else
`"unknown"` (which the probe fails). It is structural: the probe reads a declared field, never minified bundle text.
CI (`structural_tests.yml` → web-build) asserts each of the three builds carries its own state and a 40-hex commit.

## Where each site is

`https://<wrangler name>.<WORKERS_SUBDOMAIN>.workers.dev`, the wrangler file found by its `BILL_TRACKER_STATE` (no
table of file names), so the pending VA rename ([[workflow/va_worker_rename]]) is followed with no edit here.
`WORKERS_SUBDOMAIN` (`tucker2331`) is the account's one workers.dev subdomain: not derivable from the repo, overridable
(`SITE_WORKERS_SUBDOMAIN`, or `SITE_ORIGIN_<ST>` for a custom domain). If it changes, every probe is `unknown` and opens
an incident: drift is loud.

## Measured on day one (2026-12-19, 10:37Z)

- All three live sites: root 200, the 5 headers, bundles 200, anonymous `/api/sheet` 401, deep link 200. No stamp yet
  (the stamp ships with this PR), so all six rows fail until the first stamped deploy; that is the honest state.
- **Finding: the VA site served PR #320's code before it was merged.** `bill-tracker`'s Workers Build for the PR head
  06f1bf5 produced a production Version ID (`bd8738c9…`), and the live bundle contained the District section while
  main did not (`git grep` on origin/main: 0 hits). So VA's non-production branch builds deploy to production. PA has
  them off; CA's fail (reading VA's `wrangler.toml`, [[architecture/multi_state_config]]). Every VA PR push has been
  live to visitors before review. Fixed: branch builds are off on all three sites, read from Cloudflare on 2026-12-29 ([[workflow/deploy_cloudflare_pages]]); `check:deploy` fails if it comes back.
- Local end-to-end (real Worker, stamped builds): VA build as VA → site OK, deploy "NOT on main" (the PR head);
  PA build as PA → OK; the same PA build probed as CA → "built for 'PA', not CA" plus both district files.

## Limits (what it does not see)

- It reads as an anonymous visitor: it cannot see a signed-in page failing to render (the data behind sign-in is
  [[architecture/shape_watch]]'s and the outside checks' job). A signed-in synthetic visitor needs a test account,
  which assistants may not create: an owner decision.
- One probe every 6 h: a site down for an hour between runs is missed. Cloudflare's own status covers outages.
- The 3 h grace assumes builds take minutes; a slow queue (CA's skipped builds, [[architecture/multi_state_config]])
  shows here as "waiting", which is the point.

## Delivery to open tabs (2026-12-19)
The same build stamp also closes the last step: an open tab compares its own stamp with the live index.html every 10
minutes while visible and on return (`web/src/state/release.ts`), and when a different release is live the next in-app
navigation is a full page load. Why: [[failures/assumptions_audit]] #183 (a tab opened before #315 kept showing the old
bill card for hours after the release).

## How visitors' own reads go (2026-12-29)
`/api/health` carries `reads_24h`: every sheet read in the last 24 hours (`read`) and how the bad ones ended. `failed` = Google gave our server no usable answer. `unreached` = the page could not reach our server, then did. `gaveup` = the page used
all its tries. `again`, `copy` and `unsaved` stay 0 until the fixes that use them ship. `null` = could not be counted, never "no trouble". Code: `worker/trouble.js` (one row an hour, kept 90 days), `web/src/state/trouble.ts`.
**Assumes** reads are few enough to count in groups of 25. **Breaks if** Cloudflare stops an instance first: those reads are lost, so the true number is this or higher and a failure rate from it looks worse than it is, never better.
