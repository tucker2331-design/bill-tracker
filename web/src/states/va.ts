// Virginia. Every value here was a literal somewhere in web/src before the multi-state split (2026-10-31);
// states/__tests__/va.regression.mjs pins each one to the exact pre-split output.
import type { LegislatorPageWords, StateConfig } from "./types";

// Kept in this file, not its own module: the state goldens transpile ONE file with no runtime imports
// (web/tools/ts2mjs.mjs), and the words must be defined before VA reads them.
// Virginia's words for the approved legislator page (views/LegislatorV6.tsx). Each key is one the approved file's
// script or markup reads (port.json `words` / markup lifts); the page refuses to draw if one is missing. Source of each
// fact: LIS (bills, co-patrons, floor roll calls, rosters), Census ACS 2020–24 and 2024 maps, NCES, CMS, IPEDS.
// Election words are placeholders until results are loaded (owner-approved placeholders, 2026-12-17).

const shared = {
  state: "Virginia", state_abbr: "VA",
  town: "county or city", towns: "counties and cities", Town: "County or city", town_head: "By county or city",
  // the record LIS lets us read (2025 on: docs/knowledge/legacylis_csv_route.md) — a member's first bill in it may not
  // be their first bill, so the page says "2025 or earlier"
  data_start: "2025", span: "2025–27", votes_source: "LIS roll calls (VOTE.CSV)",
  towns_info: "Census ACS 2020–24 for each county and independent city. Where one is only partly in the district, its numbers are for the whole county or city, and the share of its land inside the district is shown under its name.",
  carry_info: "Usual for bills like theirs: how many would have got out of committee if their bills did as well as bills from earlier sessions sent to the same committees by members of the same party standing. A bill continued into the next session counts once, in the session it was introduced, with its newest status. Bill names: LIS's short title.",
  newest_info: "Their bills in their most recent session, newest bill number first. Names are LIS's short titles.",
  el_need: "",
  el_results_info: "Each bar is that race's share of the vote, 0–100%, with the tick at 50%; one scale for every race. Primary and general sit together under their year.",
  next_election: "Primary June 2027 · general Nov 2, 2027", next_general: "Nov 2, 2027",
};

export const VA_LEGISLATOR_PAGE: LegislatorPageWords = {
  text: {
    foot: "Every number in the body is public record: Census ACS 2020–24, Census 2024 maps, NCES, CMS; LIS bills, co-patrons and floor roll calls (2025–27). Elections are not loaded yet.",
    where: "Where it is in Virginia",
  },
  // no Virginia results source yet (owner 2026-12-20: keep the section and find one); every election year says so
  electionsNone: "Virginia election results are not loaded yet.",
  words: {
    lower: {
      ...shared, chamber: "House", district_label: "House District", district_abbr: "HD", title: "Delegate",
      seats_info: "From the House roster (LIS). Chairs are marked.",
      other_title: "Sen.", other_district: "Senate District", other_abbr: "SD", overlap_label: "Senate overlap",
      el_races: "every House race since they took office",
      el_district_info: "Next election: Virginia House members serve two-year terms, elected in odd years; the general is the first Tuesday after the first Monday in November.",
      el_years: "2025,2023,2021",
    },
    upper: {
      ...shared, chamber: "Senate", district_label: "Senate District", district_abbr: "SD", title: "Senator",
      seats_info: "From the Senate roster (LIS). Chairs are marked.",
      other_title: "Del.", other_district: "House District", other_abbr: "HD", overlap_label: "House overlap",
      el_races: "every Senate race since they took office",
      el_district_info: "Next election: Virginia senators serve four-year terms, elected in odd years (the last in 2023); the general is the first Tuesday after the first Monday in November.",
      el_years: "2023,2019,2015",
    },
  },
};

