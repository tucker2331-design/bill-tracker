---
tags: [design, reading-notes, ui, information-display]
updated: 2026-12-19
status: active
answers: what do the design books we read say
---

# Design reading notes (per-book deep digests)

Genuine deep-read notes, book by book — the raw material the [[design/information_display]] rules distill
from. Owner directive: digest full-length books, log everything relevant so the brain keeps growing.
Distinguish these (actually read) from synthesis-from-summary (marked as such).

---

## Stephen Few — *Information Dashboard Design* (O'Reilly) — **READ in full (PDF), 2026-06-22**
166 pp. Read closely: Ch4 (visual perception) + Ch7 (design principles). The single most relevant book for
*this* product — it's literally about cramming a dense array of data into one screen, read at a glance, and
it names the exact failure the owner called out ("screams AI / stale"): poor visual design, over-saturated
default colors, and box-chrome clutter.

### The "stale / screams-AI" fix is here, verbatim (Ch4.2.7 + Ch7.3.1) — HIGHEST VALUE
- **Reserve bright, fully-saturated color for the rare cases that must grab attention — used SPARINGLY.**
  Saturated colors "take hold of us and shake us around"; over-bright dashboards are "visually exhausting."
- **Standard palette = colors common in NATURE** — "soft grays, browns, oranges, greens, and blues"
  (earth + sky). They let the viewer "peruse the dashboard calmly," not "stressfully… in response to
  assaulting colors."
- **Background: a barely-discernible PALE color, NOT pure white** — softens the stark foreground/background
  contrast; "more soothing."
- **Text: the MOST LEGIBLE font you can find** — don't use an unusual font to "set a mood" (that's for "a
  poster advertising the circus, not a dashboard"). Fastest to read, least eye-strain.
- → **DIRECT ACTION for `web/`:** replace the default saturated blues with a muted natural palette;
  off-white app background (not `#fff`); saturation ONLY for attention (stale / vetoed / dead / the
  crossover deadline); one clean legible typeface. *This alone kills most of the "AI-generic" feel.*

