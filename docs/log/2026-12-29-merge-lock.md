## [2026-12-29] build | Were the last three days' changes reviewed, and a lock so nobody has to ask again
The owner asked whether everything shipped since December 27 was rigorously reviewed. All 51 pull requests had the four checks green and a finished Codex review, but
15 had code added after the last review. Re-reading that code found one real fault (a Virginia vote link in a new shape would have been shown as "Floor" with no warning), passed to
the site checks thread, which fixed it. The lock is built and reports on each pull request; it does not block yet.
- **Decided:** the owner asked for a lock on merges; the rules are on [[workflow/merge_lock]], with the owner's words in [[workflow/rules_register]]
- **Learned:** Codex doesn't look again after a later push unless asked, and a merge of main made by git alone needs no new review: [[workflow/bot_review_fold_in]], [[workflow/merge_lock]]
- **Ideas:** the lock itself: [[ideas/idea_list]]
- **Left over:** attack it on GitHub, the owner's approval step, then switch it on: [[workflow/merge_lock]]
