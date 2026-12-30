## [2026-12-30] audit | Slack messages and scheduled checks, as they would behave in the first days of session
Read the Slack note, Cloudflare's timed starts and Virginia's timed checks for January 5 to 20, and replayed the 2026 hearing and meeting lists through them. Four faults, all fixed in patches that wait their turn in [[state/fixes_waiting]]: a held hearing told as "no hearing scheduled now", a missing-meetings check that would ring about a meeting posted minutes ago, a meeting-time check that used UTC in the evening, and the word "LIS" in Pennsylvania's note. The timed starts and the monthly clean-ups that run January 1 were read too; nothing found.
- **Decided:** none
- **Learned:** what each fault was and how it was measured, in each patch's own bug page; the order they go in is on [[state/fixes_waiting]]. I also rebuilt a subcommittee fix that `quiet_failures.patch` already holds, and threw mine away: a file's waiting patches come first, `grep <file> bug-hunt/*.patch`
- **Ideas:** none
- **Left over:** no bot has reviewed the patches; read the first January run of the missing-meetings check. Both on [[state/fixes_waiting]]
