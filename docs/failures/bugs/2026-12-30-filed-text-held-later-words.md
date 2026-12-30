## [2026-12-30] A bill's "filed" text, twin and sponsors held things written after the result
Labels: VA · research · assumed · looking

**What was wrong.** Four things we fed the Virginia forecast as known at filing are written or changed later, mostly for bills that move: the sentence "This bill is identical to HB 12" (2024: 140 bills that passed, 0 that failed), co-sponsors gained when another bill is merged in
(428 since 2020), twins matched on titles that are rewritten to match, and the summary's title line, cut only where the title had not changed.
**Why.** Our bill list is one copy taken after each session. We took "introduced summary" as the text on filing day; Virginia edits it. The check written hours earlier compares each session with the ones before, and this was there every year, so it kept quiet.
**What it reached.** Every Virginia first-vote score since 2020, by 0.1 to 0.6 points beyond the first correction, and the published gains for the party's next vote and the money committee, which both shrink and still hold. Figures: [[testing/first_vote]], "The corrected scores".
**What it did not reach.** Pennsylvania. Nothing about a real bill's status, votes or meetings on any site.
**Fix.** `summary_memory.as_filed` cuts sentences added later and title lines; `first_vote.merged_later` leaves out sponsors a merger brought; twins are matched by filed text; `filed_only.py` gives any other test the bill list as filed.
**Stops it coming back.** `even_inputs.py wording` reads each session alone and names any phrase nearly only one result carries: 53 on the old text, none now. Tests plant each of the four.
**Rule.** "Introduced" is a label on a version, not a date. Before an input is used as known beforehand, look for words in it that could only be written afterwards.
