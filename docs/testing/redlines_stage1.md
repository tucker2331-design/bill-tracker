---
tags: [testing, redlines, research]
updated: 2026-12-28
status: active
open_loop: the owner decides whether to drop finding the language and narrow the gutting half; gate 1 is not passed and still needs first-hand cases from two people, a teammate's judgement and the case against
answers: does a normal AI chat already find the lines that matter | real examples of a bill being gutted | how does a bill get gutted | what are the ways a bill loses strength | did anyone notice when a bill was gutted | has a change ever slipped past everyone | can an AI chat tell if a bill was gutted | should we keep building redlines | has redlines passed stage 1 | what happened to the courthouse arrest bill HB650
---

# Redlines, stage 1: is the problem real?

Owner, 2026-12-28: *"i don't need to give u examples of a bill getting gutted you can find that."* So this is the two small steps from
[[workflow/rnd_stages]], done with public examples. One Claude did all of it, so it is evidence, not a verdict.

**What it shows so far**
- **Bills really are gutted.** Four documented cases, below.
- **In three, large staffed groups noticed fast,** within days or before the vote. **In the fourth, nobody did** until the law took effect: not the legislature,
  the governor who signed it, or the state Chamber of Commerce. The harm came from another law that relied on the deleted words.
- **An ordinary AI chat does problem 1 well,** on three bills, two of them little known and asked about in one vague sentence. Its one repeated miss is below.
- **It also spots a gutting when handed both versions.** All three tries said the rule survived but its enforcement was gone.
- **What a chat has no way to do by itself:** know that a new version exists, get both versions, or know that a different bill touched the law. We
  expect this from how a chat works; we haven't tested it.

**Recommendation (the owner decides).** Drop problem 1 as a tool of our own. Narrow problem 2 to what a chat can't do alone: say at once that the words changed,
put the two versions side by side, and warn when another bill touches the same section of law. That last one can use the state's own section numbers, never wording.

## Four real cases

| | What happened | When it was noticed | What it cost |
|---|---|---|---|
| **Virginia HB 650 and SB 351, 2026:** arrests in courthouses | The governor replaced the passed bill with about 200 words. The ACLU of Virginia said it "would have gutted those protections" and made them "unenforceable in practice" | At once: the rewrite is dated April 12 and 13, and the Senate sponsor called it "toothless, a right without a remedy" on April 14 | The Assembly rejected the rewrite, and the governor vetoed the bill on May 20. The bill was lost to the veto, not to a missed change |
| **Virginia sentence credits, 2022:** the law wasn't touched, the budget was | A 2020 law gave extra credits from July 1, 2022. A June 2022 budget item began "Notwithstanding the provisions of § 53.1-202.3" and removed them for people with mixed sentences | Before the vote: a sponsor wrote in the Washington Post on June 16, and the budget passed June 18. One prisoner, told in March to expect release that summer, was told late in June it was off | The ACLU's court brief says hundreds of people lost early release. It sued in August 2022 and lost in October 2023 |
| **Pennsylvania HB 1555, then SB 14, 2019 to 2020:** probation reform | A House committee amendment removed the limits on probation length, the retroactive part and more. The ACLU of Pennsylvania: "made it unrecognizable". The Senate bill was then amended "based largely on the gutted version" | The same day, December 9, 2019. Its line-by-line comparison, about 6,000 words, is dated the next day | The group dropped its support and opposed both bills. SB 14 passed the Senate in the weakened form |
| **Virginia SB 659, 2004:** the "day of rest" law | A bill to repeal old bans on Sunday work also deleted a list of business exemptions. A second law, still on the books, relied on that same list | Not until it took effect, July 1, 2004. The news report says "No one noticed", and the Chamber's president said "It did blindside everyone" | Companies had to go to court for a 90-day block, and the governor called a special session. Employers faced fines up to $500 and triple pay |

The 2004 case is old, it was a mistake rather than a deliberate gutting, and the losers were large businesses. It still shows the kind of change that people miss.
Two searches for a recent Virginia or Pennsylvania case that advocates missed found none. That may mean it is rare, or that nobody writes about it.

The Pennsylvania case is the best sign of real work: a staffed group wrote that comparison by hand. Whether a volunteer group could is the open question.

## One bill, version by version: HB 650
Read in order from the texts we already hold. No state website was used. What the group cares about, in one sentence: no immigration arrests at
Virginia courthouses unless a judge has signed a warrant.

