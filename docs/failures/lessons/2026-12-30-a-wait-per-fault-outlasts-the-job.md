## [2026-12-30] A wait for each damaged tab could outlast the job, so the worst case was the silent one
Labels: ALL · health · silent · review
**What (PR 449, before it shipped):** the daily look at the saved sessions waited 90 seconds and read again for each tab that looked wrong. With 14 or more damaged tabs the waits alone passed the job's 20-minute limit, so GitHub stopped it before Slack was told, every time.
**Why it was missed:** every planted fault damaged one tab, and the test's wait was a stand-in that took no time.
**Rule of thumb:** a wait or retry inside a loop over faults grows with the damage. Wait once for all of them, and tell Slack about a step that was stopped, not only one that ended. The test now damages every tab and counts the waits.
