# Approved designs

Each folder holds a page exactly as the owner approved it (the demo file, byte for byte, its sha256 in
`manifest.json`). Rule and reasons: `docs/workflow/approved_designs.md`.

- The site does not redraw an approved page; it RUNS the approved file (`tools/design_match/approved_port.mjs`, read by
  `web/vite.config.ts` at build time). A changed file or a stale lift fails the build.
- `port.json` lists the only text changes (lifts: a member- or state-specific word becomes a value from the member's
  data file), each with the exact text and the reason. `manifest.json` `amendments` lists later owner-approved
  site-wide changes, applied to both sides of the check.
- `site.json` says which state's build, which route, and what data the site is fed during the check
  (`@fixture` = the approved file's own data).
- `tools/design_match/check.mjs` renders the approved page and the built site's page with the same data in the same
  browser and fails on ANY pixel difference in the compared region. CI runs it on every change
  (`.github/workflows/design_match.yml`, job `design-match`), after self-tests that prove it fails on a one-letter
  change, and `tools/hooks/merge_gate.py` refuses a merge while it is not green.

Changing a design means the owner approves a new demo; the new file replaces the old one here in the same change that
rebuilds the page. Nothing in this folder is edited to make a check pass.
