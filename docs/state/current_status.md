---
tags: [state, live]
updated: 2026-12-30
status: active
answers: what are we working on now | what is waiting on the owner | what is next
---

# Current Status

The one page every job starts from. Keep it to one page: finishing work moves its line, and history goes to [[log]].
Everyday commands: [[workflow/how_do_i]]. Every idea, built or not, is in [[ideas/idea_list]]. The long version of this page up to 2026-12-24:
[[state/status_archive_2026H2]].

## Where things stand
- **Live sites:** Virginia (https://bill-tracker.tucker2331.workers.dev), Pennsylvania, California. New York collects data
  but has no site. Order: finish Virginia, then bring each state level with it ([[ideas/product_identity]]).
- **Virginia calendar:** 0 known errors against LIS since 2026-06-06. The 2027 session convenes **2027-01-13**.
- **Sheets:** VA·Live `1PQD…JGKM` · VA·Archive `1AA-d…QeA` · VA·Ops `1X7wa4b…`.

## NOW (at most 3)
- **How we work:** the Claude project "Bill Tracker" took over on 2026-12-28, one thread per job. The `job` skill loads
  there, and the filing lock works there through a plugin on the owner's account. Left: switch on the merge lock, which only reports so far ([[workflow/merge_lock]]); compare usage after a few jobs ([[workflow/project_setup]], [[workflow/how_we_work_audit]]).
- **Redlines:** early R&D. The 60-bill test is **called off** (owner): don't run it. Two halves: finding the language to protect without expert knowledge, and noticing
  a change that guts it. No screens yet. Stage 1 of 6, not passed: a normal AI chat already does the first half well ([[testing/redlines_stage1]], [[knowledge/customers_own_ai]], [[workflow/rnd_stages]], [[ideas/drafting_war_room]] §12).
- **Pennsylvania member vote calls:** built and tested, no schedule, nothing on the site ([[testing/pa_member_calls]]). Approved 2026-12-29 once it meets the standards. Open: the 2027 committees being named, and how far the vote source runs behind in session ([[knowledge/pa_votes_sources]])

## Going live before the sessions open
Approved by the owner 2026-12-29, each only once it covers up no real problem (*"yk my expectations and standards apply them and get it done"*). One at a time, a full clean day of runs with Health read between them, and a review of the exact final version.

| Order | What | Earliest | Latest | Where |
|---|---|---|---|---|
| 1 | Virginia's calendar keeps its bill actions | Dec 31 | Jan 8 | PR 428, [[state/open_anti_patterns]] #22 |
| 2 | Virginia's committees read from the state's action codes | Jan 2 | Jan 8 | [[state/open_anti_patterns]] #23 |
| 3 | Virginia's House committee agendas, read as empty today | Jan 7 | Jan 10 | the bug hunt |
| 4 | Virginia's Members lists for 2027 bills | once the forecast scores settle; first free clean day, even after opening week (coordinator, Dec 30) | none | PR 421, [[ideas/war_room_scoping]] |
| 5 | Pennsylvania's Members lists | once its 2027 committees are named | none | PR 421, [[ideas/state_baseline_parity]] |
| Dec 31, after 1 | A failed refresh no longer shows on the pages; old stars and links open the bill they were made for (project files `no-broken-pages/`) | after PR 437 and 428, a bot review, and the owner's yes to a few words | Jan 5 | the bug hunt releases it |

A new session replaces the old one only after the old one is saved and checked, in every state ([[architecture/session_archive]]).
Already live: Pennsylvania's alarm fixes (PRs 411 and 424), the forecast record and co-sponsor lists (PRs 416 and 417), the legislator page fixes (PR 418).
**Order and how to undo each:** [[state/release_order_2027]]. **Dates:** Pennsylvania opens Jan 5, New York Jan 6, Virginia **Jan 13**. What to look at on each day: [[knowledge/session_rollover_2026_27]]. A job is red: [[architecture/scheduled_jobs]].

## NEXT: waiting on the owner
| Decision or step | Needed by | Where |
|---|---|---|
| Redlines: build no tool for finding the language (six questions in any AI chat do it), and narrow the other half to watching for changes? Recommended yes | none | [[testing/redlines_stage1]] |
| R&D: yes or changes to the tests at each of the six stages | none | [[workflow/rnd_stages]] |
| Health: a line per state for the daily check that opens every page (it tells Slack already)? | none | [[testing/page_check]] |
| Health: one line per state for problems the jobs count and nobody sees? | none | [[state/open_anti_patterns]] #27 |
| Health: how to show a Pennsylvania committee list its own feed has not filled yet | none | [[architecture/state_health]] |
| Two demos to say yes or no to: [next-stop forecasts on the War Room bill page](https://claude.ai/artifact/M47gbFCAtNkXpHuPUt7qbr) (Virginia); [how a legislator voted on our bills](https://claude.ai/artifact/D9pBzSuXv5jRWLwPkuxcAo) | none | [[testing/next_party_vote]], [[ideas/legislator_portfolio]] §8 |
| An alarm when a serving member has no party on record (the general fix behind the missing Guzman votes is built) | Jan 13 | [[state/open_anti_patterns]] #26 |
| Forecasts: may AI read each bill's summary to improve them? It gave the largest gain on hard votes, but reads text, which our rules keep off the site | none | [[testing/first_vote]] |
| Transcripts: go on with "Watch this bill" (House video, opens at your bill)? | none | [[testing/committee_transcripts]] |
| Data jobs and research scripts name this repository when they contact outside sites: keep, or use a plain name? | none | [[knowledge/pa_bill_history_xml]] |
| Set `OWNER_EMAILS` on each site: until then nobody can approve a request or make an invite link | next new teammate | [[ideas/state_admin_role]] |
| **Virginia calendar would show no bill actions from January 13:** let it use the actions the bill job already has, and ring when floor days have none? Same-day speed is a second question | Jan 13 | [[state/open_anti_patterns]] #22 |
| Pennsylvania's 2027 votes on member pages need the new Open States file link (goes in `legislators/pa_job.py`). Until then the pages show no 2027 votes; nothing breaks | after Jan 5, once Open States lists the session | [[knowledge/session_rollover_2026_27]] |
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
0. Virginia's Members lists: approved 2026-12-29 on condition they meet the standards. Go live after the calendar and committee-code changes, by January 13 ([[architecture/war_room_lists]], [[state/release_order_2027]]).
1. Legislator page: how a member voted on bills the team supports or opposes. Demo made, waiting for the owner ([[ideas/legislator_portfolio]] §8).
2. Content checks on each source once sessions run ([[architecture/state_source_register]]).
3. File renames, phase 2 ([[ideas/naming_standardization]]).
4. Pennsylvania's January rollover (needs the owner's session link, above), then the New York site.
5. When the 2027 session runs: score the frozen forecasts (the newest is `session_memory_2027.py`), and look at the first record of 2027 bills ([[testing/forecast_log]], [[testing/first_vote]], [[testing/continuance]],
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
- **Process:** [[workflow/persistent_memory]] · [[workflow/deploy_cloudflare_pages]] · [[workflow/how_we_work_audit]] · [[workflow/reviewer_strategy]] · [[workflow/rnd_lane]] · [[workflow/rnd_stages]]

## RECENTLY LANDED (newest first, at most 5; detail in [[log]])
- **2026-12-29:** the "is the live site up to date?" check can't miss a change any more ([[architecture/site_probe]]), every job that runs by itself is explained on one page ([[architecture/scheduled_jobs]]), and the July audits are closed.
- **2026-12-28:** one bug log for every state with trends ([[failures/bug_trends]]), and the list of shared and tuned parts ([[architecture/shared_and_tuned]]). Every alarm is now broken and repaired in a test.
- **2026-12-27:** every Health tab is read four times a day and new problems get fixed by one routine: the `health` skill ([[architecture/state_health]]). Look at the first days of runs.
- **2026-12-26:** tabs left open for days recover by themselves; large sheets sent compressed ([[failures/assumptions_audit]]
  #211, #212)
- **2026-12-26:** every open Health alarm on the three sites traced and fixed at the cause
  ([[failures/assumptions_audit]] #204-#208). Read them again in the first week after Jan 13.
