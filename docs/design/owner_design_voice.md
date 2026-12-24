---
tags: [design, owner-feedback, principles]
updated: 2026-12-20
status: active
open_loop: research pass — read the full-length sources in the reading list below (owner rule: full versions, never summaries) and fold what holds into [[design/information_display]]
answers: what design does the owner like | colours, words and style the owner wants
---

# The owner's design voice

The owner's own design views, kept here in the owner's words so they survive context loss. Each entry says
what the owner said, what Claude thinks of it (the owner asked to be disagreed with where there is a better idea),
and what was done. These are **the owner's opinions in a given case**, not laws of nature — but where
the owner has decided, they win over Claude's taste. The distilled rules live in [[design/information_display]];
this page is the source record they come from.

Related: [[design/reading_notes]] (what we have read), [[workflow/research_full_sources]] (how we read),
[[workflow/design_proposal_protocol]] (how a design reaches the owner).

---

## 2026-12-17 — legislator page v4 review (PA, HD 168)

Mockup: https://claude.ai/artifact/PZDNqxWPTBVFgJjD7z6aB4 (v5 carries the fixes below).

### 1. Darker means more
> "the color grading scale should get darker with more of whatever, more snap benefits, more ppl without
> healthcare etc, its just a very human thing that lighter is less darker is more and we have it reversed."

- **Rule (site-wide):** every one-hue shading scale runs light → dark as the value rises. This holds on every
  map and every heat table, in every state.
- **Claude's view:** agree. On our dark theme the risk is the top step sinking into the background, so the
  darkest step must stay clearly visible. On v5 the white district outline carries the edge; this was checked
  by eye on the 2× screenshot.
- **Done:** v5 ramp reversed (`#AED0E5` lowest → `#3A6178` highest).

### 2. Map symbols must say what they are
> "the 3 check marks which show schools hospitals and nursing homes, why those 3? are there any more? also
> the symbols arent very distinctive … the cross for hospital def works its the other two that arent
> intuitive. also are they checked automatically when someone opens the page? (they should be)"

- **Rule:** a map symbol is a picture of the thing (cross, graduation cap, bed), not an abstract shape
  (circle, square). Every place uses the same white round badge, so the map stays calm; only the picture
  inside changes. Layers are on when the page opens.
- **Why those three (fact):** each comes from one national file that gives a location for every place:
  NCES public schools, CMS nursing homes and CMS hospitals. That makes them the same in all 56 jurisdictions.
- **Candidates for more (asserted, not yet checked for coordinates or terms):** private schools (NCES PSS),
  colleges (NCES IPEDS), dialysis, home health and hospice (CMS). Test for adding one: a national file, a
  location per place, and a lobbying reason to care.
- **Done:** v5 badges. The layers were already on at open (`checked`, confirmed in the page code).

### 3. "Where in PA" — the detailed map, sized right
> "swap the map of where the district is in pa back to the more detailed one … it was sized wrong so keep
> this format and layout"

- **Done:** v5 draws every House district with its border inside the inset, about 215 px wide. It sits in
  the map panel's corner, clear of the neighbor labels.

### 4. The title reads like a list
> "the title with her name and party district etc its reading like a list and sort of not fluidly theres a lot
> going on but all of its important info."

