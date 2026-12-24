---
tags: [knowledge, census, districts, facilities, drafting-room, multi-state]
updated: 2026-12-19
status: active
answers: where do district facts like schools, hospitals and census numbers come from
---

# District profiles — who lives in a district, what is in it, who represents it

Built 2026-11-18 for the pre-introduction drafting room ([[ideas/drafting_war_room]]). Code:
`tools/districts/build_profiles.py` (any state: FIPS + postal code; PA, VA and CA built). Output, cached under
`tools/historical_cache/census/` with a `MANIFEST.json` (URL + sha256 for every file):
`district_profiles.json` (every seat, both chambers), `district_shapes.json` (simplified outlines for maps),
`zip_to_district.json` (ZIP area → districts with land share).

## Owner rule: count AND share, always
*"'14 nursing homes in your district' and '18% over 65' — both do if they are about their district; they mean
different things, so always have both"* (2026-11-18). Every people measure carries `count`, `share`, its denominator
(`of`) and the census margin of error (`moe`, plus `unreliable` when the CV exceeds 30%). Places are counts.

## Sources (all bulk, free, public domain or CC0; zero per-request load)
| layer | source | note |
|---|---|---|
| people, 16 measures | ACS 2020–24 5-year **table-based summary files** (www2.census.gov), 2024 state legislative districts (sumlev 610/620) + tracts | the Census **Data API now needs a key** (302 → missing_key, found 2026-11-18, [[knowledge/district_lookup]]); the bulk files do not |
| shapes | Census 2024 cartographic boundaries, 1:500k | maps + point-in-polygon |
| municipalities, school districts, counties, ZIP areas, tracts | Census 2020 relationship files, 2024 districts (`rel2020/cd-sld`) | land-area parts; "whole" when the part equals the unit |
| schools | NCES EDGE public school locations 2024–25 | lat/long |
| nursing homes + certified beds | CMS provider file (dataset 4pq5-n9py, Oct 2026) | has lat/long |
| hospitals | CMS hospital general information (xubh-q36u, Oct 2026) | no coordinates → Census batch geocoder (public facility addresses) |
| who holds the seat | Open States people CSV (current), CC0 | PA 253/253 matched; VA 139/140 |

Measures: children under 18, under 5, people 65+, veterans (of adults), poverty, child poverty, uninsured,
disability, renter households, rent-burdened renters (30%+ of income), households without a car, limited English
(speak English less than very well), foreign-born, SNAP households, households with no internet, farm/forestry/
fishing workers; median household income.

## Validation (measured, not assumed)
- **Placement check:** our point-in-polygon district for 2,949 PA and 2,159 VA public schools agrees with NCES's own
  coding for **5,107 of 5,108** (the NCES file carries SLDL/SLDU columns — note their order is lower, then upper).
- Every district has an ACS row (the build FAILS on a missing one — vintage mismatch is a DATA_ANOMALY, never a
  silent zero).
- Statewide check, PA: 2,535,503 residents 65+ of 13,018,639 (19.5%); 656 nursing homes, 82,992 certified beds.
- Shared residents (House ↔ Senate) are estimated from tracts split by land area; for HD 168 the three Senate shares
  sum to 64,117 vs 64,320 residents.

## Gaps (counted, shown on screen)
- Hospitals: 33 PA / 19 VA addresses did not match the geocoder; those whose ZIP lies wholly in one district are
  placed by ZIP (PA House 9), the rest are **not placed** (PA House 24) and the screen says so.
- No child-care centres, enrolment, libraries, funding amounts — separate sources, not fetched.

## Standards
#1/#5: nothing hardcoded per district; vintage read from the files. #4: unplaced facilities counted per reason.
#6: state is an argument. Text: none — every join is a code (GEOID, FIPS, district number).

## On the legislator page (2026-12-19)
The District section of every state's legislator page reads these profiles. `tools/districts/export_web.py` writes
one file per state and chamber, `web/districts/<st>/<lower|upper>.json` (50–75 KB gzipped). Each site's build copies
**only its own state's folder** (`web/vite.config.ts`, plugin `state-districts`), so adding states never grows any one
site. CI runs `export_web.py --check` (the committed files match the build) and the rules golden
`web/src/data/__tests__/district.regression.mjs`, which reads the real files.

- **The state column.** The ACS cache now keeps the state row (summary level 040) for each state, so every share has
  the state's own beside it. Measured: PA 65+ is 2,535,503 of 13,018,639 (19.48%), the same figure as the summed House
  districts. The v6 mockup's state column came from another total for at least one measure (farm jobs 0.86% there,
  0.85% from the state row); the page shows the state row.
- **CA added** through the same bulk route, re-run 2026-12-19: ACS tables streamed and filtered (the national files are
  18–226 MB each; only the PA/VA/CA rows are kept), 2024 cartographic boundaries, relationship files, NCES, CMS, and the
  Census batch geocoder for 378 CA hospital addresses (338 matched; of the 40 unmatched, 32 placed by a ZIP that lies in one district,
  8 not placed and counted on the page). Members: Open States, 80/80 Assembly and 40/40 Senate. Schools agree with NCES's
  own district coding for 10,405 of 10,407 (Assembly) and 10,406 of 10,407 (Senate). PA and VA profiles came out
  byte-identical to the November build.
- **Holes are kept** in the outlines (`svg_paths`). VA HD 54 (Charlottesville) sits inside HD 55; drawing only outer
  rings painted HD 54 over on HD 55's map and lost their shared border. With holes, every district in all six maps
  borders at least one other (golden-checked), and every district's number is drawn inside its own district.
- **Matching.** A member's district is found by chamber and number, leading zeros dropped on both sides (the census
  writes "072", the Legislators tab "72"). Never by name.
- **The other chamber's overlap** is the House estimate from census tracts; the Senate side is the same table read the
  other way (pairs of 50+ residents).
- **Bordering districts** are found from the outlines (a point of one within 0.4% of the map's width of an edge of
  the other; the outlines are simplified one by one, so a shared border is near, not identical).
