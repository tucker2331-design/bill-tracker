---
tags: [workflow, deploy, hosting, cloudflare, va]
updated: 2026-12-29
status: active
open_loop: the skip list in Cloudflare's Build watch paths, which stops notes-only site builds, is not switched on yet
answers: how does the site get published | why is a merged change not live yet | which pushes rebuild a site | how is the site deployed to Cloudflare | what are the Cloudflare build settings | how does a site change go live
---

# How the sites get published (Cloudflare Workers, not Pages)

**Today.** Each live site is its own Cloudflare Worker, and Cloudflare rebuilds it from the repo root after every merge to `main`.

| Site | Worker | Build | Deploy | Settings file |
|---|---|---|---|---|
| Virginia | `bill-tracker` | `npm run build` | `npx wrangler deploy` | `wrangler.toml` |
| Pennsylvania | `bill-tracker-pa` | `npm run build:pa` | `npx wrangler deploy --config wrangler.pa.toml` | `wrangler.pa.toml` |
| California | `bill-tracker-ca` | `npm run build:ca` | `npx wrangler deploy --config wrangler.ca.toml` | `wrangler.ca.toml` |

All six commands were read off each site's Cloudflare settings page on 2026-12-29. On all three the production branch is `main`, the root directory is `/`, and production builds are on.
- Each site's own pieces: [[architecture/multi_state_config]]; California's steps, the model for a new state: [[knowledge/ca_pubinfo]].
- Whether a site runs reviewed, current code is checked by itself: [[architecture/site_probe]].
- Never accept Cloudflare's offer to rename `wrangler.toml` for another state: that file is Virginia's.

## Which pushes rebuild a site
**Status 2026-12-29:** the repo half and the first Cloudflare setting are done; the second waits on the owner. They asked whether it skips any important process: it doesn't. Checks, reviews, tests, alarms and data jobs run on GitHub, not in
these builds, and each site's own timer keeps running. Only rebuilds that would come out the same are left out.

Cloudflare's free plan runs one build at a time for all three sites. Every push starts builds, notes included, and Virginia's comes last, so a newer push keeps replacing it. On 2026-12-29 Virginia's site stayed on the 17:19 UTC
merge while PR 418, which changes pages, waited.

**Over 45 merges in 23 hours (Dec 28 to 29):** 5 changed anything a site is built from. Virginia got 25 builds, California 31 and Pennsylvania 40. California also got 50 builds for unmerged branches (counted on the newest 20 pull
requests). All of those failed, and they took 96 of the 290 minutes. The free plan gives 3,000 build minutes a month.

**Two Cloudflare settings** (each Worker → Settings → Builds, which has a Production tab and a Previews Base tab). By Cloudflare's docs these can be set there or through its API with a key, never in `wrangler.toml`.
1. **Done 2026-12-29, about 18:40 UTC**, in the owner's Chrome at their request. California: **Previews Base** tab, **Builds for Preview branches**, was on, now off, and still off after a reload. (Cloudflare used to call it "Enable Preview
   Builds" under Branch control.) To undo, switch it back on. It was already off for Virginia and Pennsylvania.
2. **Not done.** All three: **Production** tab, **Build watch paths**. On 2026-12-29 each site had Include `*` and an empty Exclude. Leave Include as it is and put the lines of `tools/verification/site_build_skips.txt` in Exclude. To undo, clear Exclude.

**Why a list of what to skip, not of what to build:** anything new or forgotten still builds. Listing what to build would quietly miss the next new file. On the same 45 merges the list leaves 7 builds for each site, and all 5 real
changes are among them.

**What keeps it safe** (code: `site_probe.py`, `site_inputs_check.py`, both in `tools/verification/`):
- `SITE_INPUTS` names every file a site is built from. Each pull request builds all three sites from only those files and compares every output file with the normal build. A file missing from the list fails it.
- A test fails if a skip rule covers any of those files.
- The live check compares the files themselves, so a site left on an old commit by notes-only merges is up to date, and a skipped change that matters rings after 3 hours ([[architecture/site_probe]]). It also rings if Cloudflare's box is
  filled in wrongly. A failed build is no longer retried by the next notes push, and the same check reports it.

**Changing the skip list:** change the file here and Cloudflare's box together. Taking a line out is always safe.
**Not tested:** Cloudflare's own matching, which needs its dashboard. By its docs, a push with 20 or more commits always builds, so some notes-only merges will too.

**Everything below is history:** the first setup, June and July 2026, written for Cloudflare Pages. Don't follow its steps. "Root directory = `web`" would now skip the sign-in and team code in `worker/`.
The `_redirects` lesson still holds.

## First setup (June and July 2026)

Platform decided 2026-06-18 ([[log]]): **React + Vite on Cloudflare Pages** — chosen over Streamlit for
the rich crossover-timeline interactivity, $0, never-sleeps CDN. The app reads live data client-side from
the Google Sheet via gviz (CORS-open, link-readable), so **a deployed build shows real production data
immediately** — and every push auto-rebuilds, so the flaky local Vite preview is retired.

## What's already prepped in the repo (done)
- `wrangler.toml` (repo root) — the deploy config. The project deploys via **Cloudflare Workers Static
  Assets** (the build log shows `wrangler` deploying a Worker named `bill-tracker` reading root `dist/`, not
  a classic Pages upload). SPA fallback is done here with `not_found_handling = "single-page-application"`.
