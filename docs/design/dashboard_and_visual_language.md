---
tags: [design, health, frontend, ui]
updated: 2026-07-13
status: active
answers: how do we avoid the AI-built look | how should alerts look on Health
---

# Alerts as STATE not stream + the 2026-07-07 de-AI pass (applied)

Owner directive (2026-07-07): the Health alerts "need real thinking and fixing… back up and zoom out,
consider how a human looks at this, look into how other dashboards do things"; and **"these colored boxes
scream AI built all over our site."** The visual-language canon (restraint, least-visible-means, saturated
colour is exhausting) is already researched in depth — see **[[design/reading_notes]]** (Few *Information
Dashboard Design* Ch4.2.7 / 7.1.3 / 7.3.1 — the "screams-AI fix, verbatim") and **[[design/information_display]]**
(the north-star + punch-list, PL-8 bullet graphs). This page adds the one thing those don't cover — the
**alert-feed architecture** — and records what was actually changed this session so the canon → applied gap
is visible.

## The new idea: an alert feed is STATE, not a stream

The Health alert panel was a raw **append-only log**: every alert that ever fired, forever, grouped by exact
message text, with internal Python tuple dumps leaking through. That is a debug feed. Every fix I shipped
just *added* a new-style row on top of the old ones, so nothing ever cleared — the owner asked for
self-clearing twice and never got it. How mature status tools (StatusPage / GitHub / Vercel / Datadog /
PagerDuty / Sentry) behave instead:

1. **One verdict at the top** answering the only question a human asks: *do I need to do anything?*
2. **Current STATE, derived from the latest evaluation — not history.** A recovered monitor flips back to OK
   by itself. **This is the self-clearing**: a condition is "active" iff it fired in the most recent cycle;
   the moment the worker stops emitting it, it drops out of the active view. No human "acknowledge".
3. **Resolved → a separate, collapsed history**, rolled up so it's a summary, not a wall.
4. **Group by CONDITION, not exact text** — normalise away volatile numbers/dates/ids so a per-bill
   explosion ("Malformed row for SB587…", "…SB420…") collapses to one row with a count.
5. **Honest, rare severity.** Green/neutral by default; a benign INFO (blank upstream rows, an overnight
   cadence gap) is a quiet note, never an amber "Heads up" competing with real problems.
6. **No internal representation on the face** — plain sentence, debug tail stripped.

### How it maps onto our data (no worker change)
`Metrics_History` already appends one `system_metrics` row + that cycle's `system_alert` rows, all stamped
with the cycle timestamp. So the frontend derives state honestly: `latestCycleTs = max(ts)`; a condition is
**active** iff `lastTs ≥ latestCycleTs − ~6min` (well under the ~15-min in-window cadence); older conditions
self-resolved. Cleared conditions roll up by category ("Timing lag — 289 distinct, 336× total, last 4d
ago"). Implemented in `web/src/views/Health.tsx` (`alertModel`, `groupConditions`, `conditionStem`,
`cleanMessage`, `AlertsPanel`, `ClearedHistory`). The self-clearing is a *reinterpretation* of the existing
log — the worker keeps its full audit trail; the UI shows state.

## De-AI pass — what changed 2026-07-07 (applying the canon)
Per Few's "delineate with the LEAST VISIBLE MEANS" + "saturated colour is exhausting" (already in
[[design/reading_notes]]): **colour must encode state a human needs at a glance; if removing it leaves the
screen calmer without losing meaning, it was decoration.**

| Offender (a filled "colored box" = the AI tell) | Fixed to |
|---|---|
| `.hl-sev` severity pills on every alert row | a single 8px status **dot** |
| Alert feed = a wall of every past alert | verdict line + active-only + collapsed per-category history |
| `.hl-breaker` filled ok/trip pill | dot glyph + neutral text |
| `.hl-skew.danger` red box fill | red **dot**, no box |
| `.trust .pill` header freshness/tracking pills (filled green/red) + ●🗓✓ emoji chrome | dot (CSS `::before`) + neutral text, emoji removed |

### Still filled, deliberately NOT changed this pass (owner's aesthetic call — show, don't silently redo)
- Bill **outcome chips** (Signed / Vetoed / Awaiting / …) on cards + Today counts — colour here is
  *functional* (consistent outcome coding), and restyling the core product surface is a bigger call. Flag to
  owner before touching.
- The **Tracking / Full GA** segmented control — a legitimate toggle-with-selected-state pattern, not a tell.

## The "AI-generated UI" tells — researched 2026-07-08 (owner: "look online at what feels AI")

