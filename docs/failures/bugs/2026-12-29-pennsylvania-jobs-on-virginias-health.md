## [2026-12-29] Two Pennsylvania jobs were watched as if they were Virginia's
Labels: PA · health · state · looking
**What:** the jobs that write Pennsylvania's members and election results were on Virginia's Health list and on nobody else's. If either had failed, Virginia's Health would have gone red and its days-clean count would have broken, while Pennsylvania's Health said nothing. Neither had failed. The same mistake as [[failures/assumptions_audit]] #153 (New York's bill job).
**Cause:** Virginia's list is every scheduled job except the ones named as another state's, so a new job for another state lands on Virginia's unless someone remembers.
**Fix:** both are on Pennsylvania's list. A test now reads the state from each job's title and fails unless the job is on that state's list and no other. Found by the thread that keeps the repo tidy.
