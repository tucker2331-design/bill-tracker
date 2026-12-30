---
tags: [workflow, rules, register]
updated: 2026-12-29
status: active
answers: why does this rule exist | which rules are enforced by a machine | where did an old rule go
---

# Rules register: every rule, what it means, why, and where it lives now

Made for the owner's 2026-12-24 request: "go point by point and decide what i meant by it why it was made and how it will be
implemented in the new version". It is a reference, not something to read before a job. A new or changed rule gets its line here.
The old file is kept whole: [[workflow/claude_md_archive_2026-12-24]].

**Where** says which file a job meets the rule in: **C** = `CLAUDE.md` (every job) · **P** = printed or checked by
`tools/prepush_audit.py` at every commit · **D** = `demo` skill · **V** = `verify` skill. **Enforced by** names a machine, or
"judgment" when nothing but the reader's care holds it. "Meant" is my reading of the rule, not a quote, unless in quotation marks.

## A. The 21 commit checks
| # | Rule | Meant | Why it was made | Where | Enforced by |
|---|---|---|---|---|---|
| 1 | Verb forms | If a word list catches "incorporated" it must catch "incorporates" | A bill action slipped past on a verb ending ([[failures/gemini_review_patterns]]) | P question | judgment, plus a script reminder when a pattern changes |
| 2 | Function order | Don't define something where the rest of the code can't reach it | A helper inside a `try` was unreachable outside it ([[failures/assumptions_audit]] #33) | P question | judgment |
| 3 | Old names in docs | Notes must not describe a version that no longer exists | The first page people read still named an old checklist (PR #46) | P question | judgment |
| 4 | Two identical files | The calendar diagnostic exists twice; keep both the same | Fixes went to the copy nobody was served (#15) | C, P | machine |
| 5 | Matches the design notes | Code and its written structure agree | No single incident recorded; it stops new data paths nobody wrote down | P question | judgment |
| 6 | No silent failure | An error must be seen | Rows vanished and the bug count looked better ([[failures/pr22_post_mortem]]) | C2, P | machine for the known patterns, judgment for the rest |
| 7 | Category lists don't clash | One phrase, one category | No single incident recorded; two lists disagreeing gives two answers | P question | judgment |
| 8 | Imports work from subfolders | Test it where it will really run | The diagnostic crashed when deployed (#39) | P question | judgment |
| 9 | Missing values are visible | "Time TBA" must say why it is missing | Same incident as 6 | C2, P | machine and judgment |
| 10 | No shadowed names | Don't reuse a name so an earlier line breaks | The calendar job crashed on a cold start (#50) | P question | judgment; undefined names by machine |
| 11 | Recovery isn't behind the stuck gate | The thing that un-sticks it must always run | A stop switch blocked the save it needed (#51) | P question | judgment |
| 12 | The fallback isn't the real path | A warning every run is a bug | A dead address was tried first on every run (#52) | P question | judgment |
| 13 | Removing code can wake old errors | Check what the removed part used to set | Found in review of the #52 fix | P question | judgment |
| 14 | Alarm limits still fit | A healthy system must not trip its own alarm | The stop switch tripped for about 16 hours on normal data (#53) | P question | judgment |
| 15 | "Missing" is not zero | A failure value must not look like a real one | Found in review of #53 | P question | judgment |
| 16 | No stranded work | Unfinished work stays on the to-do | An open problem was only written on a side page | C table, P | machine |
| 17 | No undefined names | Catch a crash before it runs | A coding slip looked like an outage; 0 bugs became 66 (#105) | P | machine |
| 18 | No secrets | No key ever enters the repo | GitHub's free scan ends if the repo goes private; the repo is public today | C limits, P | machine |
| 19 | Jobs declare their rights | A job can do only what it says | 25 of 38 jobs leaned on a default setting | P | machine |
| 20 | Job names in plain words | You can tell what a job is from its name | You couldn't tell what "Section 9" meant | C9, P | machine |
| 21 | Every source registered | Write down what we assume about each source | Virginia's history file froze for 4.5 months unseen (#181) | C6, C limits, P | machine |

## B. The eight engineering standards
| Standard | Meant | Why | Where | Enforced by |
|---|---|---|---|---|
| 1 Zero assumptions | Look it up, don't type it in; write down what you assume | Fixed committee lists went wrong (#1, #2) | C1 | 21 by machine, rest judgment |
| 2 Bank-grade | Runs for years; stops rather than publishing bad data; compared with the source | You are one person and can't watch it | C2 | publish stop switch, outside checks, guards |
| 3 Data, not text | Use official codes; users never see a guess | Text matching misfiles actions, and a hidden row costs trust | C3 | judgment, reviewers |
| 4 Errors describe themselves | Category and severity on each | "Something failed" can't be acted on | C4 | judgment, reviewers |
| 5 Live settings | Sessions and committees come from the source | They change every year | C5 | judgment |
| 6 Fifty states | One machine, state differences kept apart: "a big machine we ship them to 50 different states" | Copies per state can't be maintained | C6, D scale | 20 and 21 by machine, rest judgment |
| 7 No vibe coding | Prove it with before and after, with an "out of" | A number with no "out of" rewards hiding rows | C7 | judgment |
| 8 No routine upkeep | The system fixes the predictable and tells you | One small task a week across 50 states is a full-time job | C8 | judgment |

## C. How we work
| Rule | Meant | Why | Where | Enforced by |
|---|---|---|---|---|
| Not approved, not built | Demo first, then exactly that | "stop your pushing something i didnt approve" | C | judgment |
| Approved ships 1:1 | "exactly how we designed it, not close enough" | The legislator page shipped looking different | C, V | `design-match`, required by GitHub before any merge |
| Brief first | Agree on done before starting | Quality slipped with too much at once | C, project instructions | judgment |
| Don't stop | Finish approved work without checking in | "You should never stop working unless told to stop." | C | judgment |
| Stay on the task | No side trips | "stay on task" | C | judgment |
| Ideas are never lost | On the list the same turn | "losing out on ideas bc we move on" | C | judgment |
| Never leave work half done | A new direction doesn't drop the old one | Owner, 2026-07-15 ([[workflow/hardening_is_non_negotiable]]) | C | 16 by machine, rest judgment |
| Say what's out of reach | Tell you before it matters | The personal notes were out of reach for weeks | C, brief | judgment |
| Read the full source | "NOT SUMMARIES" | Summaries drop the reasoning ([[workflow/research_full_sources]]) | C | judgment |
| Helper agents | Few, and only on request | 7 at once cost $10.73 and produced nothing ([[workflow/ai_usage_budget]]) | C | judgment |
| Demo checks 1 to 9 and "what governs this?" | You judge conclusions, not catch errors | Six failures in one session, each against a written rule ([[workflow/proposal_audit]]) | D | judgment; local sessions also get a reminder hook |
| Competing options, justify existence | Think before showing | "There's no reason I should need to call you out on obvious things." | D | judgment |
| Add to the existing page, real page format | Don't redraw what we arranged | Two rounds of wrong-format mockups ([[workflow/design_proposal_protocol]]) | D | judgment |
| Plain names | Say what the thing is | "the naming and identification seems to be a big problem" | C, D | job names by machine, rest judgment |
| Use the site before saying done | Tests passing isn't the site working | Practice taken from Anthropic's own workflow ([[workflow/how_we_work_audit]]) | C, V | judgment |
| Copy, confirm, then change; ask before deleting | A half-finished copy is worse than an error | #97 | C | judgment |
| When unsure, lose nothing | A broken check may slow us, never silence us | [[workflow/reasoning_doctrine]] 3 | C, P (15 and "missing identity") | judgment |
| Never weaken a check | A change can't mark its own homework | Practice taken from Anthropic; `REVIEW.md` 3 | C | reviewers |
| Push and open the PR without asking | One step, not three | Owner, 2026-04-16 ([[workflow/push_and_pr]]) | C | judgment |
| Same branch while open, new one after merge | Don't split or strand fixes | Two fixes landed on dead branches (#40) | C | judgment |
| Batch small fixes | Fewer rounds, fewer tokens | Owner, 2026-12-21 | C | judgment |
| Answer reviewers with a commit | They don't read replies | [[workflow/bot_review_fold_in]] | C | judgment |
| Nothing merges unless its final version was reviewed, answered and proven | "how can we make sure that systemically all of our pushes are up to standard so they cant be pushed or committed unless they are" (2026-12-29) | 15 of 51 changes had code no reviewer saw in its final form | [[workflow/merge_lock]] | machine: `merge-lock`, reporting only until it is switched on |
| However many review rounds it takes, the final version is reviewed; after three with new faults, simplify instead of patching | "making sure everything was shipped only after it had been rigurously reviewed both vy the review agents but also you and our protocol" (2026-12-29) | The old line, "at most three rounds, then the owner decides", could ship an unreviewed version. Simplifying after three is the project coordinator's addition, not the owner's words | `CLAUDE.md`, `REVIEW.md` | machine: `merge-lock` for the review, people for the simplifying |
| Save lessons in `docs/`, lesson before fix | One memory, nothing lost | [[workflow/persistent_memory]] | C table | index and links by machine |
| Run the `job` skill first; file before stopping | "we need some kind of internal lock bc not every thread will end with a github push" (2026-12-24) | Notes from talk and research threads would vanish | C top, `job` skill | machine: `tools/hooks/filing_gate.py`, in sessions on this one repo, and by plugin in project threads |
| Every job's log entry answers Decided, Learned, Ideas, Left over | A thread can't end with things unsaved | One written answer per kind of loss | C save, `job` skill | machine: `prepush-audit` (that it was answered, not that it is complete) |
| Search the notes before researching or asking | "any new agent or thread could easily find that info on its own even if its not directnly retold" (2026-12-24) | Settled answers were being redone | C top, `job` skill | judgment; findability tested by `test_brain.py` |
| Every page is listed, linked and says what it answers | Same | A page nobody can find is lost | C save | machine: `prepush-audit` |
| Only the owner makes a standing rule | "yes" (2026-12-25), to "should a new permanent rule need your own words behind it, so agents can't add their own?" | METR found agents inventing rules and spreading them across hundreds of teams | C save | machine: `prepush-audit` sees that a quote and date are there; only a person can check they are real |
| Check Health on a schedule, and fix the kind, not the case | "every 4-6 hours and have a standardized protocol where u identify the issue and patch it in a way that tries to solve it and anything like it for the future indefinitely with out compromising our principles" (2026-12-27) | Health problems are a liability as the product nears sale, and nobody was reading the tab | `health` skill | scheduled run; the reader is tested by `test_health_read.py`, the fixing is judgment |
| Auditing and preparing never wait | "the sites always need to be audited for the future bc they are constantly bugging and we are constantly looint to improve  the accuracy of our prediction modeling by any means necessary a couple of these are tasks that are like never ending" and "we always have stuff to do at least in the auditing future prepping organizing and prediction  modeling improving" (2026-12-28) | A held decision had left the work idle | [[state/current_status]] | judgment |
| No row is excused by hand | "everythinh approved except the reading the 2 bills or marking them as such bc it a complete deviation from our principles and expectations. theres nothing sustainable or consistent about doing that" (2026-12-28), on marking SB102 and SB139 "checked by a person"; and "if your asking me to compromise dont waste ur time" (2026-12-28), on a general rule that could have let a real error wait | One-off exceptions pile up and can't work in 50 states | `health` skill | judgment |
| The Health check uses plan usage only | "do the check according to my usage ie if i don't have credit u can't do check don't run into paid api or anything" (2026-12-27) | A past overrun ([[workflow/ai_usage_budget]]) | `health` skill | judgment; only the account's own extra-usage switch can guarantee it |
| New York stays separate | Don't assume it works like Virginia | [[ny/project_standards]] | C | judgment |
| Virginia before 2025, request limits | We follow the source's terms | A past violation we found ourselves ([[knowledge/lis_api_authorization]]) | C | workers by code, hand checks by judgment |
| PA and CA bulk files only | Stay a welcome guest | [[workflow/the_machine]] | C | judgment |
| Terms and price before a new service | Free now may not be free later | LegiScan's terms conflicted with selling ([[knowledge/legiscan_terms]]) | C, D | judgment |
| Public repo, private data | Strategy and people stay out | The repo is readable by anyone | C | keys by machine, rest judgment |
| Never flatten a state's difference | "just don't ever simplify anything" | [[workflow/the_machine]] | C6 | judgment |
| A fixed bug gets a test | It can't quietly come back | [[workflow/hardening_is_non_negotiable]]: done includes tests | C | judgment |
| Show "unknown", keep the last good data | An honest gap beats a wrong answer | Standards 2 and 3 | C1, C2 | publish stop switch, rest judgment |
| Never quiet a signal because it is usually harmless | "are we going to cover up a potentially important signal bc it's not most of the time or are we going to find a 100% solution" (owner, 2026-12-29) | The alarm fixes offered to the owner accepted what is usually harmless ([[state/open_anti_patterns]] #24) | C2, P | judgment, with planted failures as tests |
| No sentence written per case | One template, values filled in | You rejected text assigned to each signal ([[workflow/design_proposal_protocol]]) | C9, D | judgment |
| No job schedules in `CLAUDE.md` | Facts that change live in one place | It said one interval while the jobs ran another | C, P | machine |

## D. Dropped, and why
| Old text | Why it went |
|---|---|
| "Calendar 100% accuracy vs LIS", crossover week focus | Reached 2026-06-06 and still guarded every day; the status page says so |
| "Read four pages at the start of every session" | Replaced by one page plus only what the job needs |
| "NON-NEGOTIABLE", "No exceptions", capitals | Emphasis, not a rule; the rule and its reason stay |
| Architecture summary and key code names | [[architecture/calendar_pipeline]] has them |
