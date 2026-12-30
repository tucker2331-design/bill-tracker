## [2026-12-29] fix | Stars keep their session, so a new session can't star the wrong bill
Found while looking for quiet failures in the War Room. Built and tested on a copy; it must be live before Pennsylvania's session changes about 2027-01-05.
- **Decided:** old stars that could mean either session stay starred and marked, never guessed and never dropped, [[failures/bugs/2026-12-29-stars-without-a-session]]
- **Learned:** Virginia's special sessions reuse numbers that later regular sessions use for other bills, and its odd-year sessions continue the even year's, [[failures/bugs/2026-12-29-stars-without-a-session]]
- **Ideas:** none
- **Left over:** the page doesn't yet say when stars belong to an earlier session, and a shared link names no session, [[state/open_anti_patterns]]
