---
tags: [architecture, multi-state, members, parity, pennsylvania, california, virginia]
updated: 2026-12-28
status: active
answers: which party is a member in | a member has no party | how are legislators matched to bills | how do we know which member a sponsor is
---

# Members: who a sponsor is, and the Legislators tab

> Owner (2026-12-19): *"get them all level to va and then go beyond it. also implement the legislators page."*

Virginia's bill tab names every sponsor by a member id (Patron ID `H0308`, and a `member_id` on every co-patron), so
anything about a member can be joined to their bills. PA's and CA's bill tabs had **no id at all (0% filled,
measured)**: a sponsor was only a printed name. That gap blocks the legislator page in two of three states, so it is
the first parity item. Code: `states/members.py`; wiring: `pa_bill_tracker.py`, `ca_bill_tracker.py`,
`va_legislators.py` (+ `.github/workflows/va_legislators.yml`); tests: `test_members.py` (38 checks, four reverts
each fail it).

## Which party a member is in (2026-12-28)
One answer for every state, `states/member_party.py`: the member's id first, then the name among people seated in that chamber that day, with the party held on that date. A name that fits two parties gets no answer. Every miss is
counted with its reason and the caller must raise it, never drop the member. `load_people` reads all four Open States folders, because a person moves folder when they change office ([[failures/assumptions_audit]] #222).

## What each state's id is
| state | id the site uses | where it comes from |
|---|---|---|
| VA | LIS member number (`H0308`) | already on the bill tab (LIS); Open States links carry the same number |
| PA | PA member id (`1742`) | the seat in PA's export → Open States, whose links carry palegis.us `…/members/bio/1742/…`. The same `memberId` PA's roster feed uses, so roster rows and bills join |
| CA | Open States person id (`ocd-person/…`) | pubinfo has no member id; CA's committee roster already keys on this id |

## How a sponsor is linked: the seat, checked by surname
PA's export gives each sponsor `body="H" districtNumber="116"` and the printed name `WATRO`; CA's
`LEGISLATOR_TBL` gives each author's seat (`AD36`). A sponsor links when **exactly one person held that seat during
the session and one of their surnames is the printed one**. The surname check can refuse a link, never make one.
The session window is the span of the session's own recorded action dates, never a calendar constant.

Every refusal is counted by reason in the completeness payload (`members_unlinked_by_reason`): `no_seat_in_source`,
`no_seat`, `no_name`, `name_mismatch`, `ambiguous`, `no_member_id`, `sources_disagree`. PA also checks every link
against PA's own members feed: when the feed names a different member for the same seat and surname, the link is
refused (`sources_disagree`).

## Measured 2026-12-19 (live data, dry runs)
| | before | after |
|---|---|---|
| PA Patron ID | 0 of 5,290 | **5,285 of 5,290 (99.9%)**; co-sponsors 66,055 of 66,153; feed disagreements 0 |
| CA Patron ID | 0 of 303 | **303 of 303**; co-authors 174 of 177 (3 have no seat in the source); all 113 roster ids are in the directory |
| VA | 138 ids on the bill tab | 138 of 138 have a Legislators row |

PA's 5 unlinked bills: 4 by T. Jones (Open States dropped his House 98 role when he moved to the Senate on
2026-12-01, so nobody holds House 98 in its data for 2025-26) and 1 "SPONSORS WITHDRAWN" (a placeholder at Senate
"district 600"). Both are correct refusals.

## The Legislators tab (every state)
`Member ID, Name, Chamber, District, Party, Serving, Offices (JSON), Links (JSON), Other IDs (JSON), Source, Data As
Of (UTC)`. One row per person who served during the session, is serving now, or is named by a bill. A person with
more than one id (Virginia gives a delegate who becomes a senator a new LIS number, so H0237 becomes S0122) is listed
once, under the id of the chamber they sit in now, with the others in `Other IDs`. An empty directory is never
written: the previous tab stays (the #178 lesson). A replace is ONE values write (the new rows, then blanks down to
the sheet's last row), so a failed write leaves the last directory whole (Codex, PR #314).

**When the Open States checkout is missing,** the PA and CA bill jobs still publish their bills (the product) with
blank member ids, print an `::error::` line, and set `members_directory_missing = 1`. That key is a Health intake row
with limit 0, so the page goes red. CA's heartbeat also turns WARN. The VA directory job raises instead, because the
directory is its only output (Gemini, PR #314).

PA and CA write it inside their bill jobs, because they link sponsors there anyway. VA writes it from a daily job,
because its bill job runs every 15 minutes and the directory changes a few times a year.

## Source facts learned (Open States `people`, CC0)
- Roles carry dates and districts; **a member who changes chamber can lose the earlier role** (T. Jones, PA).
- VA links mix `H0308` and `H308` for one member, so ids are normalised to a letter plus 4 digits.
- VA's bill-tab history dates are `M/D/YYYY`, PA and CA write ISO dates. `members.iso_date` reads both and counts
  anything else.
- CA `LEGISLATOR_TBL.AUTHOR_NAME` is the surname, or the full name when two members share one ("Blanca Pacheco").
  It equals `BILL_VERSION_AUTHORS_TBL.NAME` for 294 of 296 authors; the 2 misses are one member spelled "Blanca E.
  Rubio" in one table only.
- PA's members feed prints names in capitals ("PATRICK J. HARKINS"). Names on the site come from Open States, which
  has them properly cased; a name is never re-cased by rule.

## Not done yet
- The Legislators tab is not yet in shape watch's `watch_tabs`. That waits for the tabs to exist (a missing tab fails
  the check by design); it ships with the legislator page.
- Offices come from Open States for every state; PA's own feed also lists offices and could become the primary
  source for PA's current members.
