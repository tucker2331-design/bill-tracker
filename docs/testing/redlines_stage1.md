---
tags: [testing, redlines, research]
updated: 2026-12-28
status: active
open_loop: gate 1 is not passed; still needs first-hand cases from two people, a teammate's try and judgement, two more bills in the chat test, and the case against
answers: does a normal AI chat already find the lines that matter | real examples of a bill being gutted | how does a bill get gutted | what are the ways a bill loses strength | did anyone notice when a bill was gutted | has redlines passed stage 1 | what happened to the courthouse arrest bill HB650
---

# Redlines, stage 1: is the problem real?

Owner, 2026-12-28: *"i don't need to give u examples of a bill getting gutted you can find that."* So this is the two small steps from
[[workflow/rnd_stages]], done with public examples. One Claude did all of it, so it is evidence, not a verdict.

**What it shows so far**
- **Bills really are gutted.** Three documented cases, below.
- **But in all three, someone noticed fast,** within days or before the vote. These were large, staffed groups. Nothing here shows a small volunteer group
  missing one, and nothing shows it doesn't happen: a change nobody noticed doesn't get a press release.
- **An ordinary AI chat did problem 1 well on one bill.** Three tries out of three found every core line. Under gate 1's own rule, if that
  holds on two more bills, problem 1 is dropped as a tool of ours.
- **The key sentence can survive while the bill is gutted.** That is the part of problem 2 worth testing next.

## Three real cases

| | What happened | When it was noticed | What it cost |
|---|---|---|---|
| **Virginia HB 650 and SB 351, 2026:** arrests in courthouses | The governor replaced the passed bill with about 200 words. The ACLU of Virginia said it "would have gutted those protections" and made them "unenforceable in practice" | At once: the rewrite is dated April 12 and 13, and the Senate sponsor called it "toothless, a right without a remedy" on April 14 | The Assembly rejected the rewrite, and the governor vetoed the bill on May 20. The bill was lost to the veto, not to a missed change |
| **Virginia sentence credits, 2022:** the law wasn't touched, the budget was | A 2020 law gave extra credits from July 1, 2022. A June 2022 budget item began "Notwithstanding the provisions of § 53.1-202.3" and removed them for people with mixed sentences | Before the vote: a sponsor wrote in the Washington Post on June 16, and the budget passed June 18. One prisoner, told in March he was going home, was told late in June he wasn't | The ACLU's court brief says hundreds of people lost early release. It sued in August 2022 and lost in October 2023 |
| **Pennsylvania HB 1555, then SB 14, 2019 to 2020:** probation reform | A House committee amendment removed the limits on probation length, the retroactive part and more. The ACLU of Pennsylvania: "made it unrecognizable". The Senate bill was then amended "based largely on the gutted version" | The same day, December 9, 2019. Its line by line comparison, about 6,000 words, is dated the next day | The group dropped its support and opposed both bills. SB 14 passed the Senate in the weakened form |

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
| Governor's rewrite, April 13 | Protection for parties, family and witnesses, including on the way to and from court: gone | who is covered |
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

## The ordinary AI chat test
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

**Why this isn't proof**
- One bill, and a tidy one. Its courthouse lines sit close together.
- The same Claude wrote the sentence, the key and the marks. The sentence was already clear, which a newcomer's may not be.
- The model may have seen news about this bill, though it was told to use only the text.
- It tested finding the lines, not noticing a change to them.

## Gate 1, check by check

| Check | Met? | What is missing |
|---|---|---|
| Real cases | **No** | The gate needs three cases from at least two people it happened to, with what it cost them. These are published accounts from large groups |
| Ordinary tools | **No, and leaning against us on problem 1** | Two more bills, a teammate's own try, and a judge who isn't the builder. Problem 2 hasn't been tried with ordinary tools |
| Case against | **No** | A fresh Claude's best argument, written and answered. The first point it should make: big groups already notice, and a chat tool already finds the lines |

**Suggested next, not started:** the same chat test on two more bills, one long and messy; then an ordinary chat given HB 650's passed version and the
governor's rewrite, and asked whether the protection survived. Later, ask a teammate for a time a change got past them.

## Sources
**Read in full:** ACLU of Virginia on the [rejected rewrite](https://www.acluva.org/press-releases/lawmakers-reject-gov-spanbergers-attempt-to-gut-legislation-that-would-protect-virginias-courthouses-from-ices-warrantless-arrests/),
the [veto](https://www.acluva.org/press-releases/gov-spanberger-allows-ice-to-continue-making-arrests-inside-virginias-courthouses/), the
[sentence credit case](https://www.acluva.org/cases/antoine-anderson-v-clarke-and-bowles/) and its
[ruling](https://www.acluva.org/press-releases/supreme-court-virginia-rules-people-mixed-sentences-are-ineligible-enhanced-sentence/);
[FFXnow, April 14](https://www.ffxnow.com/2026/04/14/fairfax-senator-decries-toothless-amendments-to-bills-restricting-ice-activities/);
ACLU of Pennsylvania on [HB 1555](https://www.aclupa.org/press-releases/aclu-pa-drops-support-house-probation-reform-bill-after-committee-vote/) and
[SB 14](https://www.aclupa.org/legislation/sb-14-probation-reform/);
[WHYY](https://whyy.org/articles/probation-reform-bill-passes-pa-house-committee-but-undergoes-major-changes-first/). HB 650's texts are our own stored copies.

**Read in part:** the ACLU's [court brief](https://www.acluva.org/app/uploads/2023/07/anderson_-_opening_brief.pdf) (introduction and facts; it is one side's
account) and its [HB 1555 comparison](https://www.aclupa.org/app/uploads/2021/08/aclu-pa_analysis_hb_1555_filed_v_amended_2019-12-10.pdf) (first half).

**Not read:** Virginia Mercury and the Pennsylvania Capital-Star refuse automated readers, and WTOP's story is gone from its address. Nothing above rests on them.

Related: [[ideas/drafting_war_room]] §12, [[workflow/rnd_lane]].
