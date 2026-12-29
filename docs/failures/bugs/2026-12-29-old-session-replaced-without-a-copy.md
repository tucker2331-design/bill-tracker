## [2026-12-29] A new session replaced the old one with no copy kept
Labels: ALL · bills · lost · looking

**What happened.** Every state's sheet holds one session. When California's new session began, its bill job replaced the 2025-26 bills, calendar and committee lists on 2026-12-14, and we kept no copy. Virginia's calendar was saved, its bill list was not. Pennsylvania's 2025-26 tabs would have gone about 2027-01-05, New York's from 2027-01-01.
**Why nobody saw it.** The change was the right one for the site, so nothing was red. Only the calendar had been thought of as worth keeping.
**Fix.** `session_copy.py`: the finished session is copied and compared cell for cell first, and the new one waits if that fails ([[architecture/session_archive]]).
**Test.** `test_session_copy.py` plants half a copy, one wrong cell, an empty copy, no archive and a full archive: each is refused. `test_pa_bill_tracker.py` and `test_ny_bill_tracker.py` show the old bills stay.
