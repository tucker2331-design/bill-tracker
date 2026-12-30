## [2026-12-30] A member's start date given as only a year would have stopped a state's whole bill job
Labels: ALL · people · assumed · looking

**What was wrong.** `chamber_since` in `states/members.py` read every date as a full day. Open States may give only a year or a month. One such date on one serving member would have raised an error nobody caught, and no bills would have been written that day.
**Did it happen?** No. Found by reading, before a new session's member records arrive.
**Fix.** A date like that is not on record: the page already has words for it, and it is counted in `members_since_unknown`.
**Stops it coming back.** `test_members.py` plants both kinds; without the fix it stops with the error.
