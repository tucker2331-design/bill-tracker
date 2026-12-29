---
name: health
description: Read every site's Health tab, then trace and fix whatever is new so it and anything like it cannot come back. Use for the scheduled Health check, and whenever the owner asks if the sites are healthy or clean.
---

# Check Health

`[ -d web/node_modules ] || npm ci --prefix web`, then `python3 tools/verify_site/health.py --build`. It opens every site's Health tab as a
signed-in person sees it and sorts each line into new, known or gone.

- **0 new, 0 unread:** a scheduled run stops here. Read nothing else, change nothing, and finish in one line.
- **Not read:** that is the problem to fix. Never call it clean.
- **New:** first look for an open pull request already fixing it. If there is one, stop. Otherwise, the steps below, worst first.

**Usage:** plan usage only. No helper agents, no paid API, no extra credit. If a usage limit stops the work, push what is saved and leave
it: the line stays new, so the next run picks it up.

# Fix it, one line at a time

1. **See it.** The exact line, the rows or job log behind it, and when it began. Not the count alone.
2. **Name the cause.** Ask why until the answer is something we can change, or a source's own fault shown in its own data. Search
   `docs/failures/` first: a repeat means the last fix was too narrow. Is the data wrong, or the alarm?
3. **Fix the kind, not the case.** Where else can this happen: other states, jobs, tabs, and a state we have not added yet? Fix it in
   the shared place. If it is predictable, the system should repair itself and say so.
4. **Prove it.** A test that fails without the fix. Then rerun the job and read the Health tab again: done means the line is gone from
   the tab, not that the code merged.
5. **Write it down** (`docs/failures/bugs/<date>-<subject>.md`): cause, fix, what now catches its kind, and its `Labels:` line. Then run
   `python3 tools/bug_trends.py`: if that kind keeps coming back, it needs a check for every state, not one more fix.

**Never:** raise a limit, hide or relabel a row, skip a check, guess a value, or mark single rows as "checked by a person" to
make a line go away. The owner ruled that out on 2026-12-28 (`docs/workflow/rules_register.md`): only a rule that holds for any bill in any state.

**Not ours to fix** (the source is wrong, or has not published yet): add it to `states/health_known.json` with the evidence, what will
clear it, and a recheck date a few weeks out at most. After that date it counts as new again. Never list our own fault there.

**Needs the owner:** anything a visitor would see, an alarm limit, deleting data, a new source. Do the rest, put the question on
`docs/state/current_status.md`, and ask it once.
