## [2026-12-30] Rebuilding Virginia's 2026 list could never finish: its last actions are filed under 2027
Labels: VA · bills · assumed · alarm

**What happened.** The first two check runs of `tools/session_archive/rebuild_va.py` read 300 bills' own action lists, and the count of bills lacking their latest action stayed at 445 of 3,645. Nothing was saved: the check refused, as it should.
**Cause.** On 17 November 2026 LIS closed the bills carried over to 2027 with "Left in Committee ...". The 2026 bills file shows that as each bill's last action, but the bill's action list holds it only when asked under session 20271. HB9: 5 actions under 20261, 7 under 20271, same bill id. 443 of the 445 are such bills. We assumed a session's list holds all of that session's actions.
**Fix.** For bills still behind, the tool asks the live session's list too, and takes only actions newer than the bill's own list and no later than its last action in the finished session's file. So nothing the bill does in 2027 can enter its 2026 record. It shares the ordinary limit of 150 single-bill look-ups a run, and the next run builds with what was read.
**The live job** is not affected: it asks for the live session, where these actions are.
**Test.** `test_session_copy.py`: HB9 with both of LIS's lists; a later 2027 action is left out; the limit holds; a look-up that fails is counted and asked again.
