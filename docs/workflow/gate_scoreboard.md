---
tags: [workflow, process, audit, metrics]
updated: 2026-12-19
status: active
answers: do our own checks catch mistakes
---

# Gate scoreboard — is the self-check actually working?

> Owner, 2026-07-27: *"you know how when you tell me that a reviewer caught something — I want you to keep
> your eye on our rules in the same way to see if your new method helps at all."*

**The rule for this page: I report gate outcomes the way I report a bot reviewer's findings — including the
misses.** A scoreboard I only update when it flatters the tool is worthless. Standard #7 applies to the
process itself: if I can't measure it, I can't claim it works.

## How an entry is scored

| Outcome | Means |
|---|---|
| **CAUGHT** | the gate fired and I fixed the defect *before* the owner saw it |
| **MISSED — no check** | the gate fired, but no check covered this class. A gap in the checklist. |
| **MISSED — not covered** | the gate never ran for this surface. A gap in the *wiring*, worse than above. |
| **MISSED — ran and ignored** | the check existed, fired, and I proceeded anyway. The worst kind. |

**Owner catches count against the gate.** If he found it, the gate didn't.

## Ledger

| Date | Item | Defect | Outcome | Consequence |
|---|---|---|---|---|
| 07-27 | M1 publish | "How he handles bills **like this**" — derived-claim tripwire | **CAUGHT** (check 2) | fixed pre-publish |
| 07-27 | M1 publish | "3 contacts" but only 2 log rows | **CAUGHT** (check 6) | fixed pre-publish |
| 07-27 | M1 publish | accent rail on a card (doctrine rule 5) | **MISSED — no check** | owner caught it → added check 8 (VISUAL) |
| 07-27 | M1 publish | provenance as colour chips; red tone column | **MISSED — no check** | surfaced by the same owner catch |
| 07-27 | Access recommendation | per-seat pricing vs a volunteer user base | **MISSED — no check** | owner caught it → added check 9 (DEPENDENCY) |
| 07-27 | `migrations/0001_init.sql` | no `state` column — VA-only schema (Standard #6) | **MISSED — not covered** | owner's naming question caught it → wired the CODE gate |
| 07-27 | `worker/index.js` | schema gained `state`, queries never updated | **MISSED — not covered** | I caught it, but only while fixing the above |
| 07-28 | M2 shapes | drew ▲●▼ from memory; v4 had settled **★ support · ⊘ oppose · ◇ watching** | **MISSED — ran and ignored** | owner caught it. Check 0 asks "what governs this" — a drawn mockup existed and I recalled instead of opening it |
| 07-28 | Health tab | `Incident_Log` absent; gviz served Sheet1, so ~3,645 meeting times rendered as open incidents | **MISSED — not covered** | owner saw it live. No gate runs on the deployed product |
| 07-28 | `WarRoom.tsx` | markup referenced `.wr-*` classes that did not exist in the stylesheet | **CAUGHT** (browser verification) | found by rendering it, not by reading it |
| 12-19 | Legislator page (#315, #320) | built from the War Room pattern, not the approved v6; sections omitted; rejected box grid back | **MISSED — ran and ignored** | owner caught it live. The demo was read 3× and not followed; no check compared page with design → [[workflow/approved_designs]] (design-match CI + merge hook) |
| 12-19 | v6 port | demo's `body` font collapsed onto `:root` → text 9 px narrower | **CAUGHT** (design-match) | the new check, on its first real run |
| 12-19 | v6 port | site `letter-spacing` leaking into the page; a 2023–24 bill opening today's bill of the same number | **CAUGHT** (design-match; behaviour run) | fixed before any push |
| 07-28 | `worker/index.js` | **read routes unauthenticated** — org positions and contact history readable by anyone with the URL | **MISSED — no check** | CodeRabbit. "Auth" got filed under "writes" by a section comment and the read paths never came up |
| 07-28 | `worker/test_auth.mjs` | 12 tests, all proving REJECTION — a verifier returning null always would have passed every one | **MISSED — no check** | CodeRabbit, labelled *Trivial*. The most useful note of the set |
| 07-28 | `.claude/settings.json` | gate commands ended `2>/dev/null \|\| true` — a broken gate silently did not run | **MISSED — no check** | CodeRabbit. Silent fallback inside the tool built to catch silent fallbacks |
| 07-27 | `worker/auth.js` | `authenticatedEmail` had to go sync→async; a missed `await` returns a Promise, which is TRUTHY, authenticating everyone | **CAUGHT** (code gate, PROPAGATION) | gate fired on the Write, I grepped call sites first and awaited it |

**Standing at 2026-07-28 (end of session):** 4 caught by the gate · 7 missed with the gate running · 3 never
covered. **The bots caught 3 of those 7, including the only security hole.**

**What the bot round says that the gate cannot.** Checks 0–9 test a proposal against *rules we already
wrote down*. None of them ask "what did you not think of" — and all three bot findings were exactly that:
an unauthenticated read path, a test suite with no positive case, and a swallowed failure in the gate's own
wiring. **A checklist cannot find an omission it does not enumerate.** That is the structural argument for
keeping reviewers in the loop rather than treating the gate as sufficient, and it is why the two
mechanisms are not redundant.

**The M2 shapes miss is the worst kind so far — "ran and ignored".** The gate fired, check 0 asked *what
governs this and have I read it*, a prior mockup had settled the vocabulary, and I drew from memory anyway.
That is not a gap in the checklist; it is me treating the checklist as a formality. **Recording it as the
distinct category it is, because a scoreboard that blurs "no check existed" into "I skipped the check" would
hide the only failure mode the gate cannot fix by growing.**

**The Health-tab miss names a surface still uncovered: the DEPLOYED PRODUCT.** Gates run on my writes and my
publishes. Nothing looks at what is actually live, so a defect that shipped before the gates existed sat
there until the owner opened the page. A rendering check would have caught it in seconds — which is also how
the `.wr-*` missing-CSS bug was caught, and that one is the first catch credited to *running the thing*
rather than reading it.

**First catch by the new CODE gate, and it was the exact class it was added for.** Making auth verification
async changed `authenticatedEmail` from sync to async. A forgotten `await` returns a Promise — which is
**truthy** — so `if (!email) return 401` would never fire and every request would authenticate. The gate's
PROPAGATION line fired on the Write, I grepped the call sites before editing, and the one site was awaited.
That is the same failure shape as the `state`-column miss, caught this time instead of shipped.

## What the ledger says, read honestly

**The two "not covered" rows are the damning ones.** The gate ran on `Artifact` and `UserPromptSubmit` only —
so while I was writing *code*, there was no gate at all. It was enforcement aimed at the surface where the
errors used to be, not where they had moved to. **Fixed 2026-07-27:** `PreToolUse` now also matches
`Write|Edit|NotebookEdit` with a code-specific gate (propagation, Standard #6, fail-closed, measure).

**The three "no check" rows share a shape, and it is the reason check 0 exists.** Each time, an authority
governed the decision — design doctrine, a vendor's pricing page — and I did not open it. Adding a specific
check per incident is reactive and always one behind. **Check 0 is the general form:** *what governs this,
and have I read it?* Checks 1–9 are just its most common answers.

**The honest limit.** The Access catch came from judgement about the owner's *business* — that per-seat
pricing is wrong for a volunteer user base — and no checklist produces that. Some catches will always be
his. The gate's job is to stop me shipping things that contradict rules **we have already written down**,
which is a smaller claim than "prevents all errors" and is the only one I can support.

## Review cadence
Append an entry at the moment of each outcome, not in a retrospective sweep — a ledger reconstructed later
is a story, not a measurement. Re-read the standing line whenever it grows by five entries and ask whether
the misses still cluster the way they do now.
