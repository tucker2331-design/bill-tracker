## [2026-12-29] A display name was compared with an account name, so every real review would have been refused
**Codex, PR 433, before it merged.** The merge lock ignores a bot's comment that somebody else edited. It compared the editor's account with our own label for the bot ("Codex"), which can never match, and Codex edits its own comment on every
review. The planted tests edited the comment as the owner and never as the bot, so they passed. **Rule:** a check that refuses needs a planted case of the normal thing it must let through, copied from what the source really sends, not only cases of what it must stop.

## [2026-12-29] A test run the wrong way passes without testing anything
**Codex, PR 433, before it merged.** The proof step ran a pytest file as a plain script unless it imported pytest, so its test functions were defined and never called. **Rule:** decide how to run a test from whether anything calls its functions, and plant a failing one to see it fail.
