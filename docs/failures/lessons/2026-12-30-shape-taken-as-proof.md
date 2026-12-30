---
tags: [failures, review, quality]
updated: 2026-12-30
status: active
answers: why did the words check miss text on screen | can code be told from words by how it looks
---
## [2026-12-30] The words check let two texts through on a look instead of a proof
Two of the new "nobody sees this" rules in `tools/merge_lock/words.mjs` guessed. `${n}.bills` was skipped because it looks like a storage key, though it can be put on a page a line later. A `catch` counted as
console-only without looking inside the console call, so `console.log(setErr(e.message))` passed. Found by Codex on pull request 439 before merging; the lock only reports, so nothing got out.
The next review found two more: a step was compared with its spaces stripped, so a check moved under an `if` in Python looked unchanged, and what was worked out inside a skipped value was not read.
The third found one more way past "this error is never shown", so that exception was taken out: a thrown error's text counts, as before.
**Rule:** an exception to a check must rest on where the thing sits, and must look at everything inside it. When it can't, the text counts. Both cases are planted in `test_merge_lock.py`. See [[workflow/merge_lock]].
