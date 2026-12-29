## [2026-12-29] build | Each job files its own log page, so threads stop colliding
All of the last 40 merged pull requests changed the top of `log.md`, and at least 19 had to bring `main` in again first. New entries now go in `docs/log/`, one page per job. Older entries stay where they are, and one added there still counts.
- **Decided:** the coordinator thread approved building the log part first, with old and new ways both accepted during the change, [[workflow/persistent_memory]]
- **Learned:** all 519 old entries are found by search as before, and the thread lock needed no change, [[workflow/persistent_memory]]
- **Ideas:** none
- **Left over:** the same for the bug and review lists, and closing the old way, [[workflow/persistent_memory]]
