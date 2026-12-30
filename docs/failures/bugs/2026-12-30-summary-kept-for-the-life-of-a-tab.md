## [2026-12-30] A bill's summary never changed in a tab left open
Labels: VA · site · stale · looking

**What was wrong.** The state's summary of a bill was read once and kept until the page was reloaded. Every other part of the page asks again after new data or a break; this one was missed. When Virginia replaced "as introduced" with "as passed", an open tab kept showing the old text, and "no summary" stayed after one was published.
**Fix.** It is asked for again when new data lands or the person comes back after 30 seconds away. If that read fails, the text already on screen stays (`web/src/data/summaries.ts`). What is kept belongs to one session, because bill numbers start over: a second reading found that the first version of this fix could have shown last session's HB 1.
**Checked.** On the built Virginia site, with a planted newer summary: before, still the first version after a minute away; after, the second, and it stayed when the next read was made to fail.
**Stops it coming back.** `web/src/data/__tests__/summaries.regression.mjs`, on every change.
