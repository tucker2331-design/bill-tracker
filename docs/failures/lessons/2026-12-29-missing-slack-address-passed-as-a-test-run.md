## [2026-12-29] A missing Slack address would have passed as a test run
Labels: all · health · silent · review
**What was wrong.** The daily page check (PR 426, before release) treated "no Slack address" and "this is a test run" as the same thing. If the address were ever lost from GitHub's settings, a real run would have found broken pages, told nobody and ended green, and the watcher would have read that green as "everyone was told". Codex found it.
**Fix.** A real run without an address fails, even on a day with nothing to report. Test: `test_page_check.py`.
**Rule.** "Nothing to send to" is never the same as "asked not to send". A switch for test runs is its own value, not an empty setting.
