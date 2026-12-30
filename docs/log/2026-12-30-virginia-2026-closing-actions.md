## [2026-12-30] fix | Rebuilding Virginia's 2026 bills: the last actions are filed under 2027
The rebuild check ran twice from `main`. It built all 3,645 bills, but 445 lacked their latest action, and reading 300 of their own lists changed nothing. LIS keeps the November "Left in Committee" actions of carried-over bills in the 2027 list only. The tool now asks there too. Nothing has been saved yet.
Looked up by hand on LIS, one at a time: the two bulk files of 20261 (`BILLS.CSV`, `HISTORY.CSV`), HB9's id, and HB9's action list under 20261 and 20271. Five requests.
- **Decided:** none by the owner
- **Learned:** a limit counted inside a function holds per call [[failures/lessons/2026-12-30-a-second-build-doubles-the-limit]]; a bill's action list depends on the session asked for [[knowledge/lis_api_reference]], [[failures/bugs/2026-12-30-finished-session-actions-filed-under-the-next]]; LIS ignores page numbers in its class list, so an earlier fix does not work [[state/open_anti_patterns]]
- **Ideas:** none
- **Left over:** finish the check runs, save the list if it is whole [[architecture/session_archive]]
