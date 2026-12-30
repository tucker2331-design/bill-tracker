## [2026-12-30] A Pennsylvania committee's second agenda for a day lost its bills
Labels: PA · calendar · lost · looking
**What was wrong.** Meetings with the same day, committee and time are written once, because agencies are listed in both chambers' feeds. "Call of Chair" is a time too, so a committee listed twice for one day that way kept the first agenda and dropped the second's bills. It was counted as a duplicate, which said nothing about the bills. The saved feed has none; it would have shown in session.
**Fix.** Still one card, with the bills of every entry. `test_pa_calendar.py` fails without it.
**With it.** The team's contact log for a bill or a legislator was cut at the newest 200 entries without saying so (`worker/index.js`). It now gives the whole log.
