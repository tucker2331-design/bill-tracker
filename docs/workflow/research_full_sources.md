---
tags: [workflow, research, owner-rule]
updated: 2026-12-17
status: active
answers: does a summary count as research
---

# Research means the full source

**Owner rule, 2026-12-17:** "unless u ask permission you should be reading the full version of things when i ask
you to research." Also: "NOT SUMMARIES."

## The rule
1. When the owner asks for research, read the **whole** source: the whole book, the whole paper, the full interview
   transcript. A review, a listicle, an abstract, a "key takeaways" page or a quote collection is a summary.
2. **A fetch agent's report is a summary too.** For research, the full text must come into Claude's own context
   (read in pages, if long). A subagent may find the source, but it cannot read it on Claude's behalf.
3. If the full version can't be had (a paid book, a paywall, or a host the environment blocks), **say so and ask**
   before using a substitute. Options to offer: the owner supplies a copy (as with Few's book, read in full from
   PDF), the host is allowed, or the owner approves a summary for that one source.
4. Mark every note with how it was read: **read in full** or **from summary (owner approved YYYY-MM-DD)**.
   [[design/reading_notes]] already keeps this split.
5. Copyright: never pull a pirated copy of a paid book. "Full version" means a legitimate full text.

## Why
Summaries keep the conclusions and drop the reasoning, and the reasoning is what transfers to a new case.
[[design/reading_notes]] shows the difference: Few read in full gave concrete, page-level fixes; synthesis from
summaries gave slogans.

Linked from [[index]] and enforced in the per-turn hook (`tools/hooks/proposal_gate.py`, the RESEARCH line).
