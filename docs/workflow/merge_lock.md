---
tags: [workflow, review, quality]
updated: 2026-12-29
status: active
open_loop: The lock reports but does not block yet. Left: attack it on GitHub, the owner's approval step, then require `merge-lock` on main and set `ON = True` in `tools/merge_lock/rules.py`.
answers: how do we know every change was reviewed | why can't I merge | what does merge-lock check | how does the owner say yes to a change | what if the review bots are out of quota | how do I ship an urgent fix | can a thread get around the lock
---

# The merge lock

**Owner, 2026-12-29:** "how can we make sure that systemically all of our pushes are up to standard so they cant be pushed or committed unless they are yk or
something so i dont have to ask is everything how i told you to make it?"

GitHub refuses a merge to `main` unless the check `merge-lock` is green on the pull request's last commit. The check is written by
`.github/workflows/merge_lock.yml`, which always runs main's copy of itself, so a pull request can't change its own judge. **Not switched on yet** (see the open loop).

## What it takes to pass
| Rule | How it is decided |
|---|---|
| The final version was reviewed | Codex or Gemini finished a review of exactly this change. Only two things may follow without a new review: notes, and a merge of main that git makes by itself. A skipped, failed or out-of-quota bot is no review, and neither is a bot comment somebody else edited |
| Every finding is answered | Each has a reply from us of at least a short sentence. The lock can't tell a good answer from a bad one |
| Every check is green | The four required ones must have passed; any other that ran must not be red, Semgrep included |
| It is proven (`proof`) | When code behind a page, alarm or saved data changes, a test in the change must fail on the old code and pass on the new. The lock runs both itself. Settings, saved data and database files are reviewed but need no test |
| The owner said yes | Only for new or changed words on screen (`words`; a reading that breaks is a no, not an ask), a changed stylesheet, picture or approved design, or a change to the lock or another check that guards our work, a deleted test included. Adding a test to a list, or a new check in a file of its own, needs none |

Notes-only changes (`.md`, and pictures in `docs/`) need the four checks and nothing else. That is read from the files; there is no label. `CLAUDE.md`, `REVIEW.md` and
the skills are not notes. An exact undo of one of the last 50 merges needs no review, so a bad change can come out fast.

## Using it
- **Refused?** Open the `merge-lock` check: it lists what is missing. It looks again by itself when a check ends, a review arrives, a finding is answered or a commit lands.
- **Codex doesn't look again by itself** after a later push. Comment `@codex review` once the last code commit is in. Over 51 pull requests the median wait was under a minute, the longest 34.
- **The owner's yes:** kept rare and plain. Put all of a pull request's wording into one ask. When nothing else is missing, comment `/ask-owner`, one plain sentence saying
  what the yes covers, and a picture if it shows on a page; without them nobody is asked. Send the owner the same sentence, picture and link in their thread. GitHub then waits for the owner to press Approve. The yes
  covers that exact change; one more changed character needs a new one, a notes commit doesn't.
- **Urgent fix:** the same path. Undo first if that stops the harm; otherwise a small fix with its test and one `@codex review`.
- **Both bots out of quota:** the merge waits, which is free (the coordinator's choice, 2026-12-29). There is no switch to skip it.
- **A bug that got past the lock:** its fix adds an automatic check for that kind of mistake, not only a test for the one case.

## What it can't do
- It proves a reviewer looked, not that the reviewer was right. Two bots read the same way miss the same bugs ([[workflow/reviewer_strategy]]).
- A test that fails only because a new file didn't exist yet counts as proof, though it says little. A test made weaker but not deleted is left to the reviewer.
- `words` sees text in the sites' code (`web/src`). A layout moved around in code with no new words, stylesheet or design file is not noticed, and neither are words sent by `worker/`.
- It depends on GitHub starting it. It uses `workflow_run` and `issue_comment`, because GitHub announced it blocks `pull_request_target` on public repos from December 2, 2026. If it never starts there is no pass, so nothing merges.
- **Threads act on GitHub as the owner, who runs the repo.** A thread that set out to break the lock could try to change GitHub's rules, or add a workflow that writes its own
  pass and merge in the seconds before the lock answers. So `watch` judges every merge again afterwards from the facts, checks that GitHub still enforces the rules, and tells Slack.
  It is there to stop mistakes and shortcuts, not someone determined.
- If the repo goes private, check first that the plan still allows rules on branches and approval steps ([[ideas/going_private]]).

## Where it is
`tools/merge_lock/`: `rules.py` the rules, `gather.py` reads GitHub, `proof.py` and `words.mjs` find the two facts that need the code (run by
`merge_evidence.yml`, which can only read), `watch.py` looks after each merge. `test_merge_lock.py` tries to get bad changes past it; `python3 test_merge_lock.py -v` prints each refusal.

## Measured on the 51 changes merged December 27 to 29
Replayed with these rules: 18 were notes only and pass. Of 33 with code, 19 would have been held: 17 because something other than notes changed after the last review (one of them only a
skill file, one a clash with main settled by hand), two for unanswered findings, and one of the 17 also for a red Semgrep. The proof rule was run for real on the 24 that touched live code: 23 prove themselves, one only after a fault in the rule was fixed; the last changed only a site
setting, which now needs no test. The owner would have been asked for 7 of the 51 for a changed check or look, before counting new words. On five of the pull requests
open or merged on December 29 after the lock was written, the proof and new-words rules gave the right answer each time.
