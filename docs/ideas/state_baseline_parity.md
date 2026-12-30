---
tags: [ideas, multi-state, parity, pennsylvania, california, virginia]
updated: 2026-12-19
status: active
open_loop: PA (and CA) at Virginia's baseline — bill documents done 2026-11-19; full Health done 2026-12-15 (#285, #286); PA vote predictions DECIDED 2026-12-20 (owner: build them, top of the shared queue); PA summaries still wait on the owner.
answers: what do Pennsylvania and California still lack compared to Virginia | what is the difference between VA PA and CA
---

# Every state at Virginia's baseline (owner, 2026-11-19)

> *"now work on getting pa to the same baseline as va"*

Virginia is the base ([[ideas/drafting_war_room]] §0: "if it's happening to PA it gets added to VA", and the reverse
holds for the baseline). What Virginia's site has, and where PA and CA stand:

| Virginia has | PA | CA | what it takes |
|---|---|---|---|
| bills, search, timeline, chamber map, calendar, War Room positions + contact log | ✅ | ✅ | — |
| a link to the bill on the state's site | ✅ **2026-11-19:** the bill's own documents from the export: current text, the sponsor's memo (its own title, e.g. HB17 "Mandating Cursive Handwriting"), House/Senate fiscal notes, IFO actuarial notes. 5,267 / 5,269 bills | ❌ pubinfo carries no bill URL; leginfo is bot-challenged and never fetched, so no address is guessed | CA: only if Legislative Counsel publishes a URL field |
| **a member id on every sponsor** (Patron ID, co-patron member_id) + a member directory | ✅ **2026-12-19:** 0% → 99.9% (5,285 / 5,290); co-sponsors 66,055 / 66,153; PA member id, the roster's own key ([[architecture/members]]) | ✅ **2026-12-19:** 0% → 303 / 303; co-authors 174 / 177; Open States person id, the roster's own key | `Legislators` tab in all three states (VA from a daily job) |
| official bill summaries | ❌ PA's bulk feeds carry none; the sponsor's memo title is the nearest plain-language line (now shown) | ❌ pubinfo has none (the analyses in `BILL_ANALYSIS_TBL` are committee staff analyses, not summaries) | **your decision:** write summaries by reading bill text (an AI read; Virginia costed ~$4–8 per 11.6k summaries, [[testing/pa_replication]]), or stay with the memo title |
| vote predictions (member calls) | ❌ model tested: 89.2% vs always-yes 87.5% (2025–26); 97.7% on the most confident two thirds; crossover AUC 0.822 | ❌ 88.2% vs 88.3% (no gain overall); crossover 0.676 ([[testing/ca_replication]]) | **DECIDED 2026-12-20: build it (owner: "queue the individual legislator predictions … at the top of the queue").** The live source is found and tested, not scheduled: [[knowledge/pa_votes_sources]] |
| **bill-fate stats** | ✅ **level 2026-11-19:** clean (filing-day seats) 0.791 / 0.820; with co-sponsors 0.809–0.843 vs Virginia 0.676–0.809 by year ([[testing/pa_replication]] round 3) | tested, weaker: 0.705 / 0.763 (the first committee is not CA's gate) | — |
| full Health (guard jobs, incident log, days clean, breaker) | ✅ **2026-12-15 (#285, #286):** outside checks, its own guard every 6 h, incident ledger + monthly drill, Health page "full"; first live runs green ([[architecture/state_health]]) | ✅ same | ✅ **2026-12-19 (#317):** the publish breaker guards every state's bill tab, Virginia's included ([[architecture/publish_breaker]]); read it back after Virginia's first in-session weeks |
| bill detail link "Bill and history on LIS" | memo/text links instead | — | — |

## The reverse gap: what PA and CA have and Virginia lacks (found 2026-12-19)

The baseline runs both ways ("if you go beyond, update VA").

| PA and CA have | Virginia | what it takes |
|---|---|---|
| **committee rosters** (`Committee_Roster` tab): committee seats on the legislator page, members in the War Room | ✅ **2026-12-19:** the daily `va_legislators.py` writes `Committee_Roster` from the LIS committee API, with roles ([[architecture/roster_and_votes_ingestion]]): 25 standing committees, 466 seats, every bill's committee keyed. The legislator page shows seats; the War Room keeps its vote-model member list (showing both lists is an owner call) | the bulk `CommitteeMembers.csv` was passed over: it has no role column (audit #131) |

## Next, in order
1. ~~**Full Health for PA and CA**~~ — done 2026-12-15 (#285, #286); New York has the same backend, no site yet.
2. Your two decisions: summaries (AI read of bill text vs the memo title) and PA vote predictions (contested votes
   only vs none).
