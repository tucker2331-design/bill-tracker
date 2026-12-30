## [2026-12-29] Two open tabs could each report the same failed load
Labels: ALL · site · assumed · review
**Codex, PR 437, before it merged.** Failed loads wait in the browser until the server can be told. The "already sending" note was kept per tab, but the waiting list is shared by all of them, so two tabs could send the same failure and it counted twice. The fix a count is meant to prove would have looked better or worse than it was.
**Fix.** One tab sends at a time (the browser's own lock), and reads the list only once it is its turn. `tools/verify_site/steps/count_once.mjs` counted 2 before and 1 after.
**Rule.** Whatever is kept in the browser's storage belongs to every open tab. A guard over it must too.
**Its second review found another way.** If our server stored a report and its answer was lost on the way back, the page sent the same counts again. That happens on bad connections, which is just when there are failures to report. A report now has an id and stays unchanged until it is answered, and the server adds each id once.
**Rule.** Anything sent again after no answer needs an id the server remembers.
**Its third review found a way to lose one.** A failure in one tab, written while another tab was clearing the list it had just sent, was wiped with it. Three findings, one cause: a running total that every tab may change.
**Fix.** No total and no lock. Each failure is its own record with its own id, never changed after it is written; the server keeps one row per id. `count_once.mjs` plants all three cases.
**Rule.** The second finding with the same root is the sign to remove the root, not to add a guard.
**Its fourth review: right count, wrong day.** A failure kept until the visitor came back two days later was filed under the hour we heard of it, so an old outage would show as today's. Each record now carries when it was written, and the page sends its age.
**Rule.** Something that can wait before it is sent must carry when it happened, not only what.
