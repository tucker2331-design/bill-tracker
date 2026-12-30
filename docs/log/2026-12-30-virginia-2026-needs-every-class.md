## [2026-12-30] fix | Every Virginia bill gets its class, and the 2026 list isn't saved without them
The rebuilt 2026 list had a class for 1,000 of 3,645 bills, because LIS ignores page numbers in its class list. The "Hunt bugs" thread wrote the fix (ask by bill number); it ships here so the 2026 copy needn't wait. The rebuild refuses while a class is unread. A bill LIS itself leaves out is saved as unknown and named.
Looked up by hand on LIS, one at a time: the search page and one of its script files, the bill lists of 20261 and 20271, and their classes the old way and the new way. About 20 requests in two threads.
- **Decided:** none by the owner
- **Learned:** what a whole saved list needs [[architecture/session_archive]]; LIS takes a list of bill numbers, and leaves 8 resolutions of 2026 out [[knowledge/lis_api_reference]], [[failures/bugs/2026-12-30-virginia-bill-classes-stopped-at-1000]]; the class gap is closed [[state/open_anti_patterns]]
- **Ideas:** none
- **Left over:** save Virginia's 2026 list [[architecture/session_archive]]