### Ch7.1.3 — "Delineate groups using the LEAST VISIBLE MEANS"
- Gridlines, borders, background fills are **non-data pixels** → "only as visible as necessary."
- **White space is the least-visible means** — use it to separate groups whenever possible. When density
  forbids whitespace, **subtle/LIGHT borders** ("you'd be surprised how light lines can be and still do the
  job"), never heavy ones.
- → ACTION: the timeline's hard dashed column borders + panel fills are too heavy — group by whitespace; if
  a separator is needed, hairline. (= [[design/information_display]] PL-1.)

### Ch4.3 — Gestalt (perception does the grouping for you)
- **Proximity:** near = same group; **white space alone usually suffices to separate** (no box needed).
  Proximity also steers scan direction — items closer *horizontally* read as L→R rows; closer *vertically*
  read as top→bottom columns. → arrange the landing's reading order with spacing, not rules.
- **Similarity:** shared color/shape/size = same group → tie a bill's related facts with consistent
  encoding; tie the same datum across views with the same color.
- **Enclosure:** a border/fill binds items — but it's a HEAVIER means than proximity (use last, per 7.1.3).

### Ch4.2.6 — Limits to perceptual distinctness
- There's a hard limit to how many distinct values of ONE attribute (e.g. shades of gray, hues) we can tell
  apart at a glance. Pick a small set and **stick to it**. → cap the outcome palette (6 outcomes is near the
  limit — lean on label+tint, not 6 loud hues); keep chamber to its two hues + position.

### Ch7.1.4–7.1.5 — comparisons
- **Support meaningful comparison:** place comparable items together, share a unit, add comparative values
  (%, ratios). → show outcome counts WITH their % of total; lane counts side-by-side are already comparable.
- **Discourage meaningless comparison:** never let one color mean two different things across the screen
  (his example: yellow = "satisfactory" in one place, a category in another). → one meaning per color, always.

### Ch7.4 — interaction
- **Launch to detail by clicking the DATA ITSELF**, not separate buttons; keep launch actions CONSISTENT;
  hover for precise values. → our drill (count→bills, box→card) already follows this; keep it consistent and
  on the data. Saves chrome (no extra buttons).

**Net for the redesign:** muted natural palette + off-white ground + saturation-for-attention + legible type
+ whitespace-over-borders + consistent color meaning + click-the-data. Few basically pre-wrote the fix list.

---

## Wathan & Schoger — *Refactoring UI* — **digested (detailed summary, not the full paid text), 2026-06-22**
THE craft book for "looks amateur/generic → looks designed." Concrete, numeric rules (the antidote to
"screams AI"). Pairs with Few: Few says *what colors/whitespace philosophy*; RUI says *the exact system*.

- **Hierarchy — "emphasize by DE-emphasizing."** Don't enlarge the primary; **mute the secondary/tertiary**.
  Use **font weight + color, not size alone**: normal 400–500, emphasis 600–700; **2–3 text colors** (dark
  primary / grey secondary / lighter-grey tertiary). On colored backgrounds, **hand-pick a same-hue text
  color** — never semi-transparent white (washed out). Minimize labels: "12 left" > "In stock: 12".
- **Spacing — start with TOO MUCH, then remove.** Non-linear scale, ~25% steps:
  **4·8·12·16·24·32·48·64·96·128·192·256**. **Space BETWEEN groups > space WITHIN** a group (kills ambiguity).
  Don't fill the full width just because it's there.
- **Color — build it in HSL.** **8–10 greys**, **5–10 shades** of each primary, semantic accents
  (red/green/yellow). "**Greys don't have to be grey**" — tint cool (blue) or warm (yellow/orange). Bump
  saturation as lightness → 0% or 100% so shades don't wash out; rotate hue toward bright for light tints.
- **Depth — ~5 elevation levels; two-part shadows** (one soft+offset = direct light, one tight+dark =
  ambient); flat-depth via color shift (lighter = closer). Replace borders with **bg-shift / shadow /
  spacing** wherever possible.
- **Typography — hand-picked type scale** (12·14·16·18·20·24·30·36·48·64; px/rem, never em); a family with
  **≥5 weights**; **line length 45–75 chars**; **line-height inversely proportional to size** (small ~1.5,
  headlines ~1.0); baseline-align mixed sizes (don't center); letter-spacing up for ALL-CAPS, tighter for
  bold heads.
- **Dense data / tables — combine label+value** ("3 bedrooms"), de-emphasize the label; **right-align
  numbers**; give tables hierarchy (group related columns) instead of flat equal columns.
- **Finishing polish (cheap, high-impact):** an **accent bar/border** (colored rectangle atop a card, under
  a headline, beside an alert) "requires no talent but significantly elevates polish"; subtle bg texture
  (≤30° hue, low contrast); **design empty states as a feature** (illustration + the CTA, hide irrelevant
  chrome until content exists).
- → **`web/` VISUAL SYSTEM to implement** (the concrete redesign tokens): adopt the spacing scale + type
  scale above; build an HSL palette (tinted greys, off-white ground per Few, muted Senate/House hues,
  saturated red ONLY for stale/dead/deadline); hierarchy via weight+color; replace box borders with
  spacing/shadow; add ONE accent bar (e.g. the chamber color as a thin lane edge); real empty states (the
  off-season "no upcoming" should be a designed empty state, not a grey sentence).

## Tufte — *The Visual Display of Quantitative Information* (2nd ed) + *Envisioning Information* — **DEEP-READ 2026-06-23**
Owner's #1. Earlier we had a synthesis ([[design/information_display]] §2–3); this is the deeper pass the
owner asked for, focused on the parts the **Calendar build** leans on (a calendar grid IS a small-multiples
structure) and on the timeline.

### Small multiples — the single most calendar-relevant idea — HIGHEST VALUE
- Tufte, verbatim: *"At the heart of quantitative reasoning is a single question: **Compared to what?**
  Small multiple designs, multivariate and data bountiful, answer directly by visually enforcing
  comparisons of changes, of the differences among objects, of the scope of alternatives. For a wide range
  of problems in data presentation, **small multiples are the best design solution.**"*
- Definition (the load-bearing constraint): a series of the same graphic **using the same scale and axes**,
  varying ONE variable, placed adjacently so the eye compares effortlessly. *Same everything except the one
  thing that changes.* Once the reader decodes ONE panel they've decoded them all — the design teaches its
  own reading.
- **→ DIRECT ACTION for the Calendar build:** a **month grid is small multiples of days** — every day cell
  is the identical template (date number in the same corner, events stacked the same way, same height
  rhythm), the only variable being *which* meetings fall there. Build it that way: one `DayCell` component,
  one internal layout, repeated 28–31×. Do NOT special-case cells (except today/deadline as the *attention*
  exception). The committee board (§3b) is the other small-multiple (identical column per committee).
- Small multiples are also the honest answer to "many meetings across many days": don't animate or paginate
  what you can show adjacently — adjacency beats memory (compare side-by-side, never across a click).

### Data density + the Shrink Principle
- Maximize the **data matrix** shown within reason; *"most graphs can be shrunk way down without losing
  legibility or information."* Trust the reader with density (matches Few P5 + the vision's "see a lot at once").
- **→ CALENDAR ACTION:** prefer a compact agenda/day column that shows the *whole* day over a sparse grid
  that shows three events and a "+N more". A lobbyist wants the day entire. The month grid is for *navigation
  context* (macro); the day/agenda is for *reading* (micro) — show both, in one geometry (micro/macro, below).

### Micro/macro readings (Envisioning Information)
- The best displays read at BOTH the overview and the detail level **in one geometry** — "the more
  information, the calmer and quieter the display ought to look." A dense field of fine detail, when
  organized, reads calmly at a distance AND rewards a close look.
- **→ CALENDAR ACTION:** the calendar should give a *macro* read (which weeks are busy, where the crossover
  guillotine falls) AND a *micro* read (this Thursday's 9 AM Senate Finance meeting) without switching
  screens — the month strip for shape, the day column for detail, on one page. This is exactly the
  landing-sliver (today window) ↔ Calendar-tab (full) relationship the owner specified.

### Data-ink, smallest effective difference, layering (reinforced, now applied to the calendar)
- **Data-ink:** erase non-data ink; the *events* are the data, the grid lines are not — hairline the grid,
  let whitespace and alignment do the separating (Few's "least visible means" agrees).
- **Smallest effective difference (EI):** make distinctions *as subtle as they can be while still working* —
  loud contrasts fight. → days differ by their date label + content; weekends/today differ by the *quietest*
  cue that reads (a faint tint, not a saturated block). **Reserve the one loud mark for the crossover
  deadline** (the guillotine) — that is the cell that SHOULD shout, per Few's "saturation = attention."
- **Layering & "1+1=3":** every added rule also adds the *gaps between* rules as new visual noise; clutter
  grows faster than content. → don't box every cell AND every event AND every group; pick one separator
  level and let proximity carry the rest.

---

## Tamara Munzner — *Visualization Analysis & Design* (CRC, 2014), Ch5 "Marks & Channels" — **DEEP-READ 2026-06-23**
The rigor the brain was missing: *which* visual channel to spend on *which* attribute, ranked by how
accurately humans decode it. This is the theory that **justifies the timeline's and calendar's encodings**
(and catches where we'd be spending a strong channel on a weak need).

### Marks vs channels
- **Marks** = the geometric primitives (points, lines, areas). **Channels** = the ways to *control their
  appearance* (position, length, angle, area, color, shape, …). A visualization = marks + the channels that
  encode data into them.
- **Two principles, always front of mind:**
  - **Expressiveness:** encode *all of — and only —* the information in the attribute. (Don't imply order
    where there is none: e.g. don't put categorical committees on a position axis as if they were ranked,
    unless the order is real — our money-committees-last axis IS a real order, so it's expressive.)
  - **Effectiveness:** **match the most important attribute to the most effective channel.** Salience of the
    channel should track importance of the attribute.

### The channel rankings (memorize — this is the payoff)
**Magnitude / ordered channels**, MOST → LEAST accurate (use for quantities, time, progress):
1. **Position on a common scale** (aligned)
2. **Position on an unaligned scale**
3. **Length** (1D size)
4. **Tilt / angle**
5. **Area** (2D size)
6. **Depth** (3D position)
7. **Color luminance**
8. **Color saturation**
9. **Curvature**
10. **Volume** (3D size)

**Identity / categorical channels**, MOST → LEAST effective (use for *what kind*, no order):
1. **Spatial region** (grouping by location)
2. **Color hue**
3. **Motion**
4. **Shape**

(Roots: Cleveland & McGill's accuracy experiments + Mackinlay's ranking. Position wins because it's
judged on a common aligned scale; area/color are systematically mis-estimated — area especially is
*underestimated* by a power law, which is why bubble sizes lie.)

### → DIRECT ACTIONS for `web/` (this reorders some of our instincts)
- **The timeline is RIGHT to use position for progress** — stage = horizontal position on a common scale is
  the #1 channel; "position = progress" is not just a slogan, it's the most accurate possible encoding. Keep
  counts as *length/number*, never as area (area is rank #5 and lies).
- **Chamber = spatial region (Senate above / House below the line) is the #1 *identity* channel** — better
  than the blue/red hue (rank #2). So the position split is doing the real work and **the hue can stay quiet**
  (it's a redundant cue) — this independently confirms PL-4 (quiet the chamber hues; position already encodes
  side). Color hue is for *category*, never for *quantity*.
- **Calendar:** time-of-day and date are *ordered/magnitude* → encode with **position** (vertical position in
  a day column = time; horizontal/grid position = date). Do NOT encode meeting time with color or size.
  Committee/chamber on a meeting chip = *identity* → spatial grouping first, then hue. A meeting's *duration*
  (if we ever show it) = length (rank #3), honestly proportional (Tufte lie-factor).
- **Don't over-spend strong channels:** position is precious — reserve it for the data that matters most
  (progress, time), not for decorative layout.

### Separable channels, popout, discriminability
- **Separable vs integral:** position and hue are **separable** — the eye reads them independently, so we can
  safely encode *two* attributes (stage via position + outcome via hue) with no interference. (Size+hue are
  more integral — combining them muddies both.) → our timeline (position=stage, hue=chamber/outcome) is a
  separable, safe pairing.
- **Popout (preattentive):** a single differing item on ONE channel "pops" in <200 ms regardless of
  distractor count — but popout *fails when you combine channels* (a red-AND-circle target among red squares
  and blue circles requires serial search). → for "look here NOW" signals (stale, vetoed, the crossover
  deadline) use **one** strong channel difference (a saturated hue *or* a unique shape, not a subtle combo) so
  it preattentively pops. This is the perceptual mechanism *under* Few's "saturation for attention."
- **Discriminability — limited bins:** each channel affords only a handful of reliably-distinguishable steps
  (e.g. ~6–12 categorical hues max; far fewer if small or adjacent to other colors). → cap the outcome
  palette (we have 6 — at the limit; lean on label+tint, exactly as Few Ch4.2.6 warned).

---

## Marti Hearst — *Search User Interfaces* (Cambridge, 2009, free online) — **DEEP-READ 2026-06-23**
Read Ch1 (Design of SUIs) + Ch8 (Integrating Navigation with Search = faceted nav). The authority behind the
vision's faceted-search decision (§3d) and the Search punch-list (PL-2). Directly actionable for the Search
fixes AND the calendar's filtering.

### Ch1 — the 7 design guidelines for search UIs (apply to Search + every filtered view)
1. **Offer efficient + informative feedback** — show results immediately; highlight query terms in context
   (but *don't over-highlight* or the effect is lost); make results sortable; suggest refinements.
2. **Balance user control with automation** — handle ranking/stemming/spell-fix transparently; never force a
   change the user didn't ask for.
3. **Reduce short-term memory load** — keep the query/context visible in the form; support history;
   **integrate navigation with search via faceted metadata** (recognition over recall).
4. **Provide shortcuts** — deep links, "answer" displays for well-defined needs (e.g. type a bill # → jump
   straight to the card).
5. **Reduce errors** — **avoid empty result sets** via query previews + term expansion; fix vocabulary
   mismatch with careful labels.
6. **Small details matter** — entry-form *width* influences query length; result *ordering* shapes what users
   learn; suggestion prominence is decisive.
7. **Aesthetics matter** — layout, whitespace, typography, coherence correlate with *perceived* usability.
- The throughline: *"search is a means towards some other end, rather than a goal in itself"* and *"a mentally
  intensive task"* → **keep it simple; simplification measurably reduces errors** (their elderly-user study).
  *"The job of the search UI is to aid users in the expression of their information needs, in the formulation
  of their queries, in the understanding of their results, and in keeping track of their progress."*
- **Recognition over recall** (memory psychology): *"it is often easier to recognize a word or name than to
  think it up."* → present browsable facets/options rather than make the lobbyist conjure a committee name.
- **The vocabulary problem** (Furnas): two people pick the same term for a thing only ~10–12% of the time. →
  never rely on the user typing our exact label; map keywords → facets; offer the facet they can recognize.
- **Sorting / chronological:** sortable columns let users "visually compare those criteria." Users often
  **prefer recency order** for their own/temporal info (vs relevance). → Search default = bill# (known-item),
  but offer **"most recent action"** prominently; the what's-new feed and calendar are inherently recency-first.

### Ch8 — Flamenco faceted navigation (the deep specifics behind PL-2)
- **The 5 Flamenco design goals** (the charter for our filter chips): flexible navigation · **seamless
  integration of browse + keyword search** (no mode switch — matches the vision's "no chamber switch, chamber
  is just two filter buttons") · **fluid alternation between refining and expanding** (no action feels
  terminal/irreversible) · **avoid empty result sets** · *"at all times allow the user to retain a feeling of
  control and understanding."*
- **Facet counts = information scent** (Fig 8.9): show the count next to every facet value *before* the user
  clicks, so they see whether a path is fruitful or empty. **A zero-count facet is visibly disabled** — this
  is the structural prevention of the empty-result dead-end. (= PL-2, now grounded.)
- **Separate the breadcrumb trail PER facet** — don't mix sponsor + committee + status + date in one linear
  path (confusing). Each facet is its own removable component: *"eliminate an entire facet by clicking the
  iconic ✕, or expand up within a category by clicking a parent term."* → show active filters as **per-facet
  removable chips**, not one mixed string.
- **Hierarchical facets / progressive disclosure** — show the immediate children of the current selection;
  reveal grandchildren on hover; selecting a parent surfaces the next level as a new facet below (the eBay
  Express pattern). → e.g. Topic > sub-topic, or Committee (chamber) > sub-committee.
- **Keyword→facet bridge** — map a typed term to a facet value when possible ("Ella Fitzgerald" → *Artist:*;
  for us "Finance" → *Committee: Senate Finance & Appropriations*, a patron surname → *Patron:*) instead of a
  blind full-text scan.
- **Categories vs clusters:** fixed human facets are **predictable + learnable** (users build a stable mental
  model); auto-clusters adapt to the query but cost "consistency, coherence, comprehensibility." → our facets
  are fixed structural fields (chamber, committee, status, patron) — the right call for trust.
- **Study results (32 users, 35k-item collection):** faceted nav was preferred ~88–91% over a Google-Images
  baseline; *self-described "keyword people" migrated to clicking facets as they learned the system.* The
  grouping itself was the biggest time-saver and **reduces the anxiety of hidden results / dead-ends** — which
  is *exactly* the lobbyist's deepest fear (vision §1: "the deepest fear is missing something"). Faceted
  navigation is a trust feature, not just a convenience.
- **Pitfalls to avoid:** vague catch-all facets ("Other/Misc") erode trust; mislabeled categories worse than
  none. → only expose facets whose values are precise + structural.

---

## Synthesis — Calendar UI patterns (cross-source, for the Task #3 build) — **2026-06-23**
Pulling the above + current calendar-UI practice into the concrete rules the Calendar build will follow.
(Sources: Tufte small multiples/micro-macro, Munzner position-for-time, Few palette/attention, plus modern
calendar-UX surveys — agenda-vs-grid, overflow, today/selected differentiation.)

- **Two views, one geometry (micro/macro):** a **month grid** for navigation *context* (which weeks are hot,
  where crossover falls) + a **day/agenda column** for *reading* the day in full. The landing **sliver is the
  day view of "today"**; the Calendar tab adds the month for shape. Don't make the user choose a mode to get
  both — let the grid drive the day column.
- **Month grid = small multiples of days** (one `DayCell` template ×31). Hairline grid (data-ink). **Today**
  and the **crossover deadline** are the *only* cells allowed a loud cue (Few attention + Munzner popout via a
  single strong channel). Weekends/out-of-month days: the quietest possible tint (smallest effective difference).
- **Time = vertical position** (Munzner #1 magnitude channel). In the day column, events ordered by resolved
  time, time shown as a tabular figure, "Time TBA" honestly labeled (never faked — ties to the calendar
  subsystem's `derived_standing`/TBA discipline and the trust layer). **Never encode time with color/size.**
- **Meeting chip = identity** (committee + chamber): spatial grouping + quiet hue + a text label (never
  color-alone, WCAG). Chamber via the same Senate/House hue used everywhere (one meaning per color, Few).
- **The crossover deadline is a *seam*, not a stage** (owner) — on the calendar it's a single **marked date**
  (the guillotine), the loud red the palette otherwise withholds. It's the one place saturation is earned.
- **Overflow:** modern grids show 2–3 events + "+N more"; but Tufte/Few say a lobbyist wants the day *entire*
  → prefer the day column (scrolls internally, the sliver's fixed-height pattern) over truncating. Grid cell
  shows a **count/density dot**, click → full day. (Density as the macro signal, completeness on drill.)
- **Empty state as a feature** (Refactoring UI): off-season "no meetings — GA adjourned, fills in 2027" is a
  *designed* empty state, not a grey sentence — the sliver already does this; carry it into the full calendar.
- **Trust inline:** a "data as of X ago" freshness cue; if a meeting time is derived/TBA, mark it (vision §7
  — "allowed not to know; never to pretend").

## Bret Victor — *Magic Ink: Information Software and the Graphical Interface* (2006) — **READ in full, 2026-12-18**
Whole text read from worrydream.com/MagicInk (about 26,000 words, every section through the epilogue). Of its 99
figures, the 7 main redesigns were viewed (train graph, bookstore, movie times, moving-company dates, BART widget
sentences, airline planner); the remaining 92 (mostly step-by-step tool snapshots) were not. Under
[[workflow/research_full_sources]] that counts as full text, figures partial.

**Why it matters here.** Victor splits software into *information* software (you use it to learn: build a model in
your head) and *manipulation* software (you use it to make something outside you). A bill tracker is almost entirely
information software. His thesis: information software is graphic design first, and interaction is the last resort
for getting context, after the environment and history.

### The ideas, and where each lands in our product
- **"Designed as an index, used as a catalog."** His bookstore critique: search results that only link out force the
  reader to "navigate by hand instead of by eye" and compare "across time instead of space" (memory instead of the
  page). His fix puts what each item is about, plus whether it is any good, on the one page.
  → *Applies to:* the legislator page's clickable bill counts (v6 lists name + last step + stage, not bare
  numbers: consistent with this), Search results, and the calendar's bill rows. Test for any list: can the reader
  choose between rows without opening one?
- **Arrange by the primary question.** "Given the two spatial dimensions available to us," the main question picks
  the axes. Movie times: movies down, time across, so "what's on around 7?" is a vertical scan. His airline redesign
  does the same for flights.
  → *Applies to:* the calendar (committees × time) and the Timeline. When a screen feels wrong, first ask which
  question its axes answer.
- **Now is the prime landmark; shade the past.** The movie chart and the BART widget both grey out time already
  passed, and keep the next item in a fixed place. "A button to manually refresh the display would be almost
  obscenely mechanical."
  → *Applies to:* the calendar day view and the Timeline (past greyed, next meeting fixed in place); confirms the
  auto-update work (task #14).
- **Show the distribution, not just the average.** Star ratings get whiskers underneath: a book everyone found middling
  and one people loved or hated both average 3 stars. The whiskers also show how many ratings there are, so the reader
  can judge how much to trust the average.
  → *Agrees with* [[design/information_display]] §5d (never a lone number) and the v6 bipartisanship strip (the
  member's dot on the spread of their caucus, not a bare percentile).
- **Grey recedes when skimming.** "Text in grey can be read when focused upon, but disappears as background texture
  when skimming." Critical facts sit in one column an eyespan wide; extras go to the side.
  → *Agrees with* our grey-by-default rule ([[workflow/proposal_audit#The 8 checks|proposal audit check 8]]) and the two-type-sizes rule (P15).
- **The sentence is a graphic.** For settings, the BART widget shows a plain sentence describing what it will do,
  with the changeable words coloured; you click a word to change it. There is no OK button: "the sentence always
  represents the current configuration." Parameters get meaning from the words around them, which is why it scales
  better than a dialog of labelled fields.
  → *Applies to:* alert and notification settings, team-invite settings, and the legislator header the owner asked
  to read as a sentence ([[design/owner_design_voice]] round 1). **Proposal, not adopted:** design the first
  settings surface (alerts) as sentences.
- **Context from history: start where they left off.** "Last-value prediction": reopen showing what the person was
  last looking at. "Most software wakes up each day with a fresh case of amnesia."
  → *Proposal, not adopted:* remember a user's last state, chamber, committee filter and view, per user. Fits our
  structural rules because it only remembers the person's own choices; it never guesses a fact.
- **Hide the controls until wanted.** The widget's buttons disappear when the pointer leaves it, so at rest it is a
  pure graphic (Tufte's "administrative debris").
  → *Possible use:* the locator's +/− zoom. Not on touch screens, which have no hover, so it is an
  option to weigh, not a rule.
- **When interaction is needed: show, don't tell.** Pick places on a map and dates on a calendar, not from drop-down
  menus (his moving-company redesign). Let people *correct* a good starting guess rather than build the answer from
  nothing (relative navigation), and give feedback on every input, with no Submit step.
  → *Applies to:* any future "pick a district / committee / date" control. Choose a district on the map, not from
  a list of 203.
- **Features silt up.** "It's easier on both the designer and the programmer to plug in another menu item and dialog
  box than to redesign a dynamic graphic… After ten versions, the software can grow into a monstrosity."
  → The same worry as the object-page work ([[design/object_page_patterns]]): every new feature should be asked to
  fit the existing graphic before it gets its own panel.

### Where we disagree with him (and why)
- **Confidence as emphasis.** His "information ecosystem" shows uncertain inferences fainter and certain ones
  stronger. On our lobbyist surface a fact is shown or it is not: Standard #3 forbids a probabilistic guess there.
  The idea is usable only for clearly labelled DERIVED items (War Room similar bills, "% similar"), never to fade an
  LIS fact.
- **Starting zoomed in.** He faults Google Maps for opening on the whole continent. The owner asked the PA locator
  to open on the whole state, and that is right here, because the inset's one question is "where is this district in
  PA?" The answer depends on the question the graphic is for, which is his own rule.
- **Inferring context from email and documents.** That part of his platform is outside what we'd do with a client's
  data. Not adopted.

## Steve Jobs Archive (ed. Leslie Berlin) — *Make Something Wonderful: Steve Jobs in his own words* (2023) — **READ in full, 2026-12-18**
The Archive's own free EPUB (stevejobsarchive.com/book/download), every chapter, about 48,000 words. Caveat that
belongs on every quote: the book is itself an edited selection. Its editors mark cuts with a scissors sign, so "in
full" here means the whole book, not the whole of each original speech or interview. Mostly a life story; the design
content is thin but direct, so it is collected here.

### What bears on our product
- **Editing is the job.** Asked what would be on a phone in five years (2007): "the art of it is balancing what's on
  there and what's not on there—the editing function." On returning in 1997 he cut 70% of the product roadmap and
  then explained the whole line as one 2×2 (consumer/pro × desktop/portable): "How are we going to explain this to
  others when we don't even know which products to recommend to our friends?"
  → *Test for us:* if the product's parts can't be explained to a volunteer on one small grid, there are too many
  parts. Use it on the naming audit (task #18) and on the War Room / Drafting Room / Legislator page set.
- **A feature nobody finds does not exist.** The conference call "on page 93 of the manual they didn't read… nobody
  ever does it—because they don't know it's there." Apple's stated skill: "making complex technology easy to use and
  self-discoverable."
  → *Agrees with* Norman's signifiers ([[design/information_display]] §5c/P21). Every capability needs a visible
  cue where the user already is, not a help page.
- **Fixed buttons can't serve every task.** His case against phone keyboards: controls "fixed in plastic and are the
  same for every application", and none can be added when a better idea comes six months later.
  → Same point as Victor: controls should follow the context. Supports page-specific actions over one global toolbar.
- **Edit the film before you make it.** From Disney, via Pixar: animation is too costly to over-shoot, "so the only
  conclusion you can come to is, you have to edit your film before you make it."
  → *Agrees with* our mockup-first, owner-sign-off flow: settle the design on a mockup (cheap) before building on a
  live surface (expensive).
- **Leapfrog, don't trade off.** The 2007 iPhone slide: phones were "not so smart" and "not so easy"; smartphones
  smarter but harder. The aim was the corner neither occupied.
  → Our positioning against LIS and other trackers: more information AND less effort, not one at the cost of the
  other.
- **Keep the steering wheel.** On changing a familiar product: users "don't want a car with six wheels… They don't want
  to drive with a joystick. They like the steering wheel." Augment where people already have habits; reinvent where
  they don't.
  → Lobbyists already know LIS's words and stages. We keep LIS's own wording (already our rule) and change the
  presentation, not the vocabulary.
- **Taste is mostly time and a trained eye.** "It doesn't take any more energy—and rarely does it take more money—to
  make it really great. All it takes is a little more time." And: "good aesthetics result from just your eye."
- **Disagree on the route, not the destination.** "Management by values": agree where you are going (San Diego), then
  argue freely about how. To a colleague who had stopped pushing back: "Please continue to challenge me."
  → Matches the owner's standing invitation to disagree ([[design/owner_design_voice]]). Disagreement stays about
  the HOW; the owner sets the WHERE.

### Where we part from him
- **"It wasn't driven by a bunch of market research."** The iPhone started from the team's own dislike of phones.
  Taste may choose a direction here too, but Standard #7 still applies: no change ships without a measured reason.

## Matthew Butterick — *Butterick's Practical Typography* (web book, practicaltypography.com) — **READ in full, 2026-12-18**
**Scope, stated plainly.**
- *Read:* the whole book proper, 138 pages in the site's own order, about 62,000 words. That covers the front matter, type composition, text formatting, the font recommendations (including his own font pages), page layout, the sample documents, the appendix and the afterword.
- *Also read:* the four commentary essays that are about design, about 11,400 words: "The billionaire's typewriter", "The infinite-pixel screen", "Drowning the Crystal Goblet" and "Are two spaces better than one?".
- *Not read:* the other commentary essays. They cover his book's economics, ad blockers, browsers, Racket, programming ligatures and two joke listicles, and none is about design.
- *Not seen:* the before/after pictures in the sample documents. I read their written lists of changes, not the images.

**Why it matters here.** His core claim is that typography is "the visual component of the written word" and that its job is utilitarian: "Typography that reinforces the meaning of the text, even if aesthetically unpleasant, is a success." His readers are professional writers who must persuade busy people. A lobbyist reading our pages between meetings is exactly that reader.

### The ideas, and where each lands in our product
- **Reader attention is the scarce resource.** "Most readers are looking for reasons to stop reading… Readers are always looking for the exit." His two "laws of typography" follow from this. First: readers judge by typography more as substance gets harder to judge. Second: "readers with limited attention are more likely to make judgments based on typography."
  → *Agrees with* Victor's "information software is graphic design" (above). Every view should give its answer before the reader looks for the exit.
- **The speed-limit sign.** There are three signs in the same font, and only one gets the balance right: "The most important element is the number 75." Good typography sets the visual weight of each element by how much it matters.
  → *Test for us:* for each header, name its "75" first. On the legislator page that is probably name, party and district. Everything else is caption-sized. This is the owner's "title reads like a list" critique ([[design/owner_design_voice]]) restated as a rule.
- **Be consistent.** From his maxims of page layout: "Things that are the same should look the same. Things that look different should actually be different."
  → This is the owner's cross-platform principle, almost word for word: party shown as a bubble on one page, spelled out on another and as a bare D/R on a third breaks it. It also gives a test for the naming audit (#18): one concept, one look.
- **Foreground and background.** "Don't let the background elements upstage the foreground elements." He also notes that the tools for drawing that line are few: position, size, font and sometimes color.
  → *Agrees with* grey-by-default (proposal-audit check 8) and Victor's "grey recedes".
- **Make adjustments with the smallest visible increments.** For headings he says go up "just a little" in size, and his favourite emphasis is space above and below: "emphasis without adding a single mark to the page."
  → *Measured 2026-12-18:* `web/src/*.css` has **22 distinct font sizes across 193 `font-size` declarations**, from 9.5px to 22px. Small steps are his advice, but 22 sizes is more than any single view needs. Candidate: settle on a short type scale as part of the structural consistency work (#16). Per his "try it both ways", do it side by side, not by ratio.
- **Grids of numbers: the type follows the number's meaning.** He separates three kinds of number. *Quantities* (counts and money) align right on tabular figures. *Ordinals* (positions in a series) can be compared but not subtracted: "a ranking of #8 cannot be said to be '20% better' than #10." *Nominal* numbers (identifiers like zip codes) are labels.
  → *Directly bears on the bipartisanship percentile the owner asked for.* A percentile is an ordinal. Show it as a position ("more bipartisan than 80% of House members"). Never do arithmetic on two members' percentiles, and never draw them as if they were amounts.
  → Bill numbers and district numbers are nominal. They are labels, never summed or sized.
  → Vote counts are quantities. They go right-aligned on tabular figures. *Measured:* `body` already sets `font-variant-numeric: tabular-nums` app-wide, so this conforms.
- **All caps needs 5–12% letterspacing, and only for less than one line.**
  → *Measured 2026-12-18:* 7 CSS rules set uppercase. 4 are inside the range: `.chip` 6%, `.grouphdr .gt` 5.7%, `.daycol .dchead .dow` 9%, and `.h` at 5% before the v9 block. 3 fall below it: `.metarow .k` (.3px at 12px = 2.5%), `.histtable th` (.4px at 11px = 3.6%), and `.h` after the v9 override (`.02em` = 2%, still uppercase).
  → A small, measured fix, but it is a visual change, so it waits for owner sign-off. Uppercase set in `.tsx` files was not measured.
- **Body text first: point size, line spacing, line length and font.** He gives 15–25px on the web, 120–145% line spacing and 45–90 characters per line.
  → *Measured:* the v9 `body` is 15px at `line-height: 1.4` (140%), inside both ranges.
  → Our dense tables and labels run smaller: 35 declarations are 11px or less. He allows smaller type with tighter spacing and shorter lines (the newspaper case). The 9.5–10px rules (11 declarations) are the ones to check on a real phone.
- **Tables: start with borders off and add back only what helps.** "You want to see the data, not the lines around the data." Cell padding, not lines, is "the best way to improve the legibility of a dense table". Rules on headings go *above* the heading, so they separate sections rather than cut a heading off from its own text.
- **Headings: fewer levels, subtler emphasis.** Use at most three levels, and two is better. Use bold, not italic, especially in a sans serif. No all caps for full-sentence headings, and no title case.
- **Underline and color.** Underline nothing except links. His view is that underlined links are "dying". "Color remains the idiomatic way to denote clickability on the web… be careful using it on non-clickable text."
  → *Measured:* links are `text-decoration: none` with underline on hover, which conforms.
  → *Tension to watch:* our outcome tags color non-clickable text. That follows the reserved-color rule ([[design/information_display]]), so it isn't wrong. But his warning is the reason that palette must stay small and never reuse the link blue.
- **Test in the reader's conditions.** For slides he says turn off the lights, "work hard to see your text as an actual reader will". And "for a website, insist on some real HTML pages, not a Photoshop prototype."
  → *Agrees with* our live-data artifacts for sign-off. Adds a step: look at the candidate on a phone at arm's length before calling it done.
- **Approval by the smallest group.** "Consensus kills… approval authority for design work should be vested in the smallest possible group." This matches the standing rule that live design changes need the owner's sign-off.

### From the four design essays
- **Typography is not invisible ("Drowning the Crystal Goblet").** Text has no look until it is set, so presentation "reinforces our core message by adding its own complementary meaning". This supports the owner's push for a deliberate design language over a neutral default.
- **Homogeneous vs. consistent ("The billionaire's typewriter").** He attacks one fixed template for every kind of text: "different texts demand distinct typography." This does not contradict "be consistent". The rule we keep is *same kind of element, same look*, and *different kinds of content may look different*. A bill's history and a legislator's election record should not be forced into one shape just to match.
- **What legibility research can settle ("Are two spaces better than one?").** Research helps "specifically because the problem domain was narrow". For any study, the second question after "what did it find?" is "what did it test?". His teardown: the two-space study used Courier New on a 2002 CRT, and the 3% speed gain appeared only in people who already type two spaces.
  → *Agrees with* Standard #7, and sharpens it. When we cite a usability or legibility number, record what was tested and on whom.

### Where we part from him
- **Paid fonts.** He argues professional writers should buy professional fonts and ranks system fonts as a "harm-reduction device". Our `web/` uses the system UI stack (SF Pro, Segoe UI, Roboto), and his chart puts Segoe UI on the B list. Our product is interface and tables, not long reading. That keeps native-feeling UI type defensible, but it is a choice, not a law. A licensed face is an owner decision with a cost; it is not proposed here.
- **Ratios and modular scales.** He refuses them: "When your headings look right, they are right. The ratio is irrelevant." We still want a short, named type scale for consistency (#16). Pick its values by eye, side by side, as he says, and then hold them fixed as a structural rule. That is our consistency standard, not a claim that any ratio is right.

## Apple — *Human Interface Guidelines* (developer.apple.com/design/human-interface-guidelines) — **READ in scope, 2026-12-18**
**Scope, stated plainly.**
- *Read in full:* 45 pages, about 69,600 words, taken from Apple's own JSON (the same text the site renders), in nav order.
  - Getting started: Design principles (reintroduced June 8, 2026) and Designing for iOS.
  - Foundations: Accessibility, Branding, Color, Dark Mode, Icons, Inclusion, Layout, Materials, Motion, Typography, Writing.
  - Patterns: Charting data, Collaboration and sharing, Entering data, Feedback, Loading, Managing notifications, Modality, Offering help, Onboarding, Searching, Settings.
  - Components: Charts, Labels, Lists and tables, Disclosure controls, Tab views, Buttons, Menus, Toolbars, Search fields, Sidebars, Tab bars, Token fields, Popovers, Sheets, Alerts, Segmented controls, Toggles, Gauges, Progress indicators, Notifications, Maps.
- *Not read:* the other ~128 entries of the 173 in Apple's index. They cover watch, TV, visionOS, games, CarPlay, input devices (Pencil, remotes, keyboards), and technologies other than Maps (Siri, Wallet, HealthKit, etc.). None applies to a web app read on a phone or laptop. The owner can ask for any of them.
- *Not seen:* the guide's 507 images and videos. I read the text around each one.

**Why it matters here.** The owner named Ive and Dye as the standard. This is the closest thing to their written house rules: what Apple tells everyone building on its platforms. It is a rulebook, not an argument, so it is most useful as a checklist we can measure `web/` against.

### The principles (its own 8, as of June 2026)
Purpose, Agency, Responsibility, Familiarity, Flexibility, Simplicity, Craft, Delight. Two lines match the owner's critiques almost word for word:
- *Familiarity:* "Keep visuals and interactions consistent." This is the owner's cross-platform principle again ([[design/owner_design_voice]]).
- *Simplicity:* "Simplicity isn't minimalism… every element earning its place." And under *Delight:* "Don't mistake delight for decoration." These point the same way as Tufte's data-ink and the owner's "crowding" critique of the legislator header.

### The ideas, and where each lands in our product
- **Order by importance, top and leading edge first; group with space before lines or boxes; reveal detail progressively** (Layout). The same shape as Butterick's "75" test, above.
- **Keep the functions the same as the screen shrinks; only how much is visible changes** (Layout). → A phone user must be able to do everything a laptop user can, just with more taps. It is a test to run on every view before sign-off.
- **A small set of named text styles makes the hierarchy** (Typography). iOS gets by on 11 named styles, from Large Title 34pt down to Caption 2 at 11pt. → *Measured above:* we have 22 distinct sizes. Apple's own system needs half that. This supports a short named type scale (#16).
- **Minimum text size: 11pt on iOS, 10pt on macOS** (Accessibility). → Our 11 declarations at 9.5–10px sit at or under Apple's macOS floor and under its iOS floor. CSS px and Apple pt are close enough on screen for this comparison. Same list to check on a phone as in the Butterick notes.
- **Contrast: at least 4.5:1 for small text, aim for 7:1 for custom colors and small text in dark UI** (Accessibility, Dark Mode).
  - *Measured 2026-12-18*, WCAG formula, from the `:root` tokens in `web/src/index.css`.

  | Text color | on `--canvas` #0B0D0E | on `--surface` #1A1E20 | on `--surface-2` #22272A |
  |---|---|---|---|
  | `--ink` #F0F2F3 | 17.3 | 15.0 | — |
  | `--ink-soft` #A6AFB4 | 8.7 | 7.5 | 6.8 |
  | `--accent` #86B6D3 | 9.0 | 7.7 | — |
  | `--ink-faint` #727B80 | **4.51** | **3.89** | **3.49** |

  → **Finding:** `--ink-faint` passes the 4.5:1 minimum only on the page background, by 0.01. It fails on both card surfaces. It is used as a text color in 62 CSS rules, and there are 52 surface background rules (37 `--surface`, 15 `--surface-2`), so some faint text certainly sits on a card. Which rules overlap was not traced.
  - **Fixed 2026-12-19 (owner approved):** `--ink-faint` is now #889095 (6.00 / 5.17 / 4.65), and `web/src/__tests__/contrast.regression.mjs` fails CI if any text token drops under 4.5:1 on any of the three backgrounds. [[failures/assumptions_audit]] #176.
- **Don't use one color to mean two things; keep the interactive color for interactive things** (Color, Branding). Butterick says the same.
  - *Measured:* `--accent` is our link color (`a { color: var(--accent) }`). Five rules also put it on text that cannot be clicked: `.feedrow .ftime` (meeting time on the landing feed), `.cal-mtg-t` (meeting time on the calendar), `.cal-wcol-tag.today`, `.mini-cell.today .mini-d`, and `.wl-card .kv dd.when` (the War Room "Next" date). Each was checked in the `.tsx` and is a plain `<span>` or `<dd>`.
  - → A reader who learns "blue = tap" will tap a time and nothing happens. **Fixed 2026-12-19** (owner approved): those rules now use `--ink`, and a CI check keeps the link color on clickable text only ([[failures/assumptions_audit]] #177).
- **Respect the system's light/dark setting; don't add an app-only appearance switch** (Dark Mode, Settings).
  - *Measured:* `web/` is dark only: `color-scheme: dark` on `:root`, and no `prefers-color-scheme` rule anywhere. It does honor `prefers-reduced-motion` (two rules).
  - → A light theme is an owner decision with real cost (every token, every chart color). It is not proposed here. Worth knowing: Apple treats following the system setting as the default, and our product ignores it.
- **Convey information with more than color** (Accessibility, Charts, Toggles). → Already our rule (reserved status colors ship with a word or icon). The HIG adds a test: every state that is shown by color must still be readable in grayscale.
- **Icons: simple, recognizable, one consistent size, weight and perspective across the set; match the weight of adjacent text** (Icons). → Applies directly to the legislator map symbols the owner asked to be "easy to see from a distance". All symbols in a set get the same badge, stroke and fill treatment.
- **Hit targets: 44×44pt by default, 28×28 minimum** (Accessibility, Buttons). → Not measured. Several of our text-buttons (`.cal-more` at 10.5px with 2px 4px padding) look well under 28pt tall. Measure in the browser before claiming it.
- **Writing.**
  - Decide the voice, then keep a list of common terms and use them the same way everywhere. That list is the naming audit (#18).
  - "Avoid using *we* altogether… 'Unable to load content' is much clearer."
    - *Measured:* one user-facing "we", a tooltip in `views/Calendar.tsx`: "we can't place it on the clock". There are no "click here" links and no "oops".
  - Errors go next to the problem, don't blame, and say how to fix it.
  - Empty states give a next step but never hold information that matters, because they disappear.
- **Charts** (Charts, Charting data).
  - Summarize the main message in text above the chart, as Weather's "Chance of light rain in the next hour" does.
  - Prefer consistency across charts, and keep one style for one dataset shown in several places.
  - Don't require interaction to reveal critical information.
  - Use familiar tick sequences (0, 5, 10, not 1, 6, 11).
  - In accessibility text use actual values, not "rapidly" or "almost".
  → All of this agrees with the `dataviz` method and Few. The summary-line rule is the one we use least.
- **Feedback matches its weight to the message** (Feedback, Alerts, Notifications).
  - Status is passive, near the thing it describes.
  - Interrupt only for unexpected, irreversible loss.
  - Don't confirm what people expect to succeed.
  - Alerts are rare, actionable and never shown at launch.
  - Notifications must state their urgency honestly. The "Time Sensitive" level is only for things happening now or within the hour.
  → For the alert work (bill movement alerts to lobbyists), this is the rule set. The "within the hour" test is a usable cut between a push alert and a digest.
  - *Measured:* one browser `window.confirm` in the app, on removing a team member (`views/Team.tsx`). That matches the HIG: removal is uncommon and can't be undone, so it warrants an interruption.
- **Loading: show something at once, and prefer a determinate progress bar to a spinner when the duration is known; avoid vague words like "loading"** (Loading, Progress indicators).
- **Search** (Searching, Search fields). Use one place to search everything; always show the current scope; begin broad and let people narrow. → Agrees with Hearst (above).
- **Maps** (Maps).
  - Make it interactive.
  - Use a muted base map when your own information should stand out.
  - Cluster points that overlap.
  - Add detail as the reader zooms in.
  - Put enough contrast (a thin stroke or light shadow) on any control that sits on the map.
  → All five apply to the legislator-page district map and the +/− zoom the owner asked for. "Add detail as you zoom" is exactly the owner's "starts broad and gradually focuses in".
- **Settings: good defaults, as few settings as possible, and put a task's options on the screen they affect, not in a settings page** (Settings). → Agrees with Victor's settings-as-sentences, above.
- **Tables, menus, segmented controls.** Use nouns for column heads. Start with the most important items. Use no more than about 5–7 segments, and no more than about 6 tabs. Put icons on all items in a group or on none.

### Where we part from it
- **Platform conventions.** Much of the HIG is "use the system component so it behaves as people expect" (Back buttons, sheets, share sheets, SF Symbols). We are a web app on every platform, so we take the *reasons*, not the components.
- **Liquid Glass.** Apple's current look puts controls on a translucent layer over content. It is Apple's material, it needs Apple's renderer, and it does nothing for dense tables. Not adopted; the useful rule underneath it is "controls layer and content layer stay distinct".

## Reading / discovery queue (read as the relevant feature comes up)

**NOTE (2026-07-16): a canon GAP was found + filled — see [[design/object_page_patterns]].** Everything in
this file is *quantitative display* (Tufte/Few/Munzner) + *search* (Hearst). None of it covers "a central
object with many capabilities attached" (the bill page / war room). That literature — OOUX/ORCA, CRM record
pages, NN/G tab rules — now lives in its own digest.

**Owner-requested 2026-06-23 (digest + bank notes when reached — "so the brain keeps growing"):**
- **David McCandless — *Information is Beautiful*** — the popular infographic-design canon (visual
  storytelling, color, the "beautiful = designed" bar). Directly counters the "screams-AI / stale / generic"
  critique the redesign targets; mine it for *craft* moves that make the product feel intentionally designed.
- **"Data Visualization and Dashboard Design Case Study" (Medium article)** — a worked dashboard case study;
  concrete layout / hierarchy / KPI-tile decisions. Aim at the **Health/operator dashboard (Task #4)** + the
  bullet-graph gauges (PL-8) and the overall dashboard polish. (Find the specific article when reached; log
  the URL + the transferable decisions.)
- **CLEVER°FRANKE** (data-experience design studio, cleverfranke.com) — known for dense, beautiful,
  *data-driven* visual systems + identity. Reference for the visual-craft ceiling ("designed, not generic")
  and for data-as-aesthetic; study their case studies for color, density, and motion restraint.

**Standing (lower priority — read if a feature needs it):**
- **Tufte — *Envisioning Information*** full (color, maps, layering) — have the calendar-relevant core; revisit
  if we add maps/cartograms (50-state).
- **Norman — *Design of Everyday Things*** (affordances) + **Wroblewski** (forms/mobile) — for the eventual
  mobile pass + the tracking-star/filter affordances.

See also [[design/information_display]] (the rules), [[design/ui_redesign_spec]] (owner change-list), [[log]].
