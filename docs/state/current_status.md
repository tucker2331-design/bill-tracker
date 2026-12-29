---
tags: [state, live]
updated: 2026-12-28
status: active
answers: what are we working on now | what is waiting on the owner | what is next
---

# Current Status

The one page every job starts from. Keep it to one page: finishing work moves its line, and history goes to [[log]].
Every idea, built or not, is in [[ideas/idea_list]]. The long version of this page up to 2026-12-24:
[[state/status_archive_2026H2]].

## Where things stand
- **Live sites:** Virginia (https://bill-tracker.tucker2331.workers.dev), Pennsylvania, California. New York collects data
  but has no site. Order: finish Virginia, then bring each state level with it ([[ideas/product_identity]]).
- **Virginia calendar:** 0 known errors against LIS since 2026-06-06. The 2027 session convenes **2027-01-13**.
- **Sheets:** VA·Live `1PQD…JGKM` · VA·Archive `1AA-d…QeA` · VA·Ops `1X7wa4b…`.

## NOW (at most 3)
- **How we work:** the Claude project "Bill Tracker" took over on 2026-12-28, one thread per job. The `job` skill loads
  there, and the filing lock works there through a plugin on the owner's account. Left: compare usage after a few jobs ([[workflow/project_setup]], [[workflow/how_we_work_audit]]).
- **Redlines:** early R&D. The 60-bill test is **called off** (owner): don't run it. Two halves: finding the language to protect without expert knowledge, and noticing
  a change that guts it. No screens yet. Stage 1 of 6, not passed: a normal AI chat already does the first half well ([[testing/redlines_stage1]], [[knowledge/customers_own_ai]], [[workflow/rnd_stages]], [[ideas/drafting_war_room]] §12).
- **Pennsylvania member vote calls:** built and tested, no schedule, nothing on the site ([[testing/pa_member_calls]]). Open: the owner's yes, the 2027 committees being named, and how far the vote source runs behind in session ([[knowledge/pa_votes_sources]])

## NEXT: waiting on the owner
| Decision or step | Needed by | Where |
|---|---|---|
| Redlines: build no tool for finding the language (six questions in any AI chat do it), and narrow the other half to watching for changes? Recommended yes | none | [[testing/redlines_stage1]] |
| R&D: yes or changes to the tests at each of the six stages | none | [[workflow/rnd_stages]] |
| Health: fixes for five alarms that could get stuck on (none has yet), one of which could freeze a site on a wrong bill list, or show Pennsylvania's as empty | **Jan 5** | [[state/open_anti_patterns]] #24 |
| Health: one line per state for problems the jobs count and nobody sees? | none | [[state/open_anti_patterns]] #27 |
| Health: settle rows where Virginia's own chamber and committee disagree from the action code Virginia puts on every row (right in all 1,671 rows whose wording can be checked; five bills sit in the wrong committee today; better than the second-file rule; [[testing/va_two_sources]]), with a bill sent on shown in its next committee at once, and how to show a Pennsylvania committee list its own feed has not filled yet | none | [[architecture/state_health]] |
| Two demos to say yes or no to: [next-stop forecasts on the War Room bill page](https://claude.ai/artifact/M47gbFCAtNkXpHuPUt7qbr) (Virginia); [how a legislator voted on our bills](https://claude.ai/artifact/D9pBzSuXv5jRWLwPkuxcAo) | none | [[testing/next_party_vote]], [[ideas/legislator_portfolio]] §8 |
| Unfinished parts of the pages, such as [date] and [name] under "Our history" on every legislator: fixes are ready with pictures, not live. Say yes or no | none | [[ideas/legislator_portfolio]] |
| Before releasing any change that is waiting here: the order, and how to undo each one | Jan 5, then Jan 13 | [[state/release_order_2027]] |
| Virginia's 2027 member lists, blank today: the daily run is built and tested, not switched on (PR 396). Look at the result and say yes or no | Jan 13 | [[architecture/war_room_lists]] |
| Pennsylvania's member lists: right 96.8% on last session's votes, says "yes" or "can't call". Pictures ready. Turn on once the 2027 committees are named? | none | [[testing/pa_member_calls]] |
| An alarm when a serving member has no party on record (the general fix behind the missing Guzman votes is built) | Jan 13 | [[state/open_anti_patterns]] #26 |
| Forecasts: a nightly job that saves each locked 2027 forecast before the vote, seals it and scores it, and keeps Pennsylvania's co-sponsor lists as they change? Built and rehearsed, switched off; shows nothing on a site. Recommended yes | **early January** | [[testing/forecast_log]] |
| Forecasts: may AI read each bill's summary to improve them? It gave the largest gain on hard votes, but reads text, which our rules keep off the site | none | [[testing/first_vote]] |
| Transcripts: go on with "Watch this bill" (House video, opens at your bill)? | none | [[testing/committee_transcripts]] |
| Data jobs and research scripts name this repository when they contact outside sites: keep, or use a plain name? | none | [[knowledge/pa_bill_history_xml]] |
| Set `OWNER_EMAILS` on each site: until then nobody can approve a request or make an invite link | next new teammate | [[ideas/state_admin_role]] |
| **Virginia calendar would show no bill actions from January 13:** let it use the actions the bill job already has, and ring when floor days have none? Same-day speed is a second question | Jan 13 | [[state/open_anti_patterns]] #22 |
| Pennsylvania rollover: the new Open States session link | Jan 5 | [[state/status_archive_2026H2]] |
| Show dead carried-over bills as one folded line? | none | [[ideas/carryover_session_display]] |
| Allow the finished 2027 Virginia session to be read, or member pages lose it when 2028 opens | Nov 2027 | [[state/open_anti_patterns]] #25 |
| Pennsylvania bill summaries: AI reading or memo title | none | [[ideas/state_baseline_parity]] |
| Virginia election results: a usable source | none | [[knowledge/election_results_sources]] |
| Ask Virginia's DLAS about commercial use of LIS | before any revenue | [[knowledge/lis_tos_commercial_use]] |
| Free Open States account for older Virginia sessions | none | [[knowledge/openstates_bulk_va]] |
| **Bring up:** Search and War Room consistency, and "what full bill page" | first quiet talk | [[state/status_archive_2026H2]] |

Smaller owner steps (Slack webhook, sheet access, database updates, deleting a bad archive copy) may already be done; check
before asking: [[state/status_archive_2026H2]].

## READY (approved, in order; anything visible still gets its demo first)
1. Legislator page: how a member voted on bills the team supports or opposes. Demo made, waiting for the owner ([[ideas/legislator_portfolio]] §8).
2. Content checks on each source once sessions run ([[architecture/state_source_register]]).
3. File renames, phase 2 ([[ideas/naming_standardization]]).
4. Pennsylvania's January rollover (needs the owner's session link, above), then the New York site.
5. When the 2027 session runs: score the frozen forecasts ([[testing/first_vote]], [[testing/continuance]],
   [[testing/bill_fate]], [[testing/money_committee]], [[testing/next_party_vote]] and its weekly version) and read the new alarms for false positives ([[architecture/shape_watch]],
   [[architecture/publish_breaker]]).
6. Virginia calendar: the 2027 crossover day is not marked (only 2026's date is typed in, `web/src/states/va.ts`). The date
   should be in the House's "2027 Session schedule" resolution, filed as the session opens ([[ideas/lis_data_inventory]] §3).
7. After the 2027 session: move every job off Python 3.10, which stopped getting fixes in October 2026
   ([[failures/assumptions_audit]] #208).

## Standing limits
- Not approved means not built, except a fix that puts a page back to how it was approved ([[workflow/approved_designs]]).
- Paused by the owner: master site ([[ideas/executive_site]]), CA and NY forecasts, going private
  ([[ideas/going_private]]), the Virginia address rename ([[workflow/va_worker_rename]]), site-wide redesign.

## Every page with unfinished work
The check `tools/open_loops.py` fails a push if one is missing here.
- **Product:** [[ideas/war_room_scoping]] · [[ideas/predictive_lane]] · [[ideas/state_admin_role]] ·
  [[design/ui_standardization_audit]] · [[design/owner_design_voice]] · [[design/object_page_patterns]]
- **Engine:** [[architecture/change_ledger]] · [[architecture/incident_counter]] · [[architecture/multi_state_config]] ·
  [[architecture/roster_and_votes_ingestion]] · [[architecture/site_probe]] · [[architecture/state_health]] ·
  [[architecture/text_similarity]] · [[state/va_build_queue]]
- **Sources:** [[knowledge/ca_pubinfo]] · [[knowledge/pa_bill_history_xml]] · [[knowledge/campaign_finance_ingest]]
- **Research:** [[testing/content_votes]] · [[testing/influence_and_sources]] · [[testing/committee_transcripts]] · [[testing/transcript_prediction]] · [[testing/money_committee]] · [[testing/next_party_vote]] · [[testing/committee_behaviour]] · [[testing/pa_party_position]] ·
  [[testing/pa_predictive_plan]] · [[testing/pa_replication]] · [[testing/room_memory]]
- **Process:** [[workflow/how_we_work_audit]] · [[workflow/reviewer_strategy]] · [[workflow/rnd_lane]] · [[workflow/rnd_stages]]

## RECENTLY LANDED (newest first, at most 5; detail in [[log]])
- **2026-12-28:** one bug log for every state with trends ([[failures/bug_trends]]), and the list of shared and tuned parts ([[architecture/shared_and_tuned]]). Every alarm is now broken and repaired in a test.
- **2026-12-27:** every Health tab is read four times a day and new problems get fixed by one routine: the `health` skill ([[architecture/state_health]]). Look at the first days of runs.
- **2026-12-26:** tabs left open for days recover by themselves; large sheets sent compressed ([[failures/assumptions_audit]]
  #211, #212)
- **2026-12-26:** every open Health alarm on the three sites traced and fixed at the cause
  ([[failures/assumptions_audit]] #204-#208). Read them again in the first week after Jan 13.
- **2026-12-24:** the site check, a one-page status, one idea list, and short instructions with a register of every rule
  ([[workflow/rules_register]]).
