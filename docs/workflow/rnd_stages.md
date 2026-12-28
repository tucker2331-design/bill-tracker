---
tags: [workflow, process, research, redlines]
updated: 2026-12-28
status: active
open_loop: six stages and two next steps proposed; neither starts until the owner says yes
answers: what are our R&D stages | what must each stage prove | what stage is redlines at | what stage is the drafting room at | how do the best companies run R&D | how does Apple do R&D | what is the next step on redlines
---

# R&D stages: how the best companies do it, and what fits us

**Proposed 2026-12-28. The owner decides; nothing here is a rule yet.** The request, in the owner's words, is in [[workflow/rnd_lane]].

## The proposal: six stages
| Stage | What it has to prove | What counts as proof | Stop or go back if |
|---|---|---|---|
| 1. The problem | People really have it, and today's way of coping is poor | One true story, step by step, of someone coping without us | People already cope fine |
| 2. The idea on paper | We have a way to solve it that makes sense | It works by hand on one real bill | By hand, with all the time in the world, it still doesn't work |
| 3. The hardest part | The piece most likely to fail can be done | It works on a few real bills, and we can say where it fails | The hard part fails twice and each try teaches nothing new |
| 4. A rough working version | It holds together from start to finish | We use it ourselves on real bills and prefer it to what we did before | We quietly go back to the old way |
| 5. A trial | It helps people who aren't us | A few volunteers use it on live bills in a session, without our help | They need us beside them, or stop trusting it |
| 6. Live and watched | It stays right by itself | It runs a session, and every miss is seen and counted | It fails without telling anyone |

- **A thing is only as far along as its least ready part.** A good screen on an unproven idea is still an unproven idea.
- **Agree the stop before starting a stage.** It is hard to be honest about it afterwards.
- **Going back a stage is normal,** not a failure.
- **A pass mark belongs at stages 4 and 5,** once there is something to measure. Before that the question is "can it be done, and where does it break?"
- Anything a visitor sees still needs its own demo and yes, as now ([[workflow/approved_designs]]).

**Why six and not eight:** there is no agreed number. NASA has nine levels and the machine-learning version ten, for work passed
between large teams. X describes three steps and Basecamp three modes. A long-time Google engineer writes that it has no
well-defined process for approving or cancelling projects. Six is our judgement: the fewest that keep "does the idea work", "can the hard part be done" and "does it help
someone else" as separate questions.

## Where things are
| Thing | Stage | Why |
|---|---|---|
| Redlines, problem 1: finding the language that matters | **Start of 2** | The problem is clear. No method has been tried, not even by hand |
| Redlines, problem 2: seeing that wording changed | **Start of 3** | Comparing two texts already works ([[architecture/text_similarity]]). Tried by eye on one bill, below |
| Redlines, problem 2: seeing that a change elsewhere guts an untouched line | **2** | Named by the owner as the hard part. No method tried |
| **Redlines overall** | **2** | Set by its least ready parts. Close to the owner's own "2 or 3" |
| Drafting room | **1** | Its demos are further along than its question: "where do people still lose time?" is unanswered ([[ideas/drafting_war_room]] §13) |

So the owner's hunch holds: redlines is ahead of the drafting room, because we know what we want from it.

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

## The next small step on each (not started)
**Problem 1: does the method work without expert knowledge?** Take one bill the team knows. One person who knows it and one who
doesn't each read only the words the state marked, and answer the same plain questions: who does this cover, what must they do, how
much, by when, what if they don't, who is excused. Each picks the lines that must survive. Then compare the two lists.
- *Teaches:* whether a newcomer lands where the expert does, and what the marked words leave out.
- *Stop:* the newcomer misses the main line even with the questions. Then this method is wrong and we try another.
- The questions ask what words do, not what a group should care about: the owner ruled out built-in pillars. The team's picks are strategy
  and stay out of this public repo; only what we learned about the method is filed.

**Problem 2: in what ways does a bill get gutted?** Take one bill that was weakened, from the 24 we hold. Read it version by version, by hand, and
write down each way it lost strength: did the line itself change, or something it relies on (a definition, an exception, a cited section, an
amount, a date, a penalty)?
- *Teaches:* what "everything a line relies on" really includes, which is what any tool would have to watch.
- *Stop:* the damage can't be traced to particular words, even by hand.

Neither has a score, an answer key, a pass mark or a download. One bill can't prove a method; it can show what to try next.

## What the companies do, and what we took
| Source | What it says | What we took |
|---|---|---|
| Basecamp, *Shape Up* | New products start in "R&D mode": senior people only, building to learn. "The aim is to spike, not to ship." Fixed time, no automatic extension. Compare with what customers do now | Stage 1's baseline; small fixed steps |
| X (Alphabet) | Weeks and a few thousand dollars on the biggest risk, then months on the hardest part, then about a year in which about half are expected to be killed. Kill signals agreed at the start | Stage 3; the stop column |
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

## What was read
- **In full:** *Shape Up*, all 15 chapters; Google "Hybrid Approach to Research" (2012); "Software Engineering at Google" (2017); X "Operating
  Manual" (2016); Amazon "Working Backwards" (2006); NASA's readiness page; Goldman of Xerox (1975); four Apple talks (WWDC 2014 #223, 2016
  #805, 2017 #818, 2018 #801); Apple's "Authoring Tools Thread" (1998); "Technology Readiness Levels for ML Systems" (all but its references).
- **In part:** the Xerox Star paper; a RAND paper (1956); RegTrack, LegDiff and DocuToads (main text, not appendices);
  *Make Something Wonderful* (searched, not read); Kocienda's interview (the page is itself an excerpt).
- **Not obtained:** Harvard Business Review, "How Apple Is Organized for Innovation" (their site was down all day); Kocienda's *Creative
  Selection*; Bryar and Carr's *Working Backwards* (paid books). The Apple part is the thinnest for this reason.
- **Links:** basecamp.com/shapeup · norvig.com · arxiv.org 1702.01715, 2101.03989, 1608.06459 · x.company · allthingsdistributed.com ·
  nasa.gov · developer.apple.com/videos · aclanthology.org (RegTrack, LegDiff).

Related: [[workflow/rnd_lane]], [[ideas/drafting_war_room]], [[architecture/text_similarity]].