- **Rule:** the header has one sentence that reads ("Democrat representing House District 168 in Delaware
  County"), then one quiet line of secondary facts, then contact details on their own line. Never one long
  run of facts separated by dots. Anything a section below already shows (for example "6 committees") is
  dropped from the header.
- **Done:** v5.

### 5. Consistent design language (the owner's principle)
> "my understanding is you want to have consistent design language across platforms sites etc so ppls eye go
> to the same place for the same thing intuitively, in that sense i feel like we do bubbles on some pages to
> tell us something like party but here it might be written out and in another place its simply D or R …
> embody ppl like alan dye or steve wozniak or jony ive and other famous designers who think on a deeper
> level about simple things"

- **Claude's view (the owner asked to be disagreed with):** the principle is right, but the unit of consistency is
  not "the same glyph everywhere". It is **one form, one meaning, one place**:
  - **One place:** party always comes straight after a person's name, on every page and in every state.
  - **One form per density:** in a sentence, the word ("Democrat"); in a list or table row, the letter
    ("D", muted). Newspapers do the same, and it stays learnable because the position never moves.
  - **One meaning per form:** party is never a coloured bubble. Red and blue would clash with our standing
    colours (red = dead/stale), and a filled chip should mean only a state that changes. This is already
    canon: [[workflow/proposal_audit#The 8 checks|proposal_audit check 8]] says category = text, not a filled chip. Any page that still
    shows party as a bubble is the one out of step, and it changes.
- **Status:** v5 follows this. The live site already shows `name D` in member rows (`MemberCalls.tsx`,
  `CommitteeMembers.tsx`). Owner to confirm or overrule.

### 6. The district number block feels crowded
> "the same problem of crowding sort of exists in the title seen in the screenshot … this is now close to the
> other relevant and similar items and not floating in a widget somewhere at the bottom but it still feels
> crowded and unnatural tho we need a lot of that info"

- **Rule:** a big number gets one label that names the measure, then the number, then its comparison. Facts
  that belong to another block move there: the resident count now sits in the township table's "Whole
  district" row, and the district name is already in the header. The margin of error shrinks to a quiet
  "± $6,662" next to the number, with the explanation behind the (i).
- **Done:** v5.

### 7. Research depth
> "dont we have a section of the file brains all for ui and design? i think we should really work on expanding
> that here by doing a lot of research beyond simple things like the app store but more so philosophy of
> design books long interviews not summaries. NOT SUMMARIES."

- Rule recorded as [[workflow/research_full_sources]]. The reading list is below; the open_loop above tracks it.

## 2026-12-20 — consistency is the LANGUAGE, not the content (Search vs War Room)

> "what I'm talking about is visual design language consistency. And it doesn't have to be the same in every place …
> in search, you're looking just at the bill … regardless of the context, regardless of the team. Just searching for an
> individual bill like you could on LIS … this website is half recreating LIS for our team so they don't have to swap
> back and forth. And half being a tool for their own success. … the search bill view and the war room bill view, do
> not have to look identical because they show different information … The war room shows predictions, it shows
> members of the committee … The search is just showing the information about the bill. As it would on LIS. Your
> proposal is to combine them into one, which is not something I asked for. I asked for visual design language
> consistency. Not mushing everything into the same concept."

- **Rule:** the site has two halves with two jobs. **The LIS half** (Search and the bill as found there) shows a bill on
  its own, the way LIS does, so the team never has to switch to LIS. **The team half** (War Room, drafting room) is the
  team's working tool: predictions, committee members, positions, contacts. Views from the two halves keep their own
  content. What must match is the **language**: a part that appears in both (bill header, status, patron, dates, the
  LIS link, section headings, empty states) is drawn one way, in one place, with the same words.
- **Supersedes:** [[design/object_page_patterns]] §5's 2026-07-17 note "the war room *is* the org-owned region of the
  bill page", which the 2026-12-20 audit's first draft of finding 1 used to propose merging the two views. Merging is
  out; the audit's finding 1 now standardizes only the shared parts.
- **Not found in the vault in these words before today:** the "half LIS, half tool" framing. The closest record was
  object_page_patterns §5 (LIS region vs our region on one page). It is recorded here now.
- **Claude's view:** agree, and it is a sharper test than "one detail view per object": it tells you which parts may
  differ (content that belongs to one half) and which may not (anything both halves show).

## 2026-12-17 (round 2) — legislator page v5 review

v6 at the same link carries these.

1. **Symbols must read from a distance.** "a cross filling out a circle is a perfect example of a good one." Rule: the
   picture fills its badge edge to edge, and the badge is sized in screen pixels (about 24 px), not map units, so it
   reads the same on any screen. Pictures: graduation cap = public school, columns = college, bed = nursing home,
   cross = hospital.
2. **Add universities.** Done as "Colleges": NCES IPEDS 2024, degree-granting and open (5 in HD 168, incl. Villanova
   and Eastern). Public domain, one national file, so it works the same in every state.
3. **Every bill count opens its bills.** "u should be able to click on that number … a drop down with just their names
   and descriptions similar to calendar items and then … it brings you to their bill page." Rule: a count is a door.
   Each number in "Bills they sponsor" opens the list behind it (one row per bill: number, plain-English name, last
   step, where it got to), and each row opens the bill page. The old memo list became "Newest bills" with the same
   rows, because every 2025–26 memo there is one of those bills.
4. **Bipartisanship, not loyalty.** "people think more in terms of AOC vs Hillary Clinton than loyalty to the party."
   Rule: show "more bipartisan than X% of their party" with a dot on a line from "votes with their party most" to
   "crosses party most". Same data as the old rank (rank 75 of 128 → 74 of the other 127 crossed less → 58%;
   2023–24: rank 43 of 129 → 42 of 128 → 33%). Within-party on purpose: each party is measured against its own line.
5. **Elections were neglected.** Rule: lay results out by year, primary under its own general, every bar on one
   0–100% scale with a tick at 50%. Beside them: seat safety, registration, the district's presidential vote and the
   next election date. The numbers wait on the PA results source (owner decision, still open). Nothing is invented.
6. **Zoom on the state locator.** A small vertical +/− in the inset's right-hand corner away from the district (district
   in the top half → bottom right, else top right). Each press moves toward THIS district, from the whole state down
   to a frame where the district fills about a third of the box.

## Reading list (proposed 2026-12-17; progress in the Status column)

| Source | Why | Full text available to us? / Status |
|---|---|---|
| Bret Victor, *Magic Ink* (2006 essay, book-length) | Information software: showing data that answers the question without interaction. This is our product's exact genre. | **Read in full 2026-12-18** (text; 7 of 99 figures): [[design/reading_notes]]. |
| Massimo Vignelli, *The Vignelli Canon* | Grid, type and the discipline of fewer forms. | **Not found (2026-12-18):** vignelli.com is now an unrelated spam blog. The book is sold by Lars Müller; owner's copy, or ask. |
| Steve Jobs Archive, *Make Something Wonderful* | Jobs in Jobs' own words on taste and simplicity. | **Read in full 2026-12-18** (the Archive's free EPUB): [[design/reading_notes]]. |
| Matthew Butterick, *Practical Typography* | Type rules that apply directly to our dense tables. | **Read in full 2026-12-18** (the book proper and its 4 design essays): [[design/reading_notes]]. |
| Apple Human Interface Guidelines | The Ive/Dye house rules for hierarchy, clarity and deference. | **Read in scope 2026-12-18** (45 pages: principles, foundations, patterns and the components a web app uses; platform-only pages skipped): [[design/reading_notes]]. |
| Don Norman, *The Design of Everyday Things* | Affordances, signifiers, mapping (the map-symbol question). | Paid book: owner's copy, or ask. |
| Edward Tufte, *Visual Display of Quantitative Information*, *Envisioning Information* | Data-ink and small multiples; partly digested already. | Paid books: owner's copy, or ask. |
| Ken Kocienda, *Creative Selection* | How Apple's software design decisions were actually made. | Paid book: owner's copy, or ask. |
| Long interviews: Jony Ive (e.g. with Patrick Collison, 2023), Alan Dye, Wozniak oral histories | Their reasoning in full, not quotes. | Transcripts not yet located. |

A paid book is read only from a copy the owner supplies (as with Few, read in full from PDF), or a summary is
used only after the owner says yes ([[workflow/research_full_sources]]).
