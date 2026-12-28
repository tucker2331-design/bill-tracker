---
tags: [workflow, process, research, redlines]
updated: 2026-12-28
status: active
open_loop: six stages agreed; the tests at each gate wait for the owner; both stage 1 steps are done and gate 1 is not passed ([[testing/redlines_stage1]])
answers: what are our R&D stages | what must each stage prove | what stage is redlines at | what stage is the drafting room at | how do we test before moving a stage | who tests our work | how does Apple test its software | how do the best companies run R&D | how does Apple do R&D | what is the next step on redlines
---

# R&D stages: how the best companies do it, and what fits us

**The number of stages is settled; the tests are proposed.** Owner, 2026-12-28: *"6 stages are good but i think non quality stuff could slip
past it make it more robust like apple i think has stages of internal testing and stuff like that yk not just is it good or bad."* The
tests below answer that and wait for the owner's yes. The first request is in [[workflow/rnd_lane]].

## The six stages
| Stage | What it has to prove |
|---|---|
| 1. The problem | People really have it, and today's way of coping is poor |
| 2. The idea on paper | It works by hand, and works the same for someone else |
| 3. The hardest part | The piece most likely to fail can be done, even when someone tries to break it |
| 4. A rough working version | It holds together, and we rely on it ourselves |
| 5. A trial | It helps people who aren't us, without our help |
| 6. Live and watched | It stays right by itself |

## Rules for every test
1. **Every check has to pass. No averaging.** One fail and the stage isn't passed, however good the rest is. "We couldn't test it" is a fail too.
2. **Whoever made it doesn't judge it.** Four testers are available: **the computer**, for anything that can be counted; **a fresh Claude** that
   didn't build it and gets only the instructions; **a teammate**; and **the owner**, for the look and the yes. A fresh Claude shares the maker's
   blind spots, so it never replaces a person where the question is what matters or what is clear.
3. **Checks are written before the work starts.** Changing one later needs the owner.
4. **Someone tries to break it at every stage,** not only to use it as intended.
5. **Every miss becomes a permanent check** and is run again at each later stage. If the method changes, the earlier checks are run again.
6. **Problems have three sizes.** *Stops everything:* it says something false, misses a change, loses work, or stays silent when it doesn't
   know. *Fix before the next stage:* someone gets stuck or misreads it. *Write down:* anything smaller. Nothing of the first two sizes crosses a gate, and
   from stage 5 only those get fixed, because each late change can break something.
7. **Each stage ends in one short pass card:** every check, pass or fail, who tested, and a link to the evidence. The owner says yes to moving on.
8. **The checklist stays short.** A new check is added only because something really went wrong.

These are for R&D items. A small fix keeps the normal route.

## The gates
The counts (three cases, five bills, four weeks) are our judgement for a very small team, not taken from a source.

### Gate 1: is the problem real?
| Check | Who | Passes when | Sent back or dropped when |
|---|---|---|---|
| Real cases | A teammate collects them | Three things that really happened, to at least two people, each with what it cost them | We only have opinions, or "I would use that" |
| Ordinary tools | A fresh Claude, then a teammate | With a chat window, a shared document and search, the job is still slow or goes wrong, and we can point to where | Ordinary tools do it well: drop it |
| Case against | A fresh Claude | The best argument for not building it is written down and answered | We can't answer it |

### Gate 2: does the idea work on paper?
| Check | Who | Passes when | Sent back when |
|---|---|---|---|
| By hand | The maker | Written steps get from a real bill to the answer | A step says "use judgement" and can't say how |
| Same answer twice | Two people working apart, one new to the subject | Both reach the same main answer, on two bills | They differ and the steps can't be made clearer |
| Worst case | Someone other than the maker picks the bill | It works, or says plainly that it can't do this kind | It gives a confident wrong answer |
| House rules | A fresh Claude | No guessing, no word lists, no upkeep, a cost we can carry, and a stated answer for other states | It breaks one |

### Gate 3: can the hardest part be done?
| Check | Who | Passes when | Sent back when |
|---|---|---|---|
| New bills | The computer | Works on five bills not used to design it: a short one, a very long one, a brand new law, one rewritten completely, one that never changed | A miss we can't explain |
| Planted traps | Someone else hides changes in copies, marked as made up | Every trap is found | Any trap is missed |
| Nothing lost | The computer | The answer can be checked against the source and adds up exactly | It doesn't add up |
| Missing pieces | The computer | With a page missing or garbled, it says "unknown" | It carries on as if all were well |