- `package.json` (repo root) — build shim: `npm run build` → builds `web/` and copies `web/dist` → `./dist`
  (so a repo-ROOT build produces the assets `wrangler.toml` deploys). #196.
- `web/.node-version` = `22` — matches Vite 8's Node requirement so Cloudflare's build env doesn't drift.
- ~~`web/public/_redirects`~~ **REMOVED (2026-07-05, PR that fixed the deploy).** See the SPA-loop box below.

## ⚠️ THE #2 MISTAKE — `_redirects` SPA catch-all loops on Workers Assets
Symptom (build reaches "Deploying" then fails):
```
✘ [ERROR] A request to the Cloudflare API (/accounts/…/workers/scripts/bill-tracker/versions) failed.
  Invalid _redirects configuration:
    Line 4: Infinite loop detected in this rule. This would cause a redirect to strip `.html` or `/index`…
```
Cause: the classic Pages SPA rule `/*  /index.html  200` is **invalid on Workers Static Assets** — Workers
Assets canonicalises `/index.html` → `/`, which re-matches `/*`, so the rewrite loops and wrangler rejects it.
(A classic Pages project would accept the same rule — so this error *is* the proof you're on Workers Assets.)
Fix (done): deleted `web/public/_redirects` and put SPA routing in `wrangler.toml` →
`[assets] not_found_handling = "single-page-application"` (serves `index.html` for any non-asset path, no
loop). If this is ever reconnected as classic **Pages**, `wrangler.toml` is ignored and you re-add
`web/public/_redirects` with `/*  /index.html  200`.

## ⚠️ THE #1 MISTAKE — Root directory MUST be `web`
The app is in `web/`, not the repo root. If Root directory is left blank, Cloudflare runs `npm run build`
at the repo root, finds **no `package.json`** (it's `web/package.json`), and the build fails with:
```
npm error enoent Could not read package.json: ... open '/opt/buildhome/repo/package.json'
```
It will ALSO waste time auto-installing the workers' Python deps (streamlit, altair, …) from the root
`requirements.txt` — another symptom of building at the root. **Setting Root directory = `web` fixes both**
(the build context becomes `web/`, which is pure Node). The wizard hides this field under "Advanced," so it
is the single easiest thing to miss.

### If your build already failed with that error (fix the existing project — no re-create)
1. Open the Pages project → **Settings** → **Builds & deployments** (a.k.a. "Build configuration").
2. Find **Root directory** → set it to **`web`** → **Save**.
3. While there, confirm **Build command** = `npm run build` and **Build output directory** = `dist`.
4. Go to **Deployments** → **Retry deployment** on the failed one (or push any commit to `main`). It builds
   in ~1–2 min, Node-only.

## The one-time connect (owner action — needs YOUR Cloudflare account + GitHub OAuth)
This part cannot be automated from here (it's account creation + OAuth authorization). ~5 minutes, mostly
clicks. **Recommended: the dashboard Git integration** — Cloudflare builds on every push AND gives every
PR its own preview URL (which is exactly the "stop looking at a failing preview" fix).

1. Sign in / create an account at **dash.cloudflare.com** (free).
2. **Workers & Pages → Create → Pages → Connect to Git.**
3. Authorize the **Cloudflare Pages** GitHub app → select the **`bill-tracker`** repo.
4. Set the build configuration EXACTLY (the ⭐ field is the one everyone misses):
   - **Production branch:** `main`
   - **Framework preset:** `Vite` (or "None" — either works)
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - ⭐ **Root directory (under "Advanced"):** `web`   ← REQUIRED; the app lives in `web/`, not repo root
   - (Node version is read from `web/.node-version` = 22 automatically; no env var needed.)
5. **Save and Deploy.** You get a `https://<project>.pages.dev` URL in ~1–2 min. Every push to `main`
   redeploys; every PR gets its own `https://<hash>.<project>.pages.dev` preview.
6. **Record the URL** back here (replace this line): `PRODUCTION URL: <fill in>`.

## Alternative (only if you'd rather keep the build in our CI)
GitHub Actions + Wrangler: add repo secrets `CLOUDFLARE_API_TOKEN` (Pages:Edit template) +
`CLOUDFLARE_ACCOUNT_ID`, and a deploy workflow builds `web/` and pushes `dist/` via `wrangler pages
deploy`. More moving parts, no free per-PR previews — **not recommended for now**, but say the word and
the workflow gets added. (This is also the natural home once the [[audits/fable_2026-07/50_state_scaling_architecture]]
CDN inversion publishes static JSON — at which point the worker, not Cloudflare, owns the build.)

## Notes / gotchas
- **The sheet must stay link-readable** for gviz to work from the Pages domain (the app is client-side).
  This is a pre-launch acceptable exposure (metrics are operational, not secret); the
  [[audits/fable_2026-07/50_state_scaling_architecture]] CDN inversion removes the link-readable
  requirement later by publishing static JSON.
- **Health tab is publicly visible** on this deploy (no gating in the React code). Fine pre-launch; before
  public launch, gate it per [[design/health_operator_tab]] (separate operator Pages project + Cloudflare
  Access email-allowlist). Track that as a launch-blocker, not a today problem.
- **The old Streamlit X-Ray** (`test_auto_calender.py` / `pages/ray2.py`) is a SEPARATE, internal
  diagnostic and is unaffected — it keeps auto-deploying on Streamlit Cloud. This Cloudflare deploy is the
  lobbyist product only.
