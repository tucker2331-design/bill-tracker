---
tags: [testing, redlines, research]
updated: 2026-12-29
status: active
open_loop: the owner decides whether to drop finding the language and narrow the gutting half; gate 1 is not passed and still needs first-hand cases from two people, a teammate's judgement and a case against written by someone else
answers: does a normal AI chat already find the lines that matter | real examples of a bill being gutted | how does a bill get gutted | what are the ways a bill loses strength | did anyone notice when a bill was gutted | has a change ever slipped past everyone | can an AI chat tell if a bill was gutted | should we keep building redlines | how often do two bills change the same section | what should a volunteer ask an AI chat about a bill | what would our own tool add over a chat | how do the AI's lines get into our site without extra work | will people actually use redlines | has redlines passed stage 1 | what happened to the courthouse arrest bill HB650
---

# Redlines, stage 1: is the problem real?

Owner, 2026-12-28: *"i don't need to give u examples of a bill getting gutted you can find that."* So this is the two small steps from
[[workflow/rnd_stages]], done with public examples. One Claude did all of it, so it is evidence, not a verdict.

**What it shows so far**
- **Bills really are gutted.** Four documented cases, below.
- **In three, large staffed groups noticed fast,** within days or before the vote. **In the fourth, nobody did** until the law took effect: not the legislature,
  the governor who signed it, or the state Chamber of Commerce. The harm came from another law that relied on the deleted words.
- **An ordinary AI chat does problem 1 well,** on three bills, two of them little known and asked about in one vague sentence. Its one repeated miss went away
  in all three tries once six fixed questions were added to the message.
- **It also spots a gutting when handed both versions,** and finds a harmful sentence buried in another bill when handed that bill.
- **What it can't do is the looking:** know that a new version exists, or go through every other bill each week. Asked about unchanged wording, it told the
  volunteer to do that search by hand.

**Final recommendation (the owner decides).**
1. **Finding the language: don't build a tool.** Keep the six questions, which cost nothing, as the way to ask any chat. Reopen it only if teammates' own tries come back wrong.
2. **Noticing the gutting: keep going, narrowed to the looking.** Say when a bill's words changed and show both versions; warn when another bill touches the same section.
   Its next proof is about noise and sources, not cleverness: half of the bills we could check share a section with another bill.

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

## Chat test 4: the same vague request plus six fixed questions
Would a fixed checklist have caught the miss? Same bill (HB 1007), same sentence, three fresh Claudes, with this added: *"Who is covered? What must be done or
paid for? How much? By when? What happens if they don't? Who or what is left out?"* The questions ask what words do, not what a group should care about.

| | Without the questions | With them |
|---|---|---|
| New benefits (housing, vehicle, counselling, funeral) | 1 of 3, in a closing note | **3 of 3** |
| The $500,000 award when a baby dies | 0 of 3 | **3 of 3** |
| How much of the bill it marked | 10% to 11% | 18% to 22% |

So yes, it would have caught it, and it needed no tool: a longer message was enough. The price is about twice as many lines to watch, 25 to 29 passages.

## Chat test 5: a change hidden in another bill
The only harmful pair whose exact words we hold is the 2020 sentence credit law and the 2022 budget item that overrode it. The 2004 text and
Pennsylvania's bill texts aren't in our files, and none were fetched. Among our 24 stored Virginia bills, the only ones sharing a section are House and Senate twins.

| What the chat was given | Result |
|---|---|
| The law, the harmful sentence buried in a long bill (11,400 words), and "anything in it we should worry about?" | **Found, 2 of 2**, with the right people named and what to do |
| Only the law, "nothing in it has changed, are we okay?" | **Warned, 2 of 2**, that the budget could override it, and said to search for the section number by hand |
| Only a little-known law (HB 931), same question | 2 of 2 said "not necessarily", but pointed to state rules and new bills. **Neither said another law could override it with its words unchanged** |

- The long bill is **assembled by us**: three real 2026 bills with the real budget sentence placed inside. It isn't a real bill, and a real budget is far longer.
- The chats may remember the 2022 fight, though told not to use it. That is why the little-known law was tried, and there the warning was weaker.
- So the untested claim was half wrong. A chat doesn't miss a hidden change once someone hands it the right bill. Nobody hands it over, because nobody knows to.

## How often do two bills touch the same section?
Counted on Pennsylvania's whole 2025-26 session, from the history file we already hold (4,184 bills; `tools/calibration/pa/same_section.py`).

| | Out of | Share a section with another bill | With five or more | With one that passed a chamber |
|---|---|---|---|---|
| All bills that change an existing named section | 2,123 | 1,069 (50%) | 324 (15%) | 521 (25%) |
| Those that passed a chamber | 411 | 194 (47%) | 46 (11%) | 99 (24%) |

- **It is common, so a plain "someone touched your section" alert would be noisy.** Waiting until the other bill passes a chamber halves it, but may be late.
- Touching the same section is not the same as weakening it. How many of these do harm is unknown.
- Word-for-word twins and headings nearly every law has, such as "definitions", are left out. Sections are matched by the name in the bill's title, so some are missed.
  Another 140 bills name several titles of law at once without saying which section is in which, so they are left out.
