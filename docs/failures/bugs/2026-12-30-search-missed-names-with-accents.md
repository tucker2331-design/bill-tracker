## [2026-12-30] Search could not find a member whose name has an accent unless you typed the accent
Labels: ALL · site · slip · looking

**What was wrong.** The search page and the legislator list compared letters exactly. "Perez" did not find Sasha Pérez, "Limon" did not find Monique Limón, and "Gonzalez" found only one of California's two. An apostrophe typed on a phone (’) never matched the straight one the states use, so "O’Mara" found nothing.
**Who it hid.** Members with an accent or an apostrophe in their name: 6 of 145 in California's list, 5 of 288 in Pennsylvania's, 3 of 164 in Virginia's (apostrophes only failed when typed as ’). Their bills were missing from those searches too.
**Fix.** `searchText` in `web/src/data/legislators_rules.ts` is the one way search compares text: lower case, no accents, straight apostrophes. What is shown is still the source's own spelling.
**Stops it coming back.** Real names in `legislators.regression.mjs`; checked on the built California site before and after with seven searches.
