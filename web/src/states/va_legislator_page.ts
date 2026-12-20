// Virginia's words for the approved legislator page (views/LegislatorV6.tsx). Each key is one the approved file's
// script or markup reads (port.json `words` / markup lifts); the page refuses to draw if one is missing. Source of each
// fact: LIS (bills, co-patrons, floor roll calls, rosters), Census ACS 2020–24 and 2024 maps, NCES, CMS, IPEDS.
// Election words are placeholders until results are loaded (owner-approved placeholders, 2026-12-17).
import type { LegislatorPageWords } from "./types";

const shared = {
  state: "Virginia", state_abbr: "VA",
  town: "county or city", towns: "counties and cities", Town: "County or city", town_head: "By county or city",
  // the record LIS lets us read (2025 on: docs/knowledge/legacylis_csv_route.md) — a member's first bill in it may not
  // be their first bill, so the page says "2025 or earlier"
  data_start: "2025", span: "2025–27", votes_source: "LIS roll calls (VOTE.CSV)",
  towns_info: "Census ACS 2020–24 for each county and independent city. Where one is only partly in the district, its numbers are for the whole county or city, and the share of its land inside the district is shown under its name.",
  carry_info: "Usual for bills like theirs: how many would have got out of committee if their bills did as well as 2025 bills sent to the same committees by members of the same party standing. 2026–27 counts a bill continued from 2026 once. Bill names: LIS's short title.",
  newest_info: "Their bills in 2026–27, newest bill number first. Names are LIS's short titles.",
  el_need: "needs VA results",
  el_results_info: "Each bar is that race's share of the vote, 0–100%, with the tick at 50%; one scale for every race. Primary and general sit together under their year. Needs Virginia election results, which are not loaded yet.",
  next_election: "Primary June 2027 · general Nov 2, 2027",
};

export const VA_LEGISLATOR_PAGE: LegislatorPageWords = {
  text: {
    foot: "Every number in the body is public record: Census ACS 2020–24, Census 2024 maps, NCES, CMS; LIS bills, co-patrons and floor roll calls (2025–27). Elections and the team contact log are not loaded yet.",
    where: "Where it is in Virginia",
  },
  words: {
    lower: {
      ...shared, chamber: "House", district_label: "House District", district_abbr: "HD",
      seats_info: "From the House roster (LIS). Chairs are marked.",
      other_title: "Sen.", other_district: "Senate District", other_abbr: "SD", overlap_label: "Senate overlap",
      el_races: "every House race since they took office",
      el_district_info: "Next election: Virginia House members serve two-year terms, elected in odd years; the general is the first Tuesday after the first Monday in November.",
      el_years: "2025,2023,2021",
    },
    upper: {
      ...shared, chamber: "Senate", district_label: "Senate District", district_abbr: "SD",
      seats_info: "From the Senate roster (LIS). Chairs are marked.",
      other_title: "Del.", other_district: "House District", other_abbr: "HD", overlap_label: "House overlap",
      el_races: "every Senate race since they took office",
      el_district_info: "Next election: Virginia senators serve four-year terms, elected in odd years (the last in 2023); the general is the first Tuesday after the first Monday in November.",
      el_years: "2023,2019,2015",
    },
  },
};
