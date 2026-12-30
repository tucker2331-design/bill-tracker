## [2026-12-30] audit | New York's bill job in the first weeks of session
Read `ny_bill_tracker.py` as it would run from January 6, and the logs of its 21 full runs since December 14. One fault: a single bill page that will not load stopped the whole list on a green run. Fixed and tested in `new_york_one_bill_page.patch`. Also read: the shared code every job writes its sheets with. No fault. Google refuses a whole write if one cell passes 50,000 characters, so I measured the longest cell of three finished sessions' bill lists (Virginia 2026, California and Pennsylvania 2025-26): 10,551. The move to the 2027 session, the saved copy before it and the first filling of new bills read right.
- **Decided:** none
- **Learned:** the outside check forgives New York bills that moved lately when our copy is old, so it can pass on a frozen list; the red run is what notices. The full story is in the patch's own bug page, its release on [[state/fixes_waiting]]
- **Ideas:** none
- **Left over:** the patch needs a release with content1 and a bot review: [[state/fixes_waiting]]
