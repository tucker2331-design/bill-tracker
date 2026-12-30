## [2026-12-30] A check that skipped a session still said everything passed
Labels: VA · research · silent · review

Codex, on PR 441: `even_inputs.py check` printed a warning for a session with too few finished bills, then exited as passed because an earlier session was fine.
**Fix:** `hints` returns the sessions it could not judge beside what it found, and the command fails when there are any. A test plants a 2025 with 50 bills after four good sessions.
**Rule.** "Not checked" is never "passed". Anything a check skips must reach its answer, not only its printout.
