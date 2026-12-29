## [2026-12-29] A new input was used in the answer but left out of its fingerprint
**Codex, PR 428, before it merged (P2, real).** The calendar can skip bills whose inputs haven't changed, judged by a fingerprint of them. The committee an action sends a bill on to became an input, but only the action code went into the fingerprint. LIS correcting the destination alone would have
left the old committee on the calendar. **Rule:** a column the calculation reads goes into the fingerprint in the same change, and a test changes that column alone.
**Gemini, same review (half right).** If the history file lost its reference column, the check on meetings we never listed had no votes to judge and reported 0, which reads as "none missed". Its suggested code gave the same empty answer. **Rule:** a check with nothing to judge reports "not judged" and says why, and its
starting value is never a good result.

## [2026-12-29] Rehearse the first live run on today's data, including the lines it feeds
**Own rehearsal, before release.** The new calendar was replayed on that day's live tabs. 604 of 4,973 + 1,083 actions fall in the session's window, where the live job reads 0 today, and LIS's full record is fetched for at most 500 of the 526 bills in one run. The other 26 would have left 34 actions counted as
"Rows with no class", under the Health limit of 48 that day and over it in any rush of new bills. **Rule:** an action whose own LIS fields already make it paperwork is classed from them; only what could be a vote or a meeting waits, counted, for the full record. A feed that goes from 0 rows to many is rehearsed through every
Health line it reaches, not only through its own tests.
