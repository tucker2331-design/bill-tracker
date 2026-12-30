---
tags: [testing, prediction, sources, virginia, pennsylvania]
updated: 2026-12-29
status: active
answers: which outside facts could improve our vote predictions | how do we stop a lucky idea from looking good | have we tried lobbyist positions, money or election results | do other states' votes predict Virginia's
---

# Facts we don't hold yet: could an outside source improve the hard votes?

What we hold is close to used up ([[testing/first_vote]], [[testing/pa_replication]]). This page lists outside sources and tests the best of them.

## The rule against luck, written before any result (2026-12-28)
About 100 ideas have been scored on the same past sessions, so some will look good by chance.
- **Virginia: 2023 is set aside.** No idea on this page is scored, tuned or looked at on 2023 until one version is final. Then it is run once. Choosing uses 2024, 2025 and 2026.
- **Pennsylvania: 2021-22 is set aside** for facts taken from named votes. Choosing uses 2019-20, 2023-24 and 2025-26.
- **To earn its one run:** z of 3 or more over the locked forecast on the choosing sessions together, on hard votes, and no session below zero. **To pass:** z of 2 or more on the session set aside.
- **How untouched they are, honestly:** Virginia's 2023 votes were scored once by an old model, and used as past record in one study, but never to choose an idea for first votes. Pennsylvania's 2021-22 bills helped choose rounds 4 and 5, but not these
  facts. So neither is as clean as 2027. A November study had also seen the co-sponsor idea help in 2023-24 and 2025-26 ([[testing/pa_replication]], round 3), so those two sessions were not a fresh look; 2021-22 was.

**Earned its one run (written before the run):** Pennsylvania, co-sponsors who sit on the bill's first committee. Final version: the whole co-sponsor list, seats read from roll calls before the filing day. The first eight signers alone
are run beside it as a check on late signers; the whole list decides.

**Result of that run, 2021-22, 4,112 bills: passed.** z 5.4 on every bill and 3.9 on hard bills (first eight signers alone: 4.5 and 3.0). Details: [[testing/pa_replication]], round 6. Virginia's 2023 was still unused after this round (it was used on 2026-12-29, below).

**Earned its one run (written before the run, 2026-12-29):** Virginia, learning from this session's own surprises ([[testing/first_vote]], "What our misses share"). Hard votes on the
choosing sessions: z 2.6, 5.4 and 4.2 in 2024, 2025 and 2026, none below zero, over the locked forecast. Final version: `session_memory.py` as committed in a7d93de7, before 2023 was built into a score.

**Result of that run, 2023, 18,962 votes on 1,654 bills: passed.** z 3.7 on hard votes and 5.1 on every vote; hard votes called right rose from 62.3% to 66.3%. Most of that size is the layer undoing a lean to yes that only 2023 had; expect 0.5 to 1.3 points (corrected inputs give 2023 z 3.9, 62.3% to 66.2%) ([[testing/first_vote]]). Virginia's 2023 is now used up: no later idea can claim it as a clean test.

## What was tested in this round (2026-12-28)

| Idea | Choosing sessions, hard votes | Verdict |
|---|---|---|
| **Pennsylvania: how many co-sponsors sit on the bill's first committee** (seats from named votes) | z 7.7: 0.4, 5.7, 6.3 | **kept**, passed on 2021-22, locked for 2027-28 |
| Pennsylvania: how past votes on the sponsor's bills split | z -1.8 | dropped |
| Pennsylvania: how past votes on the same law split | z -1.2 | dropped |
| Pennsylvania: how the room's votes on that party's bills split | z 0.0 | dropped |
| **Virginia: how each party in Pennsylvania voted on the most alike bills before** | z 1.5: 0.5, 2.6, -0.7 | dropped |
| the same with Pennsylvania's answers shuffled between bills, as a control | z 0.7: -0.6, 2.7, -0.7 | shows 2025's 2.6 was luck |
| Virginia: co-patrons who sit in the room | z -0.9: -0.6, 1.4, -2.1 | dropped |

Only 11% of Virginia bills have a close match.
Matching reads titles, so it was for research only. More states would raise the matches; the shuffled control says to expect little.

## Outside sources, for Virginia's hardest third
"In time" means known before the vote it would forecast. "Terms not read" means the site could not be opened from our work machine, whose network allows only listed sites.

| Source | In time? | Past sessions | May we use it? | State |
|---|---|---|---|---|
| Money given to members and committees (Virginia Department of Elections) | yes: giving to members stops during session | 1999 on | public records; its site refuses automated requests, so new months need another way in | tested on two months: donors don't move votes on their issues ([[testing/money_and_vulnerability]]) |
| Lobbyist filings (Virginia ethics council) | **no:** the yearly report is due July 1, after session. An older form asked what was lobbied, not for or against | not checked | terms not read | not worth getting for this |
| Named groups' written testimony, for or against (House) | partly: only once a bill is on an agenda | 2021, 22, 24 to 26; House only | allowed | tested: helped bill fate 2022 to 2025, not 2026 ([[testing/first_vote]]) |
| Lobbyists' bill positions in other states (Colorado and a few more ask for them) | yes for earlier years | not checked | terms not read | needs title matching; see the Pennsylvania result before spending on it |
| State cost estimates | **no:** many are written or changed after the decision ([[failures/assumptions_audit]] #145) | 2025 on by our rules | allowed | dropped |
| Legislative election margins | yes | 2019 on | read from Wikipedia | tested, no gain |
| How each district voted for president or governor | yes | 2016 on | the state's results archive **forbids AI tools** in its robots file, so it was not used; OpenElections has no Virginia files yet | **untested, no usable source** |
| District make-up (Census) | yes | all | public domain | tested, no gain |
| The other chamber's version | yes | all | held | in the model; the newest vote on it adds nothing ([[testing/next_party_vote]]) |
| Other states' votes (Open States) | yes, for earlier votes | 2017 on for Pennsylvania | public domain (CC0) | tested above, no gain |
| News coverage | yes | few | some outlets allow it | tested, too few bills |

**Reading:** for Virginia, no free official source known to us both arrives in time and says where a party stands on a particular bill. That is what the hard third turns on. Two things could still add it: AI reading of the official summary
(waits for the owner) and the team's own notes from talking to offices.
