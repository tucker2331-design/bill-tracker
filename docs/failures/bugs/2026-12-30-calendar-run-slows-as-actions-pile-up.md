## [2026-12-30] The calendar run would have slowed from seconds to hours by February
Labels: VA · calendar · slip · looking

Found by playing January forward on a copy, before release (PR 428). While the state's history file is frozen, the calendar adds the missing actions
from our own saved list. The list of added actions was attached to the table as a note, and pandas copies such a note again for every row it reads.

- **Measured:** 2,269 added actions made the step take 73 seconds; without the note the same step takes under 1. The cost grows with the square of the
  actions, and a full session has about 60,000, so the run would have passed its 120-minute limit. The calendar would then have stopped updating mid-session.
- **Why nothing showed it:** every test used a handful of actions, and today's live file adds only a few hundred.
- **Fix:** the list is kept beside the table, not on it.
- **So it can't come back:** `test_calendar_fill.py` checks that nothing rides on the table, and that no job attaches data to a table this way.
- **Proof the calendar is the same:** the release before the fix (913e8379) and after it, on the same simulated data (January 13, 2027, state file frozen), two runs six hours apart:
  149 and 165 seconds against 3 and 3. All 1,819 and 1,853 calendar rows match cell for cell, and so does every other tab; only the clock times each run stamps on itself differ.
