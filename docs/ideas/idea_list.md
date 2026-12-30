---
tags: [ideas, live]
updated: 2026-12-28
status: active
answers: what happened to an idea the owner had | where do new ideas go
---

# Idea list

Every idea the owner raises gets a line here **in the same turn it is said**, before any work on it. A line is never
deleted, only moved to a new stage, with the reason if it is dropped. Work order lives in [[state/current_status]];
this page answers "what happened to that idea?". Old engineering notes: [[ideas/future_improvements]].

Stages: **Talking** · **Testing** · **Demo** · **Approved** · **Live** · **Paused** · **Dropped**

| Idea | Stage | What's next, or why | Where |
|---|---|---|---|
| Check every Health tab every 4 to 6 hours, with one standard way to fix what it finds for good, on plan usage only | Live | no new GitHub job, on the owner's question. Look at the first days of runs | [[architecture/state_health]] |
| Never have a Health problem: find causes and stop them coming back. Owner 2026-12-28, the goal: *"having a alert on any health page is less then a anual event"* | Approved | standing goal; next watch is the first weeks from Jan 13 | [[architecture/state_health]] |
| Keep checking the sites for what is wrong, not only Health; log it, fix it, and prevent *"any problem like them from ever occruing again"* (owner 2026-12-28) | Approved | Health tabs are read four times a day; the site check that opens every page is run by hand, not on a schedule | [[architecture/state_health]] |
| Watch California and New York too, *"bc then we can see problems and log them and fix them"* (owner 2026-12-28) | Approved | California's Health tab is in the scheduled read; New York has no site, so nothing reads its sheet's results on a schedule | [[architecture/state_health]] |
| One central bug log for every state, studied for trends, *"anticipating them"* before they happen (owner 2026-12-28) | Talking | bugs are written up in one numbered list, but not by state or kind, and New York keeps its own; nobody counts trends | [[architecture/state_health]] |
| List which parts of the site are modular and which must be fine-tuned per state (owner 2026-12-20, again 2026-12-28) | Approved | the split and the register of source assumptions exist; no list of the site's own parts, screen by screen | [[workflow/the_machine]] |
| Keep improving the accuracy of the forecasts *"by any means necessary"*, as never-ending background work (owner 2026-12-28) | Testing | two candidates locked for 2027. A Pennsylvania bill's chance can also be kept current as it waits. Next big step: AI reading of bills, which waits on the owner | [[testing/pa_replication]], [[testing/next_party_vote]] |
| Transcripts of Virginia committee meetings, as others have vibe-coded | Demo | private demo made; owner says whether to go on | [[testing/committee_transcripts]] |
| Run the transcripts dry: every kind of useful information they could give the site, if it can run by itself every session | Testing | 11 uses weighed; best is a link that opens the House video at your bill. Time it in January | [[testing/committee_transcripts]] |
| What transcripts show about how each committee behaves: bipartisanship, who gets time to speak, whether opponents get cut short, whose voices are favored, and more | Idea | after the prediction tries; must beat what competitors offer | [[testing/committee_transcripts]] |
| Use the transcripts to improve predictions, since they hold how people feel about a bill | Testing | no gain on average; a lead on hard bills. Next: score "will Senate Finance shelve it" on its own | [[testing/transcript_prediction]] |
| An R&D lane: long-term work that moves only on spare time and usage | Live | in use; transcripts first, drafting room second | [[workflow/rnd_lane]] |
| A lock so a thread can't close until everything worth keeping is filed | Live | works in project threads too, through a plugin on the owner's account (proven 2026-12-28) | [[workflow/project_setup]] |
| Notes organised so any new thread finds things on its own | Live | add a page's `answers:` whenever a search misses | [[workflow/project_setup]] |
| Run R&D the way the best companies do: study them in depth, then set our own stages | Demo | six stages agreed 2026-12-28; the owner asked for real internal testing at each, now proposed | [[workflow/rnd_stages]] |
| Redlines: help a lobbyist find the language to protect, consistently and without deep knowledge | Talking | one of the two problems the owner named; an ordinary AI chat did it well on three bills; dropping it is recommended, owner to decide | [[testing/redlines_stage1]] |
| Redlines: a group's non-negotiables, tracked through every version of a bill | Testing | early R&D, stage 1 of 6, not passed: of four real cases, three were noticed fast and one by nobody; narrowing it is recommended, owner to decide; the 60-bill test is called off | [[testing/redlines_stage1]] |
| Redlines: get the AI's lines into the site without it being a chore people skip | Talking | owner's question, 2026-12-28; suggested: following a bill is enough, and one paste per bill is an extra; needs two teammates to try it | [[testing/redlines_stage1]] |
| Let people sign in with the AI they already pay for, so the site can ask it questions without us paying | Talking | owner, 2026-12-28, for R&D; Claude and Gemini don't allow it, ChatGPT only for apps it accepts; their AI connecting to our site is the likely way round | [[knowledge/customers_own_ai]] |
| Compare whole versions so nobody has to highlight a long bill | Talking | part of redlines; the 60-bill test is called off | [[ideas/drafting_war_room]] §12 |
| Who weakened the line: votes on the version that cut it | Talking | after redlines is proven | [[ideas/drafting_war_room]] §12 |
| Learn which lines survive, to guide the next draft | Talking | needs redlines in use first | [[ideas/drafting_war_room]] §12 |
| Paste a draft, see who already tried it and get alerts | Talking | owner: helps after drafting, not during | [[ideas/drafting_war_room]] §12 |
| Own labels for ideas, such as pillars | Talking | optional, never built in | [[ideas/drafting_war_room]] §12 |
| For and against list per idea | Dropped | subjective, and nobody can tell what it misses | [[ideas/drafting_war_room]] §12 |
| AI matching of similar bills | Dropped | cost and unpredictability | [[ideas/drafting_war_room]] §12 |
| Make drafting a bill so much easier that people leave their old way, assuming they already have AI and the internet | Talking | R&D lane, second place | [[ideas/drafting_war_room]] §13 |
| Drafting room as points, states and memo (v7) | Paused | not approved; the test comes first | [[ideas/drafting_war_room]] §11 |
| War Room lanes, click a day for its timeline | Live | | [[ideas/war_room_scoping]] |
| War Room and Search consistency; "what full bill page" | Talking | owner wants a talk on this alone | [[state/status_archive_2026H2]] |
| Contact log with who was contacted and how | Paused | the team keeps no contact log today (owner 2026-12-20) | [[state/status_archive_2026H2]] |
| Slack alerts for bills with a position | Approved | built; the owner connects the channel | [[state/va_build_queue]] |
| Legislator page v9 | Live | | [[ideas/legislator_portfolio]] |
| Votes on bills we support or oppose, per legislator | Demo | shown to the owner 2026-12-28; waiting for a yes or no | [[ideas/legislator_portfolio]] |
| Elections on every legislator page | Live | Pennsylvania filled; Virginia needs a source; never removed unless no source exists | [[knowledge/election_results_sources]] |
| "Laws they work on" for a legislator | Paused | no reliable source in either state | [[ideas/legislator_portfolio]] |
| Dead carried-over bills folded into one line | Demo | owner's answer | [[ideas/carryover_session_display]] |
| Member vote calls, Pennsylvania | Approved | other agent | [[testing/pa_replication]] |
| "How this committee works" box: where the public is heard, whose bills move, how often it splits by party | Talking | needs a demo, then the vote-based parts rebuilt on source codes | [[testing/committee_behaviour]] |
| Ask the Senate Clerk whether subcommittee recommendations are, or could be, published | Dropped | owner 2026-12-27: "Skip the Clerk" | [[testing/committee_behaviour]] |
| Reading bills with AI for the vote forecast | Testing | score on 2027 votes, then the owner decides on cost | [[testing/first_vote]] |
| Confidence rank on each member guess | Talking | needs an owner choice on a mockup | [[ideas/future_improvements]] |
| Committees remember ideas they killed | Talking | needs full bill text and an owner call | [[testing/room_memory]] |
| Next-stop forecast on the War Room bill page (Virginia) | Demo | shown to the owner 2026-12-28; waiting for a yes or no | [[testing/next_party_vote]] |
| Similar bills in other states, as a percent | Demo | shown on the HB 1515 draft; needs its data feed before it can go on the page | [[architecture/text_similarity]] |
| Changes tab: what changed on a bill, and when | Approved | waits for the 2027 session | [[architecture/change_ledger]] |
| "Days without an incident" counter | Live | on every site's Health page; showing it elsewhere is the owner's later call | [[architecture/incident_counter]] |
| Master site for the whole network | Paused | needs its own demo first | [[ideas/executive_site]] |
| New York site | Approved | after Pennsylvania's rollover | [[ideas/state_baseline_parity]] |
| Site-wide redesign | Paused | owner's explicit go-ahead only | [[state/status_archive_2026H2]] |
| Repo going private | Paused | owner 2026-12-16 | [[ideas/going_private]] |
| Virginia site address with `-va` | Paused | parked by the owner | [[workflow/va_worker_rename]] |
| A lock so nothing merges below our standard | Building | owner asked 2026-12-29; reporting first, then blocking | [[workflow/merge_lock]] |
| Business brief for marketing and grants | Live | handed over 2026-12-21 | [[ideas/business_handoff_brief]] |
