---
tags: [architecture, multi-state, site]
updated: 2026-12-28
status: active
answers: which parts of the site are modular | which parts need fine-tuning per state | what has to be tuned when we add a state
---

# Shared and tuned: which parts of the site change per state

Owner, 2026-12-20: *"we need to remember whats modular what moves around vs whats stationary regardless"*; asked again 2026-12-28.
The principle is in [[workflow/the_machine]]; this is the list. `tools/shared_and_tuned.py` writes it from the code and the
pre-push check refuses an old copy. **Whatever is not in the
table is shared: the same in every state.**

<!-- LIST:START (written by tools/shared_and_tuned.py) -->
| Tuned per state | Screens it changes |
|---|---|
| The site's name | every screen |
| The link to the official bill page | every screen |
| How long a session lasts | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Legislator page: the district; Health |
| How often the source publishes | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Health |
| A note on what the calendar can't show | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page |
| The state's name | Today; Today: the pipeline map; Calendar; Search; Legislator list and the older member page; Legislator page; Legislator page: the district; Health; Team |
| Which state's records are read and saved | every screen |
| Which bill prefixes belong to which chamber | Today; Today: the pipeline map; Search; Legislator list and the older member page; Legislator page |
| What each chamber is called | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Legislator page: the district; Health |
| Which chamber a bill started in | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Legislator page: the district; Health |
| How a bill number is written | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page |
| What counts as a bill number | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Health |
| The stages a bill goes through | Today; Today: the pipeline map; Search; Legislator list and the older member page; Legislator page |
| The state's clock | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page; Health; Team |
| The crossover day | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Health |
| Which sessions share bill numbers | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page |
| Which session the oldest saved stars belong to | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page |
| Whether sponsors come with full names | Today; Today: the pipeline map; Search; War Room list; War Room bill page |
| How the chamber map is drawn | Today; Today: the pipeline map |
| A code the source puts in front of its action text | Today |
| The source's short name | every screen |
| The source's full name | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page |
| Who publishes committee members | Search; War Room bill page; Legislator list and the older member page; Legislator page |
| The legislator page's wording | Legislator page |
| Which outside checks exist | Health |
| Which counts the state's own job checks | Health |
| Which days the data job runs | Health |
| Whether there is a calendar | Today; Today: the pipeline map; Calendar; Search; War Room list; War Room bill page |
| Whether there is a pipeline map | Today |
| Whether there is a War Room | Today; Today: the pipeline map; Search; War Room list; War Room bill page; Legislator list and the older member page; Legislator page |
| Whether vote forecasts are shown | War Room list; War Room bill page |
| Whether committee members are listed | Search; War Room bill page; Legislator list and the older member page; Legislator page |
| Whether bill summaries are shown | Today; Today: the pipeline map; Search; War Room list; War Room bill page |
| How many Health checks the state has | Health |
| Whether Virginia's calendar checks apply | Health |
<!-- LIST:END -->

## Behind the screens
| Part | Shared | Tuned per state |
|---|---|---|
| Bill data | the table's columns, the stop on a sudden shrink, saving, retries | reading the source: `states/<state>_*.py`; New York's is its own job |
| Calendar data | how a calendar is shown | Virginia has its own large job with Virginia's rules inside it ([[architecture/multi_state_config]]); Pennsylvania's and California's come with their bill data |
| Health | the page, the job watch, the shape and site checks, the incident record | each state's outside checks read its own source; Virginia has extra calendar checks |
| Legislators and districts | the page and its layout | member lists, district maps, election results and the wording |
| Forecasts | none yet | Virginia only |
| The frame around every page | all of it | the site's name and what the legislature is called |
| Sign-in, team, positions | all of it | nothing but the state's name and records |

What each state's data is assumed to do, and what notices when it stops: [[architecture/state_source_register]].
