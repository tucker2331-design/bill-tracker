## [2026-12-30] audit | California and Pennsylvania in their first days of session
California's job would have stopped once the state listed its first January meeting, for about seven weeks. Reproduced on the 2025-26 sample with the hearing table removed, fixed and tested in `california_first_meetings.patch`. Pennsylvania's calendar still listed meetings held December 3, 10 and 17 when read on December 30, so held meetings do not vanish the same day.
- **Decided:** none
- **Learned:** the hearing table first appears weeks after the first listed meeting; a committee vote, analysis or "set for hearing" row is the sign it must exist. Release day on [[state/fixes_waiting]], the full story in the patch's own bug page
- **Ideas:** none
- **Left over:** the patch goes out December 31 and still needs a bot review; the seats and roll-call patches need rebasing over it. On [[state/fixes_waiting]]. No outside check covers Pennsylvania's or California's calendar, [[testing/state_outside_checks]]
