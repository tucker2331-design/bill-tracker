## [2026-12-30] California could show a day's earlier vote as the latest, and one hearing twice
Labels: CA · bills · assumed · looking

**What was wrong.** The file gives a vote's day, not its time, and we took the last row in the file. The file is not in vote order: for AB1830 on 2026-08-13, vote 2 comes before vote 1. The source also lists some bills twice for one hearing (AB2169, 2026-04-21), and the bill page would have shown both.
**How much.** On the saved 2025-26 sample (240 bills, 223 with votes): 2 bills end on a day with several votes, and neither shows a wrong tally today, because AB1830's two were both 7-0. One hearing of 922 is listed twice. The whole session was not measured.
**Fix.** `latest_votes` in `states/ca_adapter.py`: the source's own vote number within one place, then the time it was recorded between places. A repeated hearing is kept once, as the calendar already did, and counted (`hearings_listed_twice`).
**Stops it coming back.** `test_ca_intake.py` uses those real rows, with the file read in both directions. The one assumption is on the CA.pubinfo line of `states/source_register.json`.