Failing twice for the same reason, with nothing new learned, drops the item or sends it back to paper.

### Gate 4: do we rely on it ourselves?
| Check | Who | Passes when | Sent back when |
|---|---|---|---|
| Daily use | The owner and a teammate | Four weeks on real bills beside the old way, and we stop needing the old way | We drift back to the old way |
| Every old miss | The computer | All earlier failures and traps run by themselves, and all pass | Any fails |
| Break session | Two or more people, one hour | No "stops everything" problem is left | One is found: fix it, then hold a new session |
| Bad day | The computer | The source is down, late or cut short, and it says so and keeps the last good data | It fails quietly |
| Look and words | The owner | The demo is approved, on desktop and phone | Not approved |

### Gate 5: does it help people who aren't us?
| Check | Who | Passes when | Sent back when |
|---|---|---|---|
| First use, watched in silence | Three to five volunteers, one at a time | Each finishes a real task without help and can say what the screen told them | Two get stuck in the same place |
| On their own | The same volunteers | Four weeks on live bills, and they come back without being reminded | They stop, or need us beside them |
| What it didn't say | A teammate reads a few bills it was quiet about | Nothing important was missed | Something was |
| Off switch | The computer | We can turn it off, and no saved work is lost | We can't |

### Gate 6: does it stay right by itself?
| Check | Who | Passes when | Sent back when |
|---|---|---|---|
| Small first | The computer | One state and a few teams for two weeks, then everyone | A "stops everything" problem: switch it off, back to 4 |
| Daily check | The computer | The same tests run on the live site and problems reach us | A user finds a problem before we do |
| Outside check | A teammate, each month in session | A few answers are compared with the state's own page | An answer is wrong |
| One full session | The owner | The misses are counted and read before it goes to the next state | Misses we can't count |

**A thing is only as far along as its least ready part,** and going back a stage is normal.

**Numbers.** Gates 1 to 3 are yes or no, so there is no percentage to choose. A pass mark belongs at gates 4 and 5, once there is something to measure.

**Why six and not eight:** there is no agreed number. NASA has nine levels, the machine-learning version ten, X three steps, Basecamp three modes. Six
is the fewest that keep "does the idea work", "can the hard part be done" and "does it help someone else" as separate questions.

## Where things are, against these gates
| Thing | Gate 1 | Gate 2 | Gate 3 | Stage |
|---|---|---|---|---|
| Redlines, finding the language that matters | Not passed: the owner named it clearly, but no real cases are written down and ordinary tools weren't tried | Not tried | Not tried | **1** |
| Redlines, seeing that wording changed | Same gap | Partly: software compares two texts ([[architecture/text_similarity]]); one bill read by eye | None of the four checks run | **1**, with work done ahead |
| Redlines, a change elsewhere guts an untouched line | Same gap | No method yet | Not tried | **1** |
| Drafting room | Not passed: "where do people still lose time?" is the open question ([[ideas/drafting_war_room]] §13) | Demos exist, but a demo isn't a proof | Not tried | **1** |

**This moves redlines back from 2 to 1.** The idea didn't get worse; the gate got stricter. It is still ahead of the drafting room: its problem is
stated exactly and one piece already works. Two checks stand between it and stage 2: three real cases, and an honest try with ordinary tools.

**A strong test is ready for "seeing that wording changed".** Take the old version, apply every change the tool listed, and it must rebuild the new
version word for word. That proves nothing was missed without anyone writing an answer key. It says nothing about which changes matter.

## What we checked on real bills
From the 202 stored versions of 24 Virginia 2026 bills (`.va_text_corpus/20261/`). Nothing was downloaded. These 24 were not picked
at random, and about half are the House and Senate twins of the others, so the numbers describe these bills only.

- **Virginia already marks what a bill changes.** New words are tagged as new and removed words as struck, in the state's own
  file. Across the 24 bills as introduced, 9,014 of 54,434 words (17%) were marked. The two longest: 357 of 10,108 (4%).
- **It is a clue for problem 1, not an answer.** It narrows the reading but doesn't say which marked words matter. It barely helps
  on a bill that writes a brand new law (HB153: 92% marked), and it can't show an unmarked line the group depends on. In a later
  version the marks compare with current law, not with the version before. Other states: not checked.
