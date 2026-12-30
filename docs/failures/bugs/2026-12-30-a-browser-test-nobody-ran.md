## [2026-12-30] The browser test of joining a team had been broken for nine days
Labels: ALL · process · silent · looking
**What was wrong.** `tools/e2e/team_access.mjs` and `live_refresh.mjs` ran only when somebody remembered. When the sign-up form became required on 2026-12-21, the first one stopped at that form. Nothing said so.
**Fix.** Its pretend people have complete profiles, and both run on every change, inside the design-match job.
**Rule.** A test that nothing runs is not a test.