Owner rejected two rounds of tag redesigns as "still very AI-esque" (both the remove-the-box "colored word"
and the deeper-fill-with-shape-tweak). Web research settled *why*. Sources:
[DEV — every tell that makes a UI look AI-generated](https://dev.to/kiwibreaksme/i-catalogued-every-tell-that-makes-a-ui-look-ai-generated-my-own-tool-kept-failing-the-test-n52) ·
[Smart Interface Design Patterns — Badges vs Pills vs Chips vs Tags](https://smart-interface-design-patterns.com/articles/badges-chips-tags-pills/).

The catalogued tells (it's the **combination** that reads "an AI made this", not any one):
1. **Rainbow status lists** — every row a differently-coloured badge, *including states that should be grey*.
   "Colour means *look here*; paint every row and nothing means anything." **This was our #1 offender** — six
   pastel outcome fills, one per outcome. THE fix is not shape, it's draining the rainbow.
2. **Pastel-filled rounded chips** — soft candy tints (lavender/mint/peach) at pill radius, the generic
   component-library badge (shadcn/Tailwind default). A deeper fill + corner tweak does NOT escape it.
3. **The one default accent** — indigo `#4F46E5`/`#5E6AD2` everywhere. Pick one *signature* accent instead.
4. **Icon-in-a-pale-chip repeated** on every card; emoji as UI icons (uncontrolled hues); centred hero +
   gradient headline + sparkle badge; pure `#000` on white. Any single one is defensible; together = AI.
   *Corollary:* every escape route, once popular, becomes the next tell — this is an arms race, not a checklist.

**7. The status DOT on everything** (owner 2026-07-08, researched: [Carbon status indicators](https://carbondesignsystem.com/patterns/status-indicator-pattern/) · [Mobbin status dot](https://mobbin.com/glossary/status-dot) · [Smashing real-time dashboards](https://www.smashingmagazine.com/2025/09/ux-strategies-real-time-dashboards/)).
A single status dot is a legitimate, purpose-built component (shadcn `Status`, Carbon) — BUT a dot next to
*every* item, all the **same colour** (three green dots: Bills✓ Calendar✓ Tracking✓), carries no
information and reads as the shadcn/AI-default "dot on everything." **Rule: a dot must vary to earn its
place.** For "last updated / as of", the professional pattern is a plain **timestamp line** ("updated 5h
ago"); a coloured dot appears only when a clock goes **stale** (green→red). This means the earlier de-AI
pass (pills→dots) was only half-right — dots beat filled pills, but *dots-on-everything is still a tell*.
Applied to the top bar (redesign 2026-07-08): drop the three green dots → plain timestamps, reserve one dot
for the stale state.

**The professional inverse (what we adopted):** uniform, **neutral** containers; colour **reserved for
meaning**, applied sparingly and semantically — the same rule for fills AND dots (a signal must vary to exist). This is exactly Few's "saturation reserved for attention",
which this app's own `--o-*` comments already state ("outcomes: muted EXCEPT the attention states") — the
rainbow was drift *from* the app's own doctrine.

## Outcome-tag colour doctrine (owner-approved direction, 2026-07-08)
Reserved-colour, three tiers of meaning — keep the box on every tag; grey is the default, colour is earned:
- **Solid fill = a decided verdict.** Signed (green), Vetoed (angry red), Dead (a *muted brick* red — died
  quietly in process vs a veto's loud deliberate kill; related red family, not identical).
- **Soft tint = significant but still pending.** Carried over = amber (still alive, just deferred — not red).
- **Grey = routine / in-process.** In progress, referral counts, and (pending owner's final call) To governor.
Open A/B calls put to the owner: Dead's red (muted brick vs same-as-veto), Carried-over weight (soft tint vs
solid amber), To-governor (grey vs blue tint). Implement on `.chip` once chosen — applies to every tag,
boxes kept.

## The change-register pattern (researched 2026-07-13 — after a mockup regression)

**The failure that forced this section:** the first Change-Ledger mockup put a differently-coloured pastel
kind-chip on every row (EDITED amber, MOVED indigo, NEW green, CANCELLED red…) — a verbatim reproduction of
tell #1 above, caught by the owner on sight ("8 different colors… visual nightmare screaming vibe code").
The lesson is procedural, not just aesthetic: **mockups obey the same doctrine as shipped UI — read this
page BEFORE drawing, not after.** A concept sketch that breaks the canon anchors the wrong design in
everyone's head.

**The pattern, from the registers that do it right** (bank/brokerage statements; Stripe's events log;
GitHub's audit log; git diff / track-changes; Gmail's read/unread boundary):
1. **A register is a lookup table** (Few P11) — rows are ROUTINE by definition, so rows are grey by
   definition. If every row announced itself, the view would have no signal at all.
2. **The change itself is the data-ink** (Tufte P1): struck-through old value → bold new value. That IS the
   display; a coloured badge restating "this row changed" is redundant ink.
3. **Kind/category = a fixed-width small-caps TEXT column** (typography, not fills) — it keeps the vertical
   scanning job without spending colour.
4. **Reuse the product's own row anatomy** — our What's-new feedrow (68px accent time · bold bill number ·
   plain text · hairline separators) is already the house language for "a thing happened at a time"; a second
   feed must not invent a second language. Day headers reuse `drill-grouphdr`.
5. **The unread boundary is position + a whispered hairline label** ("seen on your last visit"), like
   Gmail's — never a coloured band.
6. **Provenance notes ("LIS revised this record") are quiet italic text** — noteworthy, not an alarm; a
   filter pill is how you hunt them. Colour stays reserved for the app's standing meanings (amber =
   pending/caution, red = dead/veto/stale, accent = links/times/active state).

Applied: Change-Ledger mockup v2 (https://claude.ai/code/artifact/17b5817d-247c-4007-9da8-45eeb093ab56) and
the de-chipped bill-card Next-meeting mockups (countdown = plain muted text; urgency = the two EARNED amber
states, row-tint + <48h banner, same precedent as the provisional pin row).

## Standing rule
New health/status UI starts **calm-by-default**: a verdict, a short active list, a collapsed history. New
colour must encode state, **reserved** — most things grey, saturation only where a human must look. When in
doubt, apply [[design/reading_notes]] (Few/RUI) + the AI-tells list above, not a template dashboard.
