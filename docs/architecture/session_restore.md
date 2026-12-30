---
tags: [architecture, archive, alerting, restore]
updated: 2026-12-30
status: active
open_loop: where a second copy outside Google should live waits for the owner; nothing is uploaded
answers: a saved session is damaged, what do I do | how do I restore a saved tab | what watches the saved sessions | what if someone deletes a saved tab | which jobs can write to the archive | can we really get an old session back | what does SAVED_SESSIONS in Slack mean | is there a copy outside Google | what would a private backup need from the owner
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
- **Everything is in one Google account.** If the account itself were lost, so would every saved session. No copy is held anywhere else. See the next section.
- **California before 2025-26 and Virginia's bill lists before 2026** were never saved, so there is nothing to restore.
- A tab made and lost between two daily looks was never on the list. The log of the job that made it names it.

## A second copy outside Google (built and practised, nothing uploaded)
`outside_copy.py` packs the saved sessions into one file, searches it for anything private, and brings every tab back from that file alone. It has no way to send the file anywhere. Run it with mode `outside-practice` of `session_copy.yml`. **2026-12-30: 20 of 20 tabs came back with every cell the same, 6.5 MB** ([run](https://github.com/tucker2331-design/bill-tracker/actions/runs/52692207393)).

- **What goes in is a list, never "everything but".** Only known kinds of tab, with exactly the known columns. A new column or a new kind of tab stops the pack until a person has read it.
- **Left out:** members' emails and office phone numbers (their cells are emptied), New York, and an old internal test. Team positions, notes and contacts are not in these sheets at all.
- **Then every cell of the finished file is searched** for email addresses, phone numbers and keys. Three texts are allowed by their fingerprint, all printed by Virginia in public meeting notices. One more stops the pack.
- **What the search can't see:** a private sentence typed into an existing column, with no address, number or key in it. No job of ours writes one there.

**Where it goes is the owner's choice,** because a file anyone can download can't be taken back. A plain file on this public repo is ruled out: the owner wants everything behind sign-in ([[architecture/verification_durability]], 2026-09-28).

| Choice | What the owner does | What it risks |
|---|---|---|
| A private GitHub repository | Says yes, lets Claude's GitHub app reach it, makes one key that can write to that repository only, and pastes it into this repo's secrets. About three minutes, and again when the key runs out if it has an end date | Whoever gets into the owner's GitHub account can read it |
| A locked file in public, opened with the Google key GitHub already holds | Nothing | A leaked key opens every copy already downloaded. If that key is lost or replaced, older copies can't be opened, so it fails in the very accident it is for |

The key steps come from a web search; GitHub's own help pages could not be opened from here, so check them on the screen when the time comes. Sending the file is not built, and waits for the choice.

## Who can write to the saved tabs
Every job signs in as the same Google user, so the lock on a tab stops people, not our jobs. What stops a job is that it doesn't know the workbook. `test_archive_writers.py` lists the only files that may, with what each does, and fails on a new one until a person has read it. Two run by themselves:
- **Virginia's calendar job,** at a new session: it writes `Session_<code>`, and a worse sheet never replaces a better one.
- **The monthly tidy-up** (`compact_archive.yml`): it takes off columns it has checked are empty, so no cell changes.

The bill jobs only add copies.
