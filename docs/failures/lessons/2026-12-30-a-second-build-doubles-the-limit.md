## [2026-12-30] Building twice in one run would have used the look-up limit twice
Labels: VA · bills · assumed · review
**Found by** Codex on PR 440. After reading the missing actions, the Virginia rebuild tool built the list a second time in the same run. The limit of 150 single-bill look-ups is counted inside one build, so look-ups that failed the first time would be tried again under a fresh limit: up to 299 in a run.
**Fix.** One build a run. What was read is kept, and the next run builds with it.
**Pattern.** A limit counted inside a function holds per call. Before calling it twice, ask what the limit is per: call, run or day.
