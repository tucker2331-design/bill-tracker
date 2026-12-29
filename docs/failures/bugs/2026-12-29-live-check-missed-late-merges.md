## [2026-12-29] The "is the live site up to date?" check could miss a change that was never built
Labels: ALL · health · alarm · looking

**What was wrong.** `check:deploy` asked GitHub for commits dated after the live one. A merge brings in commits as old as its branch, so a branch started before the last merge was invisible. Replayed on real history: 2 of the last 5
merges that changed the Virginia site (PRs 390 and 422). It also did not watch `tools/design_match/approved_port.mjs`, which the build imports; its test only looked for files the build reads, not ones it imports.
**Did it hide anything?** Not that we found: every push started a build, so the next one caught up. Skipping notes-only pushes would have removed that cover.
**Fix.** It compares the site's files on main with the live ones by GitHub's content id, and dates a change by when it reached main. A wrong or cut-short answer is unknown, never a pass.
**Stops it coming back.** `test_site_probe.py` plants a skipped change for every watched file, notes-only merges, and a late-merged branch. `site_inputs_check.py` builds all three sites from only the watched files on every pull request.