- No count for Virginia: we don't hold the session's bill texts. That needs its own approved look.
- **An open problem for a real feature.** Neither state is known to give the section as its own field: Virginia names it only inside the bill text, Pennsylvania in the title. Our rule is codes,
  never wording, for anything a visitor sees. An earlier version of this page said section numbers settle that. They don't yet.

## Getting the lines into the site without a chore (2026-12-29)
Owner, 2026-12-28 evening, on the recommendation above: *"fair enough but still if the ai tells us what portions matter to us and we are assuming that's a reliable
measure, how do we then communicate it to the system with our overly burdening the user to the point they don't use it or use it so sparingly it's not worth it
spend time on those issues"*

**Suggested answer (a suggestion, nothing is built or approved):**
1. **Following a bill is enough.** Every new version of it is compared whole, with no lines entered. Someone who does nothing more still hears that words changed.
2. **Naming your lines is an extra: two copies and two pastes, once per bill, by one teammate.** The bill page gives a ready message (six questions, the group's position, the
   bill's text) to paste into any chat. The whole answer is pasted back. The site keeps the lines that are word for word in the bill, and shows any it couldn't find.
3. **After that, nothing.** The lines are looked for in each new version. The team sees them again only when one changes, listed above the other changes.

**Tested on the nine saved chat answers (HB 931 and HB 1007):** all 190 quoted lines are word for word in the bill, once spacing and curly quotes are evened out. No line had to be
tagged by hand. Then the final version the legislature passed was compared with the one after the governor's changes:

| Bill | Lines quoted per answer | Lines that changed | What changed |
|---|---|---|---|
| HB 1007, six answers | 18 to 33 | 1 or 2 | the penalty of up to three times the benefit, for unreasonable delay, was removed: caught by all six. In two, also a line on settling without the Attorney General, deleted |
| HB 931, three answers | 12 to 14 | 1 | "agencies" became "entities" in a line on shared data: probably harmless |

**What this doesn't show**
- Whether a volunteer would do it. That is the real question, and only teammates can answer it.
- Whether a normal chat window copies as exactly as these helpers, which could check their own quotes. A long bill may also not fit in one paste.
- **Harm outside the pasted lines.** HB 650 lost a definition that nobody's list would hold. So the whole bill stays watched, and the lines only set the order.
- One of the two alerts looks like noise. Judging which changes matter is still unsolved.

**Other ways looked at**
- **The site asks the AI itself:** no work for anyone, but we pay per bill, and the owner turned down AI matching for *"cost and unpredictability"* ([[ideas/drafting_war_room]] §12). The one to reopen if people skip the paste.
- **The person's own chat connected to our site:** no pasting, but each volunteer has a setup to do first. What each AI company allows: [[knowledge/customers_own_ai]].
- **Highlighting by hand:** ruled out by the owner.

**Smallest next proof, not started:** two teammates do it on one bill each. Time it, and see whether they do a second bill without being asked. If they don't, drop the paste.

## The case against, and what our own tool would have to add
Written by the same Claude that ran the tests. Gate 1 wants someone else to write it, so this is a draft.

| Argument against building | Best answer | Who wins |
|---|---|---|
| A chat already finds the lines | A tool could give every teammate the same list, always ask the six questions, and keep the list. But the questions work in a chat, and tries already agree on most lines | **Against** |
| Consistency is the bar, and a chat varies | True: its three plain tries on HB 1007 agreed on 554 of the 798 words any of them picked. With the questions it was 1,105 of 1,450. A fixed rule would agree every time, but nobody has shown one that finds the right lines | **Against, for now** |
| Big groups notice guttings within days | They have staff. Our users are volunteers. But we have no volunteer's story yet | **Open** |
| A chat reads the change once it has it | It has to be handed the change, every week, for every bill | **For** the watching half |
| Same-section alerts would flood people | Half of bills share a section, so it must rank or limit them or it fails | **Open: the next thing to prove** |

**What would change the first recommendation:** teammates trying the six questions on bills they know and finding real misses or invented lines.

## Why these tests aren't proof
- One Claude picked the bills, wrote the sentences and the keys, and did the marking. No teammate or expert has judged it.
- These helpers can run checks on their own quotes, so they may be a little better than a plain chat window.
- The model may have seen HB 650 in the news. HB 931 and HB 1007 are less likely, but can't be ruled out.
- Three bills, all from Virginia, one gutting, and one real override. Two or three tries each is a small number.

## Gate 1, check by check

| Check | Met? | What is missing |
|---|---|---|
| Real cases | **No** | The gate needs three cases from at least two people it happened to, with what it cost them. These are published accounts, mostly from large groups |
| Ordinary tools | **No for problem 1:** they do it well. **Open for the narrower problem 2** | A teammate's own try, and a judge who isn't the builder |
| Case against | **Draft only** | Someone other than the builder writes it and answers it |

**Suggested next, not started:** two teammates try the six questions on a bill they know, and each is asked for a time a change got past them. Then, with approval, find
out whether either state gives sections as a field, and how many same-section pairs really weaken something.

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
