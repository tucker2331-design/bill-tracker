## [2026-12-29] A new input was used in the answer but left out of its fingerprint
**Codex, PR 428, before it merged (P2, real).** The calendar can skip bills whose inputs haven't changed, judged by a fingerprint of them. The committee an action sends a bill on to became an input, but only the action code went into the fingerprint. LIS correcting the destination alone would have
left the old committee on the calendar. **Rule:** a column the calculation reads goes into the fingerprint in the same change, and a test changes that column alone.
**Gemini, same review (half right).** If the history file lost its reference column, the check on meetings we never listed had no votes to judge and reported 0, which reads as "none missed". Its suggested code gave the same empty answer. **Rule:** a check with nothing to judge reports "not judged" and says why, and its
starting value is never a good result.
