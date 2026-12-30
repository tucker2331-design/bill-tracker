## [2026-12-30] A position question left open on one bill could be answered on another
Labels: ALL · team · slip · looking

**What was wrong.** The War Room's bill page was reused when the address moved from one bill to the next. "Change to Support?" asked on HB 20 stayed open after pressing Back to HB 22, and Yes saved Support on HB 22 for the whole team. The question doesn't name the bill, so nothing showed the switch.
**Did it happen?** Reproduced on the built Pennsylvania site. Whether anyone ever did it isn't known: a position's history would show it only as a normal change.
**Fix.** Each bill of each session gets its own page (`key` on `WarRoomBill` in `web/src/App.tsx`), as each legislator already did.
**Stops it coming back.** `tools/verify_site/steps/positions.mjs` opens the question, presses Back, and fails if it is still open.
