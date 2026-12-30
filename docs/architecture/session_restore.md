---
tags: [architecture, archive, alerting, restore]
updated: 2026-12-30
status: active
open_loop: a second copy of the saved sessions outside Google, locked, waits for a yes
answers: a saved session is damaged, what do I do | how do I restore a saved tab | what watches the saved sessions | what if someone deletes a saved tab | which jobs can write to the archive | can we really get an old session back | what does SAVED_SESSIONS in Slack mean
---

# A saved session is damaged: how we know, and how to put it back

How sessions are saved in the first place: [[architecture/session_archive]].

## How we know
Once a day `ALL · Archive · Watch` (`session_watch.yml`) reads every cell of every saved tab and compares it with a list of what was saved. Slack is told when a tab changed, shrank or is gone, when the list itself is gone, and when the look could not be done. It repeats once a day until it is put right.
- **The list** is the tab `Saved_Tabs` in VA · Ops, another workbook, so one accident can't take a tab and its line. New saved tabs add themselves. Nothing takes a line off.
- **The copy a site's pages read** (`Bill_Tracker <session>` in the state's own sheet) must be there, must match a saved copy, and must name its session.
- It starts when Virginia's calendar job ends, whatever the result, because Cloudflare's clock starts that one.

## Putting one back
Start `ALL · Archive · Update` (`session_copy.yml`) by hand. The box called revision takes the tab's **whole** name, as Slack gave it.

1. Mode `mend`, with the tab's name. For a site's own copy write the state first: `VA Bill_Tracker 20261`.
2. Read the last line. It says where the good copy came from and that every cell matches. If it says no copy gives the tab back, nothing was written.
3. Start `ALL · Archive · Watch` by hand. It should say every saved tab is there.

A copy is taken only if its cells give the fingerprint we wrote down when it was saved, so a wrong or half-damaged one can't be used. It looks in the state's own sheet first, then in Google's older versions of the archive, newest first.

| Case | What to do |
|---|---|
| The whole archive workbook was deleted | The owner restores it from Google Drive's trash, within 30 days. Then mode `mend` if a tab is still wrong |
| The list `Saved_Tabs` is gone | Restore it from VA · Ops' own version history, because it knows what should be there. Only if that fails: look through the archive for anything missing, then mode `accept` with the word `start` |
| A `Session_<code>` tab really was replaced by a better one | Virginia's calendar job does that only at a new session. Compare the two, then mode `accept` with its name |
| A saved tab was deleted on purpose | Mode `accept` with its name takes it off the list |

## The practice run (mode `drill`)
It copies every saved tab into memory, loses each one in turn, checks that the watch rings, brings it back and compares every cell. It asks Google for reading rights only, so it can't change a sheet even by mistake. Run it after changing any of this. **2026-12-30: 27 of 27 tabs were noticed and came back with every cell the same,** 24 from Google's older versions and 3 bill lists from the copy the site reads. The states' live tabs were left out on purpose, because the next session replaces them. Half of each site's own copy was lost too, and came back from the archive.

Google hands an old version over as an Excel file. That cuts a tab's name at 31 letters and turns a Windows line end into a plain one. The first practice runs brought back only 21, then 26, for those two reasons. So every tab of the old version is tried, whatever it is called, and line ends are put back from another copy of the same list; the fingerprint decides both.

## What we could not get back
Today, nothing. What could still go wrong:
- **Google decides how long old versions last.** Tabs marked "from Google's older versions" depend on that. A look every day is what keeps the gap short.
- **Everything is in one Google account.** If the account itself were lost, so would every saved session. No copy is held anywhere else. A second copy outside Google is being planned (2026-12-30): 15 tabs, about 4.8 MB packed, for Virginia, Pennsylvania and California, without members' emails and office phones. **It can't be a plain file on GitHub:** the repo is public and the owner wants everything behind sign-in ([[architecture/verification_durability]], 2026-09-28), because Virginia's terms may not allow republishing. The proposal is a locked (encrypted) copy; nothing is uploaded until that is agreed.
- **California before 2025-26 and Virginia's bill lists before 2026** were never saved, so there is nothing to restore.
- A tab made and lost between two daily looks was never on the list. The log of the job that made it names it.

## Who can write to the saved tabs
Every job signs in as the same Google user, so the lock on a tab stops people, not our jobs. What stops a job is that it doesn't know the workbook. `test_archive_writers.py` lists the only files that may, with what each does, and fails on a new one until a person has read it. Two run by themselves:
- **Virginia's calendar job,** at a new session: it writes `Session_<code>`, and a worse sheet never replaces a better one.
- **The monthly tidy-up** (`compact_archive.yml`): it takes off columns it has checked are empty, so no cell changes.

The bill jobs only add copies.
