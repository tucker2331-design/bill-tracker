## [2026-12-29] test | The merge lock attacked on GitHub, and watched on real work
Bad changes were put on a practice pull request (435, closed). All were refused with the reason written out. The lock still only reports.
The false pass is closed in code: the lock will sign as a GitHub app of its own, whose key opens only to main's code. It waits for the owner to make the app.
- **Decided:** when both review bots are out of quota, merges wait (the coordinator's choice); the owner is asked about a check only when it may get weaker or the lock itself changes: [[workflow/merge_lock]]
- **Learned:** a job allowed to write checks can show a false pass for a few seconds; the lock overrules it and the after-merge look would report it; three times it held or would have asked about sound work, and what changed: [[workflow/merge_lock]]
- **Ideas:** none
- **Left over:** the approval step, switching it on: [[workflow/merge_lock]]. `CLAUDE.md` still says three review rounds and then the owner decides, while the lock wants the final version reviewed however many it takes; the wording waits for the owner
