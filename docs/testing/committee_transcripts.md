---
tags: [testing, sources, transcripts, virginia]
updated: 2026-12-26
status: active
open_loop: the owner looks at the private demo and says yes, no or change it; then the next small step below
answers: how do people make committee meeting transcripts | can we show what was said about a bill in committee | how does Richmond Sunlight do transcripts | where is the Virginia House committee video | is there a transcript demo | can a link open the video when my bill starts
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
| House video site, `video.house.virginia.gov` (new this month; the old Sliq site is gone) | second each bill starts, the vote, a marker for the member who is up, the YouTube ID | `robots.txt` names no limit (read 2026-12-26). No terms found on the front page; the General Assembly's own site terms still to be read before any scheduled use |
| Internet Archive, `virginiageneralassembly` | caption text | yes, text only ([[testing/influence_and_sources]]) |
| Senate video (Granicus), YouTube captions | | no, as before |

## What the test showed
One meeting: House Behavioral Health Subcommittee, 2026-02-05, 95 minutes, 10,886 words.
- **Bills and votes: 9 of 9** marked bills carry the same action and count as LIS's history file for that day.
- **Place: right for 9 of 9.** The bill's number is heard within 5 minutes of its mark for 6; for the other 3 the subject is
  (sodium labels, opioid distribution, fetal deaths; read by hand).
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
In the first week of the 2027 session, measure how many minutes after a House meeting its marks appear, on ten meetings.
Same day: propose "Watch this bill". Days later: stop, and write down why.

Related: [[workflow/rnd_lane]], [[testing/influence_and_sources]], [[ideas/idea_list]].
