## [2026-12-30] A Today page left open overnight kept yesterday's date
Labels: ALL · site · stale · looking
**What was wrong.** The date under "Today" was read once, when the page opened. Back at the tab the next morning it still said the day before, beside a meetings strip that had moved on.
**Fix.** The date is read each time the page is drawn, and coming back to the tab draws it.
**Checked.** On the built Pennsylvania site with the clock moved on a day: "Wed, Dec 30" beside a strip for Dec 31 before, Dec 31 on both after.
**With it.** A contact logged from a page left open overnight was dated the day before; the form now takes today's date when it is opened (`web/src/components/ContactLog.tsx`).
