---
tags: [workflow, efficiency, process]
updated: 2026-12-24
status: active
open_loop: owner has not chosen between Projects and one session per job; the verify skill, REVIEW.md and instruction trim are proposed, not approved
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