export const VA: StateConfig = {
  code: "VA",
  name: "Virginia",
  appName: "VA Bill Tracker",
  sourceName: "LIS",
  sourceLongName: "Virginia LIS",
  legislatureName: "the General Assembly",
  chambers: { H: "House", S: "Senate" },
  patronFullNames: true,   // LIS: "Joseph P. McNamara", "Rozia A. Henson, Jr."
  billIdPattern: /^[HS][BJR]\d+$/, // HB/SB/HJ/SJ/HR/SR + number
  billNumberForm: "spaced",   // the approved legislator page (v6/v7) writes "HB 1485"
  // The crossover-lane pipeline (data/derive.ts `Stage`): origin committee + floor, the crossover deadline, the
  // second chamber, the Governor. Same ids as Python states/va.py.
  stages: [
    { id: "prefiled", label: "Prefiled" },
    { id: "committee1", label: "Committee" },
    { id: "floor1", label: "Floor" },
    { id: "crossover", label: "Crossover", marker: true },
    { id: "committee2", label: "Committee" },
    { id: "floor2", label: "Floor" },
    { id: "governor", label: "Governor" },
  ],
  timezone: "America/New_York",
  sessionYears: 1,
  // A regular session in an odd year continues the even year's bills under the same numbers. Measured on Open States'
  // files, 2018 to 2027: 206, 385, 166, 405 and 443 numbers shared, always the same bill. A special session does not:
  // HB5001 (2020 special, then 2021) and HR601 (2024 special, then 2025) were two different bills, so it keeps its own.
  // ASSUMES LIS's code for a regular session is the year and a 1. If that breaks, the session gets its own span: last
  // year's stars stop showing but stay saved, and no star reaches another bill. va.regression.mjs holds the cases.
  billNumbering: (session) => {
    const y = /^(\d{4})1$/.exec(session)?.[1];
    return y ? `${+y - (+y % 2)}-${+y - (+y % 2) + 1}` : session;
  },
  oldStarsFrom: "2026-2027",
  crossoverBySession: {
    "20261": "2026-02-17", // 2026 Regular Session — Tue Feb 17 (last day to act in house of origin)
  },
  // Deterministic LIS bill-detail link (recovered shadow_v2.py:535) — no API, not brittle. Uses the DYNAMIC
  // 5-digit session code (never hardcode 20261).
  billUrl: (sessionCode, bill) => `https://lis.virginia.gov/bill-details/${sessionCode}/${bill}`,
  features: { calendar: true, timeline: true, warroom: true, predictions: true, committeeRoster: true, summaries: true, health: "full", calendarWorker: true },
  outsideChecks: [
    { cat: "Completeness", check: "workflow:completeness_tripwire.yml", label: "Completeness",
      proves: "no hidden meeting — every meeting on LIS's own calendar appears in our data" },
    { cat: "Accuracy", check: "workflow:accuracy_sentinel.yml", label: "Every meeting action has a time",
      proves: "no meeting action is missing its meeting time, and every action is sorted by LIS's own codes — re-checked from the live sheet daily" },
    { cat: "Stability", check: "workflow:sustainability_audit.yml", label: "Storage limits",
      proves: "the sheet stays under its size limits, its columns haven't changed, old rows are trimmed on time, and duplicates are removed the same way every run" },
  ],
  calendarNote: "",
  jobDaysUTC: [],
  // The chamber subway (owner 2026-11-02: one map, state differences as settings). Stage derived from LIS's own floor
  // and crossover fields (data/derive.ts furthestStage). Ended = outcome "dead": LIS's Failed flag, or a status of
  // tabled / left in committee / passed by indefinitely (states/va.py outcome_vocab); parked = carried over. Idle = no action for 31 days: in 2026,
  // 99 in 100 bills that went on to reach the Governor never sat quiet that long (median longest gap 15 d, max 40 d;
  // measured on tools/historical_cache/va/20261/HISTORY.CSV, 1,123 HB/SB). Resolutions are not drawn (counted).
  pipelineMap: {
    stations: ["prefiled", "committee1", "floor1", "committee2", "floor2"],
    otherChamber: ["committee2", "floor2"],
    mapBills: /^[HS]B\d/,
    idleDays: 31,
    governorOutcomes: ["signed", "awaiting_governor", "vetoed"],
    endedOutcomes: ["dead"],
    parkedOutcomes: ["carried_over"],
    stageSource: "derived",
    swapLabel: "Crossover",
    endedWord: "died",
    parkedWord: "carried over",
  },
  actionCodePrefix: /^[HS] /,
  intakeChecks: [],
  legislatorPage: VA_LEGISLATOR_PAGE,   // the approved legislator page's words (Member_Stats job, 2026-12-20)
};
