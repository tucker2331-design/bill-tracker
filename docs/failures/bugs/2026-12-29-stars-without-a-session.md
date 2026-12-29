## [2026-12-29] A starred bill became a different bill when the session changed
Labels: ALL · site · season · looking
**What was wrong.** The browser saved stars as bill numbers alone (`bt.tracked`). When a site moved to a new two-year session, a starred HB 17 of 2025-26 became a starred HB 17 of 2027-28, with no sign of it. The list of bills already
starred because of a team position had the same fault, so a new position on a reused number would not have starred the bill. California changed sessions on 2026-12-14, so its older stars may already be on the wrong bills. Pennsylvania changes about 2027-01-05.
Reproduced on the real Pennsylvania site build with only the session code swapped: 3 stars before, the same 3 after. With the fix: 3, then 0, then 3 again when the old session comes back.
**Fix.** Stars are saved with their session (`web/src/state/star_rules.ts`, `bt.stars.v2`). Each state's settings say which sessions share bill numbers (`billNumbering`). Virginia's odd-year regular session continues the even year's numbers; its special sessions reuse numbers
later regular sessions use too (measured on Open States files: 201 between the 2020 special session and 2021, 53 between 2022's and 2023, 223 between 2024's and 2025, every one a different bill), so they are kept apart.
**Old stars.** The old list is read once and never written or deleted. Virginia and Pennsylvania had shown one numbering, so those stars keep it. California had shown two, so its old stars stay starred and are marked unsure. A star that matches no bill in the list is
kept as unplaced. Nothing on screen says either yet: that needs new words, and so the owner's yes.
**Also fixed.** Two open tabs overwrote each other's stars; each change now starts from what is saved. A failed save now leaves a console warning.
**Other things saved by bill number, checked the same day.** Team positions, the Involved star, position history, contacts and Slack snapshots are all stored with state and session, so none can move. Shared links can: [[state/open_anti_patterns]].
**Rule.** A bill number is only half an identifier. Anything saved, linked or compared carries the session too. Test: `web/src/state/__tests__/star_rules.regression.mjs`.
