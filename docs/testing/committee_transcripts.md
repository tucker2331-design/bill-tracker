---
tags: [testing, sources, transcripts, virginia]
updated: 2026-12-26
status: active
open_loop: owner says whether to go on; then time the House marks in the first week of the 2027 session (next small step below)
answers: how do people make committee meeting transcripts | can we show what was said about a bill in committee | how does Richmond Sunlight do transcripts | where is the Virginia House committee video | is there a transcript demo | can a link open the video when my bill starts | what else can transcripts give the site | how long does a committee spend on a bill | do Senate subcommittees show up in LIS
---

# Committee transcripts, Virginia: how others do it, and a working copy (2026-12-26)

Owner: *"figuring out how ppl vibe coded transcripts for va general assembly committee meetings and see if we can get a
working demoed replica."*

**Answer: yes for the House, privately, with no AI and no cost.** The weak point is speed, not quality.
Demo builder: `tools/transcripts/meeting_demo.py` (used by no job and no site).

## How the one that works is built
Richmond Sunlight, an independent Virginia site. Read from its own code, `openva/rs-video-processor` (MIT licence, updated
2026-12-25): README, CLAUDE.md and the House scraper. Its other design notes were not read.
1. Finds meetings on the House video site, the Senate's Granicus and YouTube; downloads the video.
2. Uses broadcast or YouTube captions; sends a recording without captions to OpenAI's Whisper ($0.36 an hour, their figure).
3. Reads bill numbers and names off the screen, a picture every second; since December takes the House's own marks as well.
4. Names a speaker from the screen, from the House's list, or from a voice match above a set score. A tie is left unnamed.
5. Uploads the video and captions to the Internet Archive, which is where we may read them.

Also found, not read (their sites are blocked here): Citizen Portal (paid, transcripts and clips) and LegislativeAssistant.AI
(a Virginia tool that said transcripts were coming).

## What we may use
| Source | Gives | Allowed? |
|---|---|---|
| House video site, `video.house.virginia.gov` (new this month; the old Sliq site is gone) | second each bill starts, the vote, a marker for the member who is up, the YouTube ID | `robots.txt` names no limit (read 2026-12-26). The General Assembly's Terms of Service page says only "Content coming soon", its privacy page sets no limit on reading, and its `robots.txt` blocks only `/wp-admin/` (all read 2026-12-26) |
| Internet Archive, `virginiageneralassembly` | caption text | yes, text only ([[testing/influence_and_sources]]) |
| Senate video (Granicus), YouTube captions | | no, as before |

## What the test showed
One meeting: House Behavioral Health Subcommittee, 2026-02-05, 95 minutes, 10,886 words.
- **Bills and votes: 9 of 9** marked bills carry the same action and count as LIS's history file for that day.
- **Place: right for 9 of 9.** The bill's number is heard within 5 minutes of its mark for 8; for the other, HB 1398, the subject is
  (fetal deaths; read by hand).
- **Names: not good enough to pin on a sentence.** The House's member marks are typed by hand, seconds to half a minute from
  the words. The demo shows them as markers at their time and never says who spoke a line.
- **Speed is the problem.** Of 195 House committee recordings dated 2026-01-14 to 03-14 in the archive, 42 arrived within 7
  days (middle one: 75 days). Senate: 1 of 137. In session a bill has moved on by then.
- **Coverage is partial:** on 2026-02-05 the House site lists 15 committee meetings; the archive holds 10.

## What that suggests (opinion)
1. **The useful part is not the transcript, it is the link.** The House's marks alone could give "Watch this bill" on every
   House committee hearing, opening the video at that second. No captions, no waiting on the archive.
2. Transcripts work as a look-back tool: search a past session for who raised an argument.

## Next small step (R&D, if approved)
**Terms: read again on the day anything is scheduled,** because the page is empty today and could be filled (`vga.virginia.gov/help/terms-of-service/`).
No written limit is not written permission, so stay small: one page per meeting, one at a time, and add the source register entry with the build.
In the first week of the 2027 session, measure how many minutes after a House meeting its marks appear, on ten meetings.
Same day: propose "Watch this bill". Days later: stop, and write down why.

