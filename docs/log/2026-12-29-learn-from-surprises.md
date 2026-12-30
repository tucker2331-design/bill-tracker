## [2026-12-29] test | Virginia vote forecasts can learn from their own surprises
Studied every 2025 and 2026 vote we got wrong or could not call. Nearly all are a whole party block going the other way, and surprises repeat inside one session for the same sponsor, room and alike titles. A layer that learns from them,
`tools/calibration/session_memory.py`, gained in 2022, 2024, 2025 and 2026, and passed its one run on 2023, which had been kept aside. Locked for 2027. Nothing on a site changed.
- **Decided:** nothing new by the owner; it reads titles, so it stays internal, [[testing/first_vote]]
- **Learned:** expect 0.4 to 1.2 points more hard votes called right (corrected 2026-12-30: [[log/2026-12-30-even-inputs]]); 2023 showed 3.9 because the forecast leaned to yes that year, and most of that is one general correction; the same idea fails in Pennsylvania, [[testing/first_vote]], [[testing/outside_sources]], [[testing/pa_replication]]
- **Ideas:** none
- **Left over:** score it after the 2027 session; Virginia has no untouched past session left, so 2027 is the next clean test, [[testing/first_vote]]
