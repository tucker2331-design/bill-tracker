## [2026-12-29] A fix was described, tested and filed, but was not in the version sent for review
**Codex and Gemini, PR 426, before it merged.** The notes and the test said Pennsylvania's members and elections jobs had moved to Pennsylvania's Health list. The change itself was missing: to show the test fails without the fix I put the old file back, and never put the fix back in. GitHub's own test run failed on it too.
**Rule:** take a fix out only in a copy of the repo, and after a push read the test results of that exact version before saying what it holds.
Also in the page check (Gemini): one member's unreadable list of earlier ids would have stopped the whole state's run, so now that member is reported and the rest are opened; and a link written without its folder was not followed.