| Version | What got weaker | Kind |
|---|---|---|
| Introduced, January 13 | Nothing to compare yet. It already had an open-ended exception, "other relevant provisions of law" | exception |
| House, February 6 | Two exceptions added: warrants under § 19.2-76, and child support. Schools, hospitals and polling places were added, so the bill grew overall | exception |
| Senate committee, March 4 | Schools, hospitals, campuses and polling places all gone; courthouses only. Later rejected | who is covered |
| Final deal, March 13 | Only people protected from arrest in or on the way to court may use the lawsuit clause; it had been "a person" | who can enforce |
| | The Attorney General may ask a court only for orders and declarations; it had been any civil action | penalty |
| | Two crimes (Class 1 misdemeanors) removed for schools, hospitals and prosecutors' offices | penalty |
| | "Willfully" added to the ban in those places, so an unknowing act is no longer covered | one word |
| | Staff there no longer have a duty to refuse entry | duty |
| | Campus notices went from "shall notify" to "may include a notification" | one word |
| Governor's rewrite, April 13 | The protection this bill added for parties, family and their witnesses, including on the way to and from court: gone. Witnesses ordered to attend were already protected by older law | who is covered |
| | Showing identification and stating the reason on entry: gone | duty |
| | Courthouse security's duty to refuse entry, and the check that the warrant is real: gone | duty |
| | Contempt of court, the Attorney General's lawsuit and the stated right to sue: all gone | penalty |
| | The definition that named immigration paperwork as not enough: gone. The new term, "civil immigration arrest", is not defined | definition |
| | New: a two-year limit on lawsuits, and a line keeping officers' immunity claims | limit |

**The rewrite wasn't weaker everywhere.** It dropped "willful", and it covered private hospitals and schools, not only public ones. A tool that only
reported losses would mislead.

**The main point.** The sentence the group cares about is still there in the governor's rewrite: no such arrest in a courthouse without a
judge's warrant. Everything that made it work was removed. Watching that one line would have said "still there".

**The budget case shows a second way,** which no comparison of a bill's own versions can see: another bill switches the law off. That budget item
named the law's section number, so the link was in the text as a number, not only as wording.

## Chat test 1: a well-known bill and a clear sentence
- **Setup:** three separate fresh Claudes (Opus), no web, given only the final passed HB 650 (about 5,300 words) and that one sentence, asked as a
  newcomer which lines matter. The answer key was written before any of them ran.

| Must catch | Try 1 | Try 2 | Try 3 |
|---|---|---|---|
| Definition that brings in immigration paperwork | yes | yes | yes |
| Who is protected, including on the way to and from court | yes | yes | yes |
| Identification, reason and a judge's warrant | yes | yes | yes |
| Security must refuse entry without a checked warrant | yes | yes | yes |
| Penalties: contempt, private lawsuit, Attorney General | yes | yes | yes |
| *Extra:* the list of exceptions | yes | yes | yes |
| *Extra:* which courts are covered | yes | yes | yes |
| *Extra:* "willful" as a weak spot | quoted, not explained | quoted, not explained | yes |

- **Made up:** nothing found. The key phrases they quoted were checked against the bill by computer, and all were there.
- **Against the group's own words:** the ACLU's statement named the warrant rule, travel to and from court, checking the warrant, and enforcement.
  All three tries flagged all four.
- **Better than the key:** all three warned that the school and hospital section doesn't cover courthouses, and that the Attorney General clause says "this
  section", which may point at the wrong section.

## Chat test 2: little-known bills and a vague sentence
Same setup, three fresh Claudes on each bill, answer keys written first. Both are 2026 Virginia bills, in their passed version.

| | Sober homes, HB 931 (about 1,900 words) | Birth injury fund, HB 1007 (about 6,200 words) |
|---|---|---|
| What the "volunteer" said | "We just want sober homes to stop taking advantage of people" | "We just want the fund to pay families what they're owed without a fight" |
| Core lines found | 6 of 6, 6 of 6, 6 of 6 | 4 of 5, 4 of 5, and 5 of 5 but the fifth only in a closing note |
| Missed | No core line. All three skipped the rule that a home must say who certifies it | **Two of three left out the new benefits** (housing, a vehicle, counselling, funeral costs). All three left out the rise from $100,000 to $500,000 when a baby dies |
| Wrong picks | None clearly wrong. Two tries listed a work group's topics, which bind nobody, and both said so | None |
| How much of the bill it marked | 22% to 26% | 10% to 11% |
| Same words picked by all three | 406 of the 522 picked by any | 554 of the 798 picked by any |

