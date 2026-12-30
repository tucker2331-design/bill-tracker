## [2026-12-30] The calendar's "next week" arrow was off when next week had meetings
Labels: ALL · calendar · slip · looking
**What was wrong.** The arrow moved seven days from the day in view and was switched off when that exact day fell after the last scheduled meeting. On a Friday, with the last meeting on the next Tuesday, next Friday is past the end, so the arrow was dead and Monday's hearings could not be paged to. The back arrow had the same fault with the first meeting. States post their schedules only days ahead, so in session this would have happened most weeks. The small month grid still reached those days.
**Fix.** `pageWeek` in `web/src/data/dates.ts` asks whether any day of that week falls between the first and last meeting, and lands there.
**Checked.** On the built Pennsylvania site with a planted schedule (today, last Saturday, next Monday): both arrows were off before; after, each reaches its week and stops there. `dates.regression.mjs` fails without it.
