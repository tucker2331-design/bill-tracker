## [2026-12-30] A removed team member could come straight back through an old invite link
Labels: ALL · team · assumed · looking
**What was wrong.** Removing someone cut their access at once, but an invite link with uses left still worked for them, and for someone whose request was declined. A removed admin's own links also stayed live.
**Who saw it.** Nobody: no site has an owner list yet, so no link can be made.
**Fix.** `worker/teamdb.js`: a link made before an admin's no never works for that person, whatever they do in between; one made afterwards does. Removing an admin turns off the links they made, and so does taking away their admin rights (found when a second thread read the fix). A change and its record are now saved together, because the rule reads the record. Found with it: the page forgot the link before the server had answered, so a dropped connection lost it; it is kept until the link is accepted or refused (`web/src/state/team.ts`).
**Tests.** `worker/test_teamdb.mjs` (10 fail without the fix), `test_team_sql.py`, `tools/e2e/team_access.mjs`.
**Rule.** Taking something away has to close every door that gives it.