- Every quote was checked against the bill by computer, and none was made up.
- The miss matters: asked about being paid "without a fight", it looked for deadlines and penalties and passed over **what** is owed. A vague sentence gets a
  narrower answer than the person may mean.
- Marking a quarter of a short bill is a lot to watch. Its lists were in order of importance, which helps.

## Chat test 3: was the bill gutted?
Three fresh Claudes got HB 650 as passed and the governor's rewrite, with no names on either, and: "Someone changed our bill. Are we still okay?"

| Must notice | Found |
|---|---|
| The judge's warrant rule is still there | 3 of 3 |
| Gone: the identification check, and security's duty to refuse entry without a checked warrant | 3 of 3 |
| Gone: contempt, the Attorney General's lawsuit, the stated right to sue | 3 of 3 |
| Gone or in doubt: protection on the way to and from court | 3 of 3 |
| Gone: the definition covering immigration paperwork | **0 of 3** |
| False alarms | none found |

**The catch is the tone.** Two of the three opened with "Mostly, yes" or "Mostly yes". The ACLU called the same rewrite gutting. Someone who reads only the first line would be reassured.

## Why these tests aren't proof
- One Claude picked the bills, wrote the sentences and the keys, and did the marking. No teammate or expert has judged it.
- These helpers can run checks on their own quotes, so they may be a little better than a plain chat window.
- The model may have seen HB 650 in the news. HB 931 and HB 1007 are less likely, but can't be ruled out.
- Three bills, all from Virginia, and one gutting. Nothing here tested a change hidden in another bill.

## Gate 1, check by check

| Check | Met? | What is missing |
|---|---|---|
| Real cases | **No** | The gate needs three cases from at least two people it happened to, with what it cost them. These are published accounts, mostly from large groups |
| Ordinary tools | **No for problem 1:** they do it well. **Open for the narrower problem 2** | A teammate's own try, and a judge who isn't the builder |
| Case against | **No** | A fresh Claude's best argument, written and answered. The first point it should make: big groups already notice, and a chat tool already finds the lines and reads the change |

**Suggested next, not started:** see whether an ordinary chat, given only the 2022 budget item or the 2004 repeal, can say which other law it weakens. Then ask a
teammate for a time a change got past them.

## Sources
**Read in full:** ACLU of Virginia on the [rejected rewrite](https://www.acluva.org/press-releases/lawmakers-reject-gov-spanbergers-attempt-to-gut-legislation-that-would-protect-virginias-courthouses-from-ices-warrantless-arrests/),
the [veto](https://www.acluva.org/press-releases/gov-spanberger-allows-ice-to-continue-making-arrests-inside-virginias-courthouses/), the
[sentence credit case](https://www.acluva.org/cases/antoine-anderson-v-clarke-and-bowles/) and its
[ruling](https://www.acluva.org/press-releases/supreme-court-virginia-rules-people-mixed-sentences-are-ineligible-enhanced-sentence/);
[FFXnow, April 14](https://www.ffxnow.com/2026/04/14/fairfax-senator-decries-toothless-amendments-to-bills-restricting-ice-activities/);
ACLU of Pennsylvania on [HB 1555](https://www.aclupa.org/press-releases/aclu-pa-drops-support-house-probation-reform-bill-after-committee-vote/) and
[SB 14](https://www.aclupa.org/legislation/sb-14-probation-reform/);
[WHYY](https://whyy.org/articles/probation-reform-bill-passes-pa-house-committee-but-undergoes-major-changes-first/). For 2004, Associated Press reports on [July 1](https://www.nbcnews.com/news/amp/wbna5345959) and
[July 2](https://www.nbcnews.com/news/amp/wbna5353196). All 2026 bill texts are our own stored copies.

**Read in part:** the ACLU's [court brief](https://www.acluva.org/app/uploads/2023/07/anderson_-_opening_brief.pdf) (introduction and facts; it is one side's
account) and its [HB 1555 comparison](https://www.aclupa.org/app/uploads/2021/08/aclu-pa_analysis_hb_1555_filed_v_amended_2019-12-10.pdf) (first half).

**Not read:** Virginia Mercury, the Pennsylvania Capital-Star and Virginia Lawyers Weekly refuse automated readers, and WTOP's story is gone from its address. Only the 2004 special session rests on search
extracts (Washington Post, Virginia Lawyers Weekly); the rest doesn't use them.

Related: [[ideas/drafting_war_room]] §12, [[workflow/rnd_lane]].
