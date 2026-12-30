## [2026-12-29] An old version of a sheet opened once, then "can't be opened"
Labels: ALL · bills · assumed · alarm

**What happened.** California's sheet of Nov 30 (version 126) opened, and 20 minutes later the job that should save it said the version had no link. Nothing was lost.
**Cause.** The version was looked up in Google's list of versions. Google groups versions afresh on every listing, so one that was there a minute ago can be missing from the next.
**Fix.** `session_copy.py` asks for the version by its id. It then opened and was saved. The refusal now also prints Google's own answer.
**Test.** `test_session_copy.py`: a version missing from the list still opens by its id.
