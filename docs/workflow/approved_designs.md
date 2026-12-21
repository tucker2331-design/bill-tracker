---
tags: [workflow, design, process, ci, rule]
updated: 2026-12-21
status: active
---

# Approved designs ship 1:1 — enforced by a machine, not by memory

> Owner, 2026-12-19, after the live legislator page shipped looking nothing like the approved v6 demo:
> *"i want exactly how we designed it, not close enough. we make tiny detail changes for a reason and i woundnt make
> them if i knew it was a toss up as to if you include them. we need to ensure 1 to 1 everytime."* And: *"the problem
> wasnt you editing outside of your approved upon editing its that you ddint use the approved upon editing once you
> were told to go ahead."*

## The rule

1. **An approved demo is locked byte for byte** in `web/approved_designs/<design>/` with its sha256 in
   `manifest.json`. Nothing in that folder is edited to make a check pass. A new design = the owner approves a new
   demo, and the new file replaces the old one in the same change that rebuilds the page.
2. **The site runs the approved file; it does not redraw it.** The site build (`web/vite.config.ts`) and the check
   (`tools/design_match/check.mjs`) read the SAME approved file through `tools/design_match/approved_port.mjs`: its
   styles, markup and script, inside a shadow root so the site's stylesheet and the page's cannot touch each other.
   A changed approved file or a lift that stops matching **fails the build**.
3. **Zero tolerance.** `design-match` (`.github/workflows/design_match.yml`) renders the approved page and the built
   site's page with the same data, in the same browser, at 1440, 1180 and 390 px, and ONE differing pixel fails. The
   words are compared too, so a failure says in plain text what differs. Before comparing, the check proves itself:
   identical pages pass; one changed letter on the approved side fails; one changed letter in the site's data fails.
4. **A merge needs a green `design-match`.** `tools/hooks/merge_gate.py` (PreToolUse on Bash) refuses any merge whose
   head commit lacks a successful `design-match` check, and fails closed when it cannot read the checks. The standing
   "merge when green" never covered UI without this check; now it cannot.

## The only differences allowed, and where they are written down

| Kind | Where | Example |
|---|---|---|
| **Lift** — a member- or state-specific word in the demo becomes a value from the member's data | `port.json` `lifts`, each with the exact text, the count it must match, and why | "Delaware County" → the county in the data (the demo's data says the same) |
| **Amendment** — a site-wide change the owner approved AFTER the demo | `manifest.json` `amendments`, applied to both sides of the check | `--ink-faint` #727B80 → #889095 ("Fix faint text contrast", #311) |
| **Behaviour** — what a click does, never what is drawn | the header comment of `web/src/views/LegislatorV6.tsx` | a bill opens the bill's page instead of the demo's "this opens the bill page" note |

Anything else that differs is a failure. Each lift and amendment is reported to the owner when it is added.

## What the check normalises (and why each is not a loophole)

- **The site header is held to one height on both sides** (`compare.chrome`): it is the site's chrome, outside the
  compared region, and the live one is 154.5 px — a half pixel shifts every glyph's anti-aliasing below it.
- **A page with more than one inline `<script>` runs them as one, in page order** (v9, 2026-12-21, ends with a small
  second script that moves a row): the site's module and the check's deferred copy both join them, so neither side
  runs a part the other skips.
- **The approved page's script runs after the browser reports its first paint**, as the site's must (a guessed
  "one frame" was late enough locally and too early on CI; the paint signal is the browser's own). Measured 2026-12-19: the
  approved file drawn during load and drawn after its first frame differ by one row of one hairline (the section
  bar's .5 px rule at y = 325.83 px); drawn the same way, approved and site are identical — swept at 1000, 1100,
  1180, 1250, 1300, 1366, 1440 and 390 px, 0 differing pixels at each. Comparing at the same
  moment compares the design, not the timing.
- **The site header above the region is evened out on both sides** (the same height), so the region starts on the
  same pixel. Nothing inside the region is touched.
- **The compared region is laid out afresh on both sides, at the same moment, just before the picture** (it is taken
  out of the layout and put back; no style or design changes). CI, 1180 px, 2026-12-20: the jump bar's half-pixel
  line drew on row 225 in the demo and row 226 on the site, with identical layout boxes (225.828 px on both) and
  identical browser layers. Chrome rounds a half-pixel line inside a scroll container by when that container was last
  laid out; any fresh layout of the site's side moved it to 225. Same rule as the first-paint item above: compare the
  design, not the moment it was drawn. Found with the check's row report plus its diagnostic switches `DM_EXTRA_CSS`
  (both sides) and `DM_SITE_CSS` (site only), which reach into the shadow root and are never set in CI. Two guesses
  were tested and were wrong: the demo header's background blur, and a site wrapper style (`display: flow-root`
  passed only when injected late, which is itself a fresh layout; built into the site it still failed).
- **The viewport is measured from the top of the compared region**, so the page's "fit the map to the screen" sizing
  sees the same room on both sides.

## Not covered (say so, never imply otherwise)

- What a click reveals (dialogs, tooltips, expanded lists) is not pictured; the clicks themselves are exercised in
  a behaviour run when the page changes.
- **No member has the approved page live yet.** No member's data is stored (owner 2026-12-20, no file per member);
  the page asks for its data at view time and, finding none, shows the older page. The check feeds the approved file's
  own sample data, so the design itself is still checked pixel for pixel on every change. A member gets the approved
  page when the shared builder fills their data (open loop on [[ideas/legislator_portfolio]]).

## How the failure happened (so the rule is read with its reason)

[[failures/assumptions_audit]] #185 and [[workflow/gate_scoreboard]] 2026-12-19. In one line: the demo was read
three times and then a different page was built from another page's pattern, and every check tested function, never
fit to the design — the 07-28 "ran and ignored" class again, closed this time by a machine instead of a promise.

Related: [[workflow/design_proposal_protocol]] (how a design gets approved), [[workflow/proposal_audit]].
