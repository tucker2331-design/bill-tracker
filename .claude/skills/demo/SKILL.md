---
name: demo
description: The checks to run before showing the owner any mockup, design, feature idea, name, statistic or recommendation. Use before publishing a demo or proposing anything new.
---

# Before the owner sees it

For a small change the owner asked for, skip "Think first" 1 and 3; everything else still applies.

The owner should be able to disagree with a conclusion, never catch a missed check.

**Think first**
1. Say why it should exist: the question only it answers, what answering that costs today, and the case against.
2. Search `docs/` for earlier decisions on it, and read `docs/design/information_display.md`,
   `docs/design/dashboard_and_visual_language.md` and `docs/design/owner_design_voice.md`. Follow them, or say why not.
3. Compare at least two real options. Show the winner, what killed the others, and what would make the winner wrong.

**Check every item**
- **Numbers:** each has a source we are allowed to use, says what it counts and out of how many, and adds up. No source,
  no number. Example data is marked as simulated.
- **Claims:** sourced, calculated or opinion, and labelled. "Similar" and "typical" need the calculation behind them.
- **Rules:** if you lean on a rule, apply all of it, not the convenient part.
- **Reader:** a volunteer, not an expert. Plain names that say what a thing is, never a metaphor. A list of people says why
  they are on it.
- **No sentence written per case.** One template with values filled in, or nothing.
- **Look:** grey by default. Colour only for its fixed meanings: amber caution, red dead or stale, blue links, times and
  the active item. No coloured bands or side stripes on cards. Categories are small capitals, not coloured pills.
- **Scale:** works for all 56 jurisdictions, a federal site and a master site: no clashes, no list of states in a name, no
  copy per state where one shared thing would do.
- **New vendor or service:** terms and price read, and the price still works as we grow.

**Build the mockup**
- Add to the existing approved page and republish at the same link. A new page only if the owner asks.
- One page per link, desktop width, with the real site's header and styles (`tools/design_mocks/desktop/`).
- Open it at 1440 px and at phone width and look at it before sending.
- Say exactly what changed. Once approved, a copy is locked in the repo and the site must match it:
  `docs/workflow/approved_designs.md`. The link stays free for the next demo.
