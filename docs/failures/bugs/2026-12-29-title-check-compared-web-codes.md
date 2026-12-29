## [2026-12-29] Pennsylvania's outside check would have called 12 right titles wrong
Labels: PA · health · alarm · looking
**What was wrong.** Since 17:58 UTC the bill job turns the web codes in Pennsylvania's titles into characters ("&#8211;" into a dash). The outside check still compared with the raw text, so its next daily run would have reported "12 title differs" and turned Health red for titles that are right. Another thread found it on the state's real export before that run.
**Fix.** `tools/verification/state_checks.py` decodes the title itself, not with the bill job's function, so a mistake in that function still shows. Planted: two coded titles that match, one that is really different and is named.
**Rule.** A change to how a value is written goes with a search for every check that compares it: here `state_checks.py` as well as the page.
