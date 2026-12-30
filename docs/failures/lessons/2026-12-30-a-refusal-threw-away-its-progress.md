## [2026-12-30] A refused run threw away the work the next run needed
Found by Codex on PR 438 (the tool that builds Virginia's 2026 bills again), before it ever ran.

The tool reads at most 150 bills one by one per run and keeps them for the next run, then refuses while some are still missing. GitHub's `actions/cache` only saves when the job succeeds, and a refusal fails the job. So every run would have fetched the same 150 bills from the state and never finished.

**Lesson:** when a job may refuse and is meant to go on next time, save its progress in a step of its own that runs after a failure too (`actions/cache/restore` first, `actions/cache/save` with `if: always()`). `openstates_probe.yml` already did this.

**Again the same day (Codex on PR 440).** The tool also wrote its progress down only after the last look-up, so a request that failed near the end lost everything read before it. Fixing the one path that was reported had left the others. Now one `finally` keeps what was read whatever fails, and a run that fails before reading anything leaves the old file alone.
