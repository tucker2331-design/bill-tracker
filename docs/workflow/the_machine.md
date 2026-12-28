---
tags: [workflow, owner, multi-state, principle]
updated: 2026-12-20
status: active
answers: how do we add another state | what is shared between states and what differs
---

# The machine: what moves per state and what stays put

**Owner, 2026-12-20 (verbatim):** "visually i think about it like a big machine we ship them to 50 different states but
each states elevation size spacing etc is a bit diff and we need to remember whats modular what moves around vs whats
stationary regardless and be very conciouss about it."

**Owner, 2026-12-18 (voice note, verbatim):** "just don't ever simplify anything." (Recorded here because it was missing
from the vault; it sits beside [[workflow/hardening_is_non_negotiable]] and [[workflow/research_full_sources]].)

The site's own list, part by part: [[architecture/shared_and_tuned]].

## How to read it

**Stationary (the same in every state, never tuned per state):**
- the bill path's station ids and drill keys (committee1, committee2, floor1, floor2, governor, …);
- the site's screens, the approved designs and their pixel check ([[workflow/approved_designs]]);
- the naming schema `<Where> · <What> · <Kind>` ([[ideas/naming_standardization]]);
- the guards: publish breaker, shape watch, site probe, outside checks, incident record, Health's layout;
- the rules: no text parsing on the lobbyist path, no silent fallback, one-write tab replace, the pre-push audit.

**Modular (moves per state, and must be written down where it moves):**
- the per-state config: chambers, stages, crossover, session length, timezone, vocabularies
  (`states/base.py`, `web/src/states/types.ts`);
- the sources and **what we assume about each one**: how often it changes, what its flags mean, what it covers
  ([[architecture/state_source_register]], `states/source_register.json`, pre-push point 21);
- the source-access rules (PA bulk feeds only; CA bulk files only; LIS: no pre-2025 data via the API);
- district files and census profiles.

**The rule:** before shared code relies on something about a state's data, decide which side it is on. If it moves
per state, it goes in the state's config or the source register with its check. It never sits as a quiet assumption
in shared code. The HISTORY.CSV freeze (4.5 months unseen) and the VA-only carryover idea ("this is kind of a va
specific solution … needs to be tuned state by state", owner 2026-12-19) are the two cases that made this a rule.

**"Don't ever simplify"** applies here: a state's difference is kept and recorded, never flattened into the shared
default because the shared default is easier.
