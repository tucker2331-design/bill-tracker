## [2026-12-29] Two open tabs could each report the same failed load
Labels: ALL · site · assumed · review
**Codex, PR 437, before it merged.** Failed loads wait in the browser until the server can be told. The "already sending" note was kept per tab, but the waiting list is shared by all of them, so two tabs could send the same failure and it counted twice. The fix a count is meant to prove would have looked better or worse than it was.
**Fix.** One tab sends at a time (the browser's own lock), and reads the list only once it is its turn. `tools/verify_site/steps/count_once.mjs` counted 2 before and 1 after.
**Rule.** Whatever is kept in the browser's storage belongs to every open tab. A guard over it must too.
**Its second review found another way.** If our server stored a report and its answer was lost on the way back, the page sent the same counts again. That happens on bad connections, which is just when there are failures to report. A report now has an id and stays unchanged until it is answered, and the server adds each id once.
**Rule.** Anything sent again after no answer needs an id the server remembers.
