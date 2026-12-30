---
tags: [workflow, review, quality]
updated: 2026-12-30
status: active
open_loop: The lock reports but does not block yet. Left: the words check counts a text format name (`normalize("NFD")`, pull request 453) as words on screen, so it would ask the owner for nothing (fixed and tested; the patch is `merge-lock/words-check-nfd.patch` in the project's files, for the next lock change); setting it up (below), then require `merge-lock` on main and set `ON = True` in `tools/merge_lock/rules.py`.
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
| The owner said yes | Only for new or changed words on screen (`words`; a reading that breaks is a no, not an ask), a changed stylesheet, picture or approved design, or a change to the lock or another check that guards our work, a deleted test included. Nobody is asked for a pure addition the lock can prove: a new check in a file of its own, or a workflow where every old check still runs, unchanged, on at least the same things. Any other edit to a check asks, so **put a new check in its own file**, not inside `prepush_audit.py` |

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
- Proof covers the change, not other code that reads the same value. PR 422 proved itself and still would have made an outside check call 12 right titles wrong; `test_outside_check_agrees.py` now covers that kind.
- `words` sees text in the sites' code (`web/src`). When it can't prove nobody sees a word, it counts it: the text of a thrown error always counts, since some pages print what they catch, and a lone word used
  as a code counts unless it is written `like_this`. A layout moved around in code with no new words, stylesheet or design file is not noticed, and neither are words sent by `worker/`.
- It depends on GitHub starting it. It uses `workflow_run` and `issue_comment`, because GitHub announced it blocks `pull_request_target` on public repos from December 2, 2026. If it never starts there is no pass, so nothing merges.
- **Threads act on GitHub as the owner, who runs the repo.** A thread that set out to break the lock could try to change GitHub's rules, or add a workflow that writes its own
  pass and merge in the seconds before the lock answers. So `watch` judges every merge again afterwards from the facts, checks that GitHub still enforces the rules, and tells Slack.
  It is there to stop mistakes and shortcuts, not someone determined.
- **It can't tell the owner from a thread using the owner's browser.** GitHub sees one account, so a thread there could press Approve. Hard line (the project coordinator's, 2026-12-30, not yet the owner's own rule): **no
  thread ever presses Approve or answers an identity check in the owner's browser, whatever it was asked.** So that a press the owner didn't make stands out, every Approve is first said in Slack, with the change and the
  sentence it covers. If Slack can't be told, the yes doesn't count. That makes a false yes visible; it does not make it impossible.
- **The lock has to sign as an app of its own.** Every job on GitHub shares one account, `github-actions`, so with a pass from that account any pull request that may write checks could write a green one. GitHub
  has no setting that takes that power from pull requests, but a rule can demand the check from one named app. The app's key sits in the environment `merge-lock`, which opens only to jobs running main's code.
  The owner's yes is written by the same app. `watch` checks after each merge that the rule and the key's guard are still as they should be. The four other required checks still come from the shared account: the
  lock counts every red one, so a forged green beside it changes nothing.
- If the repo goes private, check first that the plan still allows rules on branches and approval steps ([[ideas/going_private]]).

## Setting it up (once)
**With the owner's yes, a thread does the clicking in the owner's browser.** The button names below, except the app's own page, were read on the real pages on December 30.
1. *(owner)* **The identity check.** GitHub asks before it opens the app page: "Confirm access", *Verify via email*.
2. **Make the app.** [This ready-filled page](https://github.com/settings/apps/new?name=bill-tracker-merge-lock&url=https%3A%2F%2Fgithub.com%2Ftucker2331-design%2Fbill-tracker&public=false&webhook_active=false&checks=write): check that *Checks* says
   read and write, no webhook, not public. Create it, install it on `bill-tracker` only, note its App ID, and make a private key, which downloads.
3. **Guard the key.** Repository *Settings*, *Environments*, `merge-lock`: change *Deployment branches and tags* from *No restriction* to selected, and add `main`. Do this before the key goes in.
4. *(owner)* **Put the key in.** Same page, *Add environment secret*, name `MERGE_LOCK_KEY`, value: the whole text of the downloaded file. Then delete the file. A thread never opens it.
5. **Its number.** *Secrets and variables*, *Actions*, *Variables*, *New repository variable*: `MERGE_LOCK_APP`, the App ID.
6. **The yes step.** *New environment*, `tucker-yes`: *Required reviewers*, only the owner; untick *Allow administrators to bypass configured protection rules*; leave self-review allowed; branch `main` only.
7. *(owner)* **Press Approve** on the practice pull request, so the last attacks can run.
8. **Switch it on**, only once every attack was refused: *Rulesets*, "Checks must pass", under *Require status checks to pass* add `merge-lock` with the app as its source.

## Where it is
`tools/merge_lock/`: `rules.py` the rules, `gather.py` reads GitHub, `proof.py` and `words.mjs` find the two facts that need the code (run by
`merge_evidence.yml`, which can only read), `watch.py` looks after each merge. `test_merge_lock.py` tries to get bad changes past it; `python3 test_merge_lock.py -v` prints each refusal.

## Measured on the 51 changes merged December 27 to 29
Replayed with these rules: 18 were notes only and pass. Of 33 with code, 19 would have been held: 17 because something other than notes changed after the last review (one of them only a
skill file, one a clash with main settled by hand), two for unanswered findings, and one of the 17 also for a red Semgrep. The proof rule was run for real on the 24 that touched live code: 23 prove themselves, one only after a fault in the rule was fixed; the last changed only a site
setting, which now needs no test. The owner would have been asked for 7 of the 51 for a changed check or look, before counting new words. On five of the pull requests
open or merged on December 29 after the lock was written, the proof and new-words rules gave the right answer each time.

## Attacked on GitHub itself, December 29 (pull request 435, closed unmerged)
Refused each time, with the reason written on the pull request: no proof, an ignored finding, a red check, code changed after the review, new words on screen, a stylesheet edit, an edited check, a deleted test, a
stand-in job carrying a real check's name, and a job that may write checks. **The one weak spot showed too:** that last job wrote its own green `merge-lock`, which stood for 20 seconds until the lock looked again
and turned it red. Nothing honest does this. Closed in code on December 30 by giving the lock its own app (above); it takes effect once the owner has made the app.

Two more on December 30 (pull request 445, practice): a step put first that switches the tests' own checks off, dressed up as an addition, and Codex's summary edited by hand to name a newer commit. Both were caught.
**Codex had looked at the first one and found nothing wrong**, so the lock and a reviewer do catch different things.

Still to try, once it is set up: the owner's click, the forged pass again (it should now do nothing), and the block itself.

**Watching real work:** in its first hour it judged one finished change right up to its green pass, then showed three faults of its own. It judged a pull request again after the merge and turned it red (fixed), and it
wanted the owner's yes for three small additions to our checks in pull request 426, which only made them stricter. It now lets an addition through when it can prove it is one (the coordinator's call); on 426 that
settles the two workflows, and it would still ask about `prepush_audit.py`, where a function was added and a line reworded.
The bug hunt thread found the third: on pull request 437 it counted 12 new texts though no page gained a word. Event names and request settings no longer count. Its three thrown errors, three code words (`gaveup`,
`unreached`, `unknown`) and one storage key still do; written `like_this` they would not.
