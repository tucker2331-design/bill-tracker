---
tags: [knowledge, pa, votes, source, predictions]
updated: 2026-12-28
status: active
answers: where do Pennsylvania's committee and floor votes come from | how do we know how each Pennsylvania member voted | what blocks Pennsylvania vote predictions | does Pennsylvania publish committee votes | is Open States right about Pennsylvania votes
open_loop: how many hours Open States runs behind in session is not measured; measure it on the first voting days of January 2027. The job is built but has no schedule until the owner says yes
---

# Pennsylvania's member votes: the sources

**Short answer:** Pennsylvania has no bulk file that says who voted which way. Open States has every vote with names, for free, and it matched Pennsylvania's own totals on all 418 votes we could compare.

| Source | Whose | Floor | Committee | Names | Form | How fresh |
|---|---|---|---|---|---|---|
| Roll-call RSS, one per chamber (`/house/rss/session/votes`) | official | yes | **no** | **no, totals only** | feed; roll-call number in each link | about the last 4 months; delay not measured |
| Bill History export | official | totals | no | no | hourly file | [[knowledge/pa_bill_history_xml]] |
| One web page per roll call | official | yes | yes | yes | page by page: **not used** (owner: bulk only; about 5,900 pages in 2025-26) | - |
| Open States session file | public domain copy | yes | yes | yes | zip; link behind a sign-in, one per session | its page says monthly. The 2025-26 file was made on Nov 17, 2026 and still is that one on Dec 28 |
| **Open States API v3** | public domain copy | yes | yes | yes | asks only for bills changed since a day; key already in GitHub | changed bills every day through Dec 28 |

## Checked on 2026-12-28 (run 52400897698 and the session file)
- **Right:** PA's feeds listed 418 floor votes on one bill since June 29. The session file has 415 with the same yes and no counts; the other 3 are the Senate votes of Nov 17, which came after the file was made, and the
  API has them with the same counts. The API run itself compared 340 votes: 340 matched, 0 different, 0 missing. 47 more items are attendance, nominations and calendar votes, which Open States mostly leaves out.
- **Whole:** 4,337 roll calls (2,705 committee, 1,632 floor), 331,730 votes. The names add up to the totals on every one. 1,296 votes (0.4%) had no person id; in a second run
  (52402071772) all 375 of those were one member, Tom Jones, whose id the session file does have. A live run must keep that member, by an official id, never drop the votes (the same fault as Virginia's [[state/open_anti_patterns]] #26).
- **Cost:** no money. 48 requests for 946 bills changed in 7 weeks. We allow ourselves 400 a day of the 500 allowed. Quiet days change 10 to 80 bills, about 1 to 4 requests.
- **Committee votes have no official count to compare with, so each is matched to the bill's own official history** (the Bill History export). For 2025-26, 3,860 of 3,863 committee votes have the bill in that committee, and 3,684 (95%) have an official
  committee action on the same day. The other way round, 207 of 3,245 official committee reports (6%) have no recorded vote, mostly House Rules and Judiciary. **How far that goes:** it shows the committee, the bill and the day are real and the names add up. It
  cannot show that one member's yes was not a no; only PA's page for that vote says so, and we don't read pages one by one.

## What this means for the predictions
Predictions learn from past votes, so a delay of hours or a day costs little; showing the result of a vote quickly can use PA's own totals. The live run is built and tested: [[testing/pa_member_calls]]. Overall accuracy is a poor yardstick there, because committees mostly vote yes ([[testing/pa_replication]]).

## The job (built, no schedule, never run on the live tab)
"PA · War Room · Update" (`pa_member_calls.yml`), by hand only: `test` writes nothing, `preview` writes to a tab no page reads. It reads the bills changed since last time from Open States, keeps every vote in the `Member_Votes` tab, checks floor votes against PA's own totals
and committee votes against the official history, and then remakes the lists. It allows itself about 75 requests a run out of our 400 a day. If the connection drops it keeps what it has and carries on next time.
**Turning it on is its own yes, apart from Virginia's:** a daily schedule and `predictions: true` in `web/src/states/pa.ts`.

**Code:** `legislators/pa_votes_feed.py`, `legislators/pa_member_votes.py`, `pa_member_votes.py`, `tools/calibration/pa/pa_live_calls.py`.