- **For problem 2, one bill by eye (HB1233, first and last version):** a plain comparison listed the changes in wording, such as $100
  becoming $500 and a much longer list of offences. It mixed them with noise such as punctuation. It doesn't say which change matters. That is one example, not a test.

## What outside research says about the hard part
- **AI is not there either.** On European laws the best systems scored 92 out of 100 at naming the kind of change when handed the matching
  passages, and 60 when they had to find them too (RegTrack, 2026; the score counts rare kinds of change as much as common ones). On finding contradictions between laws, the best scored 30 out
  of 100 (LegDiff, 2026, Russian law).
- **Plain comparison is strong at seeing change and weak at judging it.** It agreed well with human coders on EU texts and caught
  changes they missed (DocuToads, 2016). But one added "not" is a tiny edit and a huge change.
- One search each found no ready-made method for tracing a changed definition through a bill, or for picking out what matters. That is not
  proof none exists.

**What "perfect" can honestly mean for problem 2:** show every change to a line, and to everything that line relies on, and say what was
not checked. That can be complete. A promise that "this bill was not gutted" is a judgement and can't be.

## The next small step on each (both done 2026-12-28)
**Results: [[testing/redlines_stage1]].** An ordinary AI chat found nearly every core line on three bills, and spotted a gutting when handed both
versions. Six fixed questions fixed its one repeated miss. The recommendation, for the owner to decide:
don't build a tool for problem 1, and narrow problem 2 to watching for changes, in the bill and in other bills touching the same section. Gate 1 is not passed. The plan as written follows.

Corrected 2026-12-28: the first version proposed stage 2 work. Redlines is at stage 1, so gate 1's own proof comes first.

**Problem 1, finding the language: try the ordinary tools.** Take one bill the team knows well. A fresh Claude, told only what the group cares about in
one plain sentence, is asked three separate times which lines matter, the way a newcomer would ask any chat tool. Someone who knows the bill then says what it
got right, missed or made up.
- *Teaches:* whether a chat tool already does this job, and whether it gives the same answer each time.
- *Stop:* all three answers agree and catch what matters. Then repeat on two more bills, and if it holds, drop problem 1.

**Problem 2, noticing the gutting: write down one real case.** Take one bill where wording the team cared about was weakened. Record what
happened, when someone noticed and what it cost. Then read its versions in order, by hand, and list each way it lost strength: the line itself, or something it
relies on (a definition, an exception, a cited section, an amount, a date, a penalty).
- *Teaches:* whether this really hurts people, and what "everything a line relies on" includes.
- *Stop:* nobody can name a case, or it was noticed in time without trouble. Then the problem may not be worth solving.

**No longer needed from the owner** (2026-12-28: *"i don't need to give u examples of a bill getting gutted you can find that"*)**:** one to three bills where wording the team cared about was changed or weakened, and a sentence on what happened. The same bill can serve
both steps. The gate still needs three cases from at least two people, so a teammate is asked later. If a bill isn't one of the 24 we hold, its
versions are read from the state's public pages within the usual limit. The team's picks and positions are strategy and stay out of this public repo.

**Kept for gate 2:** two people working apart, one who knows the bill and one who doesn't, read only the words the state marked, answer the same plain questions (who
does this cover, what must they do, how much, by when, what if they don't, who is excused) and pick the lines that must survive. The questions
ask what words do, not what a group should care about: the owner ruled out built-in pillars.

None of these has a score, a pass mark or a bulk download. One bill can't prove a method.

## What the companies do, and what we took
| Source | What it says | What we took |
|---|---|---|
| Basecamp, *Shape Up* | New products start in "R&D mode": senior people only, building to learn. "The aim is to spike, not to ship." Fixed time, no automatic extension. Compare with what customers do now | Stage 1's baseline; small fixed steps |
| X (Alphabet) | Weeks and a few thousand dollars on the biggest risk, then months on the hardest part, then about a year in which about half are expected to be killed. Kill signals agreed at the start | Gate 3; every gate can send work back |
| Google, research and engineering papers | Research and product in one small team, on real data, in short measurable steps | Real bills from stage 2 |
| Amazon | Write the announcement and the questions people will ask before building | Stage 2 on paper |
| NASA levels, and the machine-learning version | Each level has its proof. A system is as ready as its least ready part. Going back is expected | The "least ready part" rule |
| Xerox (Star, 1981) | Studied how people do the job first; two years of design before product code; prototypes thrown away | Stage 1 before screens |

