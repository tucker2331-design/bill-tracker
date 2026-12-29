## [2026-12-29] A half-finished merge passed every check, and a page's last error went unread
**Gemini, PR 426, before it merged.** Bringing `main` in left a note half merged: the "both versions" lines git writes were still in `docs/state/open_anti_patterns.md`, and one fixed entry was listed as open. Two files had clashed and I looked at only one. The pre-push audit read that
file and passed it, because no check looked for those lines. **Fixed at the cause:** the audit now refuses any file that holds them.
Also in the new page check: an error raised after the last page of a run was collected and never reported. **Rule:** a list that is emptied at the top of a loop needs emptying once more after it.
