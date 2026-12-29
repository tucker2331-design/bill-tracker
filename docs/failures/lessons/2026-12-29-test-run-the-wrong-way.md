## [2026-12-29] A test run the wrong way passes without testing anything
**Codex, PR 433, before it merged.** The proof step ran a pytest file as a plain script unless it imported pytest, so its test functions were defined and never called. **Rule:** decide how to run a test from whether anything calls its functions, and plant a failing one to see it fail.
