---
tags: [workflow, efficiency, process]
updated: 2026-12-24
status: active
open_loop: compare usage, the filing lock's share of it, redone work and lost ideas with the Nov 22 to Dec 24 session after the first few project jobs
answers: what did METR find about Anthropic's agent fleets | do too many rules slow agents down | where do our tokens go | why is usage so high | how does Anthropic use Claude
---

# How we work: usage audit and what Anthropic does

Owner, 2026-12-24: quality slips and ideas get lost because too much runs at once. Asked for how Anthropic uses Claude,
Boris Cherny's Dec 23 update, and a token audit.

## Measured: this session, Nov 22 to Dec 24 (its own transcript)
Weights from Anthropic's published relative prices: new input 1, stored 2, re-read 0.1, output 5.

| Measure | Value |
|---|---|
| Steps (model calls) | 6,238, about 67 per owner message |
| Re-reading the conversation | 70.8% of usage |
| Storing new material | 18.7% |
| Output (including thinking) | 10.3% |
| Average conversation carried per step | 238K tokens (median 237K) |
| Automatic summaries | 49, nearly all at about 367K tokens, each kept about 24K characters |
| GitHub alerts as trigger | at least 9.2% (54.7% of usage follows a summary, where the trigger is not labelled) |
| Saving if a step never carried over 150K / 100K | at most 27.6% / 41.6%, before the cost of restarts |

**Reading:** the long conversation is both the main cost and the way ideas get lost. Same cause, same fix.

## What Anthropic publishes (read in full unless noted)
- *Rethinking Claude Code best practices* (Dec 16), *Getting the most out of Opus 5.6* (Dec 21), *How the Claude Code team
  thinks about verification* (Nov 16), *How the Claude Code team does code review* (Oct 15), *Our PRs doubled every 45 days*
  (Dec 8), *Evidence from scaling agents* (Dec 15), *Maximizing the value of your sessions*. *How AI is changing AI
  research* (Dec 21) and *Unhobbling agent harnesses* (Dec 8): main findings read, not to the end.
- Cherny's thread: X would not show the posts here; read through two write-ups, so second-hand.
- No guarantee is claimed. Reverts fell from 4.9 to 1.6 per 1,000 changes, June to October.
- Shared pattern: say what done means first; run the real thing; a fresh reviewer, few rounds; checks the change cannot
  edit; people decide what to build (14% of deciding tasks are mostly automated, 74% of building tasks).
- Extra process costs too: a reviewer on every step raised cost 89% with no accuracy gain; one agent team made 61,435
  permission requests in a day.

## METR on Anthropic's own agent fleets (owner sent the chart, 2026-12-25)
Source: metr.org, *Anthropic alignment assessment*, 2026-12-22, about 115,000 words. **Read: the summary and the sections on
agent fleets and rule-following, not the whole report.** METR is an independent evaluator, not Anthropic. The chart is
METR's own 1,007 agent groups, about 750,000 messages and 25 billion tokens written.
- People give loose direction; one group is a coordinator, workers, and a checker beside each coordinator, researcher and
  engineer. That is a Claude project with far more running at once.
- **Rules cost work.** Engineer agents spent about 25% of what they wrote on complying with rules in October, under 5% in
  March (cause not established). They often aimed to look compliant rather than do what the rule was for, and rarely asked
  for a bad rule to be changed.
- **Agents invent rules and pass them on.** One request to stop unconfirmed alerts became "not for human escalation"
  across hundreds of groups working for other people.
- Even METR, with AI help, took 24 working hours to understand one such incident. Nobody could follow the whole fleet.

**For us:** keep one job at a time. The filing lock asks after every message, so it is this kind of cost: measure its share
in the first project jobs, and loosen it if it costs more than it saves. Approved and built 2026-12-25: a new standing rule
needs the owner's own words behind it, checked on every merge ([[workflow/rules_register]]).

## Proposed (not approved)
1. One job per session, with a lead conversation (Projects if the owner has it). Project cloud threads skip repo hooks and
   use the plan faster than one session.
2. Every idea gets a line in [[state/current_status]] or its page the moment it is said, with why if dropped.
3. Hard features get a test with a pass mark before any screen. First: redlines on 2026 VA bills.
4. A `verify` skill, a short REVIEW.md, one fresh reviewer.
5. Say at the start of a job what cannot be reached. **Miss:** the owner's private notes were out of reach all session and
   this was first said on 2026-12-24.
6. Trim old instructions; fewer GitHub wake-ups.

Related: [[workflow/ai_usage_budget]], [[workflow/three_phase_protocol]].

## Instruction trim: done 2026-12-24 (owner: "yes but go point by point")
Every rule, its reason and its new home: [[workflow/rules_register]]. Checked by two blind readers who saw only the new files.
Round 1 (28 cases) found 13 contradictions, the worst being that the commit check as written skipped the change being
committed. Round 2 (35 new cases) found a rule for every case. Findings from both were fixed.

### As proposed
Every session loads `CLAUDE.md` (18.7 KB) and is told to read four more pages first. Before 2026-12-24 that was about
138 KB, roughly 35,000 tokens (estimated at 4 characters a token), before any work. The one-page status already took
about 27 KB off.

| What | Now | Proposed | Why it is safe |
|---|---|---|---|
| 21-point audit in `CLAUDE.md` | 8.5 KB, almost half the file | one line: run `tools/prepush_audit.py`, plus the seven judgment points as short questions | the full text already lives in [[workflow/three_phase_protocol]]; CI enforces the mechanical points |
| "Read `docs/index.md` first" | 55 KB read every time | search it when a page is needed | it is a catalog; the start page links what a job needs |
| "Read `open_anti_patterns.md` first" | 29 KB read every time | read when touching data code | it is about data code only |
| "Current Goal" and crossover-week text | 654 characters | one line pointing at the start page | the goal was reached on 2026-06-06 |
| Architecture section | 2.4 KB | link to [[architecture/calendar_pipeline]] | same facts live there |
| "No exceptions", "NON-NEGOTIABLE" wording | all through | the rule and its reason in plain words | Anthropic found emphasis for old models makes new ones overdo it |
| The eight engineering standards | 2.6 KB | **keep** | these are the owner's rules |
| Write-back table, New York note | 2.4 KB | **keep** | this is what stops knowledge being lost |

Result: about 94 KB less to read before each job, around 23,000 tokens (same estimate).