## Run dry: everything the recordings could give the site (2026-12-26)
Owner: *"run the transcripts dry for any possible good info we could get or use out of them for the site"*, *"sustainbly and
consistently obviously too"*. Two different sources came out of this, and the better one is not the transcript.

**The House's marks** (`video.house.virginia.gov`, 11 pages opened in all). 2,701 recordings, 3,784 hours, 2021 to 2026, by
its own count. Each committee page opened (one 2026, one from March 2022) lists every bill with the second it starts and a link to that
bill in LIS, so nothing is read out of words. The 2026 page also has the real clock time and the roll call; the 2022 page has bill
marks but no votes. The site's own code adds marks **while a meeting is live**. A search by bill returns every House hearing it had.
Not known: how many of the 2,701 are marked, and how late the marks are on a normal day.

**The captions** (Internet Archive, 316 committee meetings of 2026, 429 hours). Words only, and late.

| Use | What we measured | Runs by itself every session? | Verdict |
|---|---|---|---|
| **Watch this bill:** a link on each House hearing that opens the video when the bill starts | 9 of 9 bills right on the one meeting checked against LIS | Yes: codes, official, one page per meeting | **Best one.** Test in January. Owner, 2026-12-26: *"i was thinking you would just hyper link the bill, on the calender but its already hyperlinked to its bill page"*. It is, so the video link belongs on that hearing's line on the bill page, and the calendar's "Watch meeting" stays. Demo first |
| **Hear the debate on bills like yours,** in the drafting room | marks exist for 2022 as well as 2026 | Yes: same data, joined to the similar bills already shown | **Second.** Something a chat window does not have |
| **Your bill is up,** and how late a committee is running | marks carry clock time and arrive live | Only if they arrive within minutes; means asking the site often during meetings | Decide on January's timing |
| **How long this committee gives a bill,** so a speaker knows whether to prepare one minute or ten | 4,474 bill hearings. Middle time runs from 0.6 minutes (Senate Finance) to 9.0 (House Civil Law subcommittee). Between every other meeting of 27 committees the figure holds up fairly well (correlation 0.75) | Yes, better from marks than captions | Worth a demo once marks for a full session are held |
| **Senate subcommittees.** LIS never records what they recommend | 329 bills were discussed for 90 seconds or more in 88 Senate meetings on a day LIS shows nothing for them; LIS next said something 7 days later (middle case). Read ten Senate and House cases by hand: 9 real, 1 a misheard bill number | **No.** Senate captions took months in 2026, and reading a result out of words breaks our rule on codes | The most valuable gap found, with no usable source. Look again if the Senate gets a site like the House's |
| **Check our own calendar:** a recording with no meeting on our calendar means we missed one | not measured: the 2026 archive sheet is private to the jobs | Yes, and internal checks may read words | Good cheap check; build with the first item |
| Who spoke for or against | support heard in 17% of hearings, opposition in 15%; organization names come out garbled ("Pedmont", "ARP Virginia") | No | Drop. The owner already rejected a for-and-against list, and HODSpeak has cleaner names |
| Who said a line | House marks are up to half a minute off | No | Drop |
| The result, read from the words | captions mishear numbers ("Eyes 96" for 9 to 6) | No | Drop: LIS or the marks give it in codes |
| Written summary of a debate | | Needs AI on every hearing, and nobody checks it | Drop |
| Better predictions | no gain on average; a lead on bills that are hard to call: [[testing/transcript_prediction]] "Third study" | Only if captions come within days | Keep testing |

**Cost:** about 450 House recordings a year, one page each. **Other states:** a state with a source like this gets a setting
naming it; a state without one shows nothing. Pennsylvania and California were not looked at.

**What would break it, and what would show it:** the site is a month old and has no published data feed, so a redesign could
remove the marks. A meeting with a committee vote in LIS but no mark is counted; if most have none, stop and alert. A mark is
used only when its LIS bill and session match a bill we hold.

Related: [[workflow/rnd_lane]], [[testing/influence_and_sources]], [[ideas/idea_list]].