**Apple.** We found no official Apple list of stages, so any "Apple has N stages" is hearsay.
- *First-hand, Apple's own talks to developers:* "Make fake apps, show people and learn from their feedback", over and over. Before each one ask what needs
  to be more real.
- *First-hand, Apple's research group (1998):* start from users; complexity kills; a research idea reaches a product most easily as one
  key idea.
- *First-hand, a former engineer (Ken Kocienda):* work moved by demos, not design documents.

## How strong companies test, and what we took
**Apple does have stages of internal testing.** The owner was right. The detail comes from one former engineer, David Shayer (18 years there), writing in
2019 and 2020, so it may have changed.
- *His account:* a new build every night, and engineers install it on their own devices each morning. Every few weeks a steady build becomes a candidate, gets extra
  testing, and only then goes to outside testers. It moves through alpha, beta and a final version.
- *His account:* problems are ranked 1 to 5. A crash or lost data must be fixed. The bar tightens as release nears, until only the worst problems on an
  approved list may be touched.
- *His account, the warning:* it still let bad releases out. Their automatic reports caught crashes but not things that quietly didn't work, old problems
  were waved through, teams hid that they were late, and the yearly date won. Hence our rules on silence, old misses and no fixed ship date.
- *Published by the Safari engine team (WebKit, started by Apple):* any change that slows it down is removed or fixed at once. "We don't care" why.
- *Published by Apple (2024, on its AI):* trained staff graded email and message summaries on five separate points, and **one "poor" made the whole answer
  poor**. Volunteers inside and outside Apple tried to make it misbehave, and what they found could affect the decision to ship.
- *Hearsay:* press reports that Apple changed its testing after 2019. The articles were not read.

| Source | What it does | What we took |
|---|---|---|
| Google, testing chapters | Tests by the author show it works "as implemented", not "as intended". Staff use features first. Groups meet to try to break a product. New goes to a few users before all | Rules 2 and 4; break session; small first |
| Google, launch checklist | A separate team signs launches off. Each question must earn its place, ideally from a past disaster. Low-risk launches get a very short list. Teams dodge a heavy process | Rule 8; R&D items only |
| SQLite, a very widely used database | A bug isn't fixed until a test would catch it again. It practises power cuts, full disks and damaged files. About 200 release checks are run by a person who keeps asking "Is this really right?" | Rule 5; bad day; missing pieces; a person reads the results |

## What was read
- **In full:** *Shape Up*, all 15 chapters; Google "Hybrid Approach to Research" (2012); "Software Engineering at Google" (2017); X "Operating
  Manual" (2016); Amazon "Working Backwards" (2006); NASA's readiness page; Goldman of Xerox (1975); four Apple talks (WWDC 2014 #223, 2016
  #805, 2017 #818, 2018 #801); Apple's "Authoring Tools Thread" (1998); "Technology Readiness Levels for ML Systems" (all but its references).
- **In full, on testing (second round):** Google's book, "Larger Testing", "Continuous Integration" and its code review guide; its launch chapter and checklist;
  SQLite "How SQLite Is Tested"; WebKit's performance page; Shayer's 2019 article.
- **In part, on testing:** Shayer's 2020 article (all but its opening tips); Apple's 2024 AI paper (the parts on grading people's results and on misuse).
- **In part:** the Xerox Star paper; a RAND paper (1956); RegTrack, LegDiff and DocuToads (main text, not appendices);
  *Make Something Wonderful* (searched, not read); Kocienda's interview (the page is itself an excerpt).
- **Not obtained:** Harvard Business Review, "How Apple Is Organized for Innovation" (their site was down all day); Kocienda's *Creative
  Selection*; Bryar and Carr's *Working Backwards* (paid books). A former Apple tester's site (techreflect.net) was allowed but wouldn't load. The Apple part is the thinnest for this reason.
- **Links:** basecamp.com/shapeup · norvig.com · arxiv.org/abs/1702.01715, arxiv.org/abs/2101.03989, arxiv.org/abs/1608.06459 · x.company · allthingsdistributed.com ·
  nasa.gov · developer.apple.com/videos · aclanthology.org (RegTrack, LegDiff) ·
  abseil.io/resources/swe-book · sre.google/sre-book · sqlite.org/testing.html · webkit.org/performance · tidbits.com (Shayer, 2019-10-21 and 2020-06-17) ·
  arxiv.org/abs/2407.21075 (Apple).

Related: [[workflow/rnd_lane]], [[ideas/drafting_war_room]], [[architecture/text_similarity]].
