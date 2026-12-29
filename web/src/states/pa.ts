// Pennsylvania — its own site, built from the same code with VITE_STATE=PA (owner 2026-11-01). Mirrors the Python
// states/pa.py: two-year session, NO crossover, concurrence, adopted resolutions. test_states.py checks the two agree.
import type { LegislatorPageWords, StateConfig } from "./types";

// Pennsylvania's words for the approved legislator page (views/LegislatorV6.tsx). The approved demo was drawn for a PA
// House member, so these start from its own words (web/approved_designs/legislator_page/port.json `words`) and change
// only what the Member_Stats job (legislators/pa_job.py) reads differently from the demo's calibration corpus:
//   * bills from the two sessions shown, 2023–26 (the demo read 2009–26), so a first bill in 2023 reads "2023 or
//     earlier"; the usual rate for bills like theirs is measured on every earlier session read, back to 2019;
//   * bill names are the titles PA publishes (the demo used co-sponsorship memo titles, a file the job does not read);
//   * floor votes from Open States for 2025–26 only: its 2023–24 file names 35 voters with no person id, so that
//     session's votes are withheld (pa_history.MAX_VOTER_ID_MISSING) and no vote row is drawn for it.
// The words that name years (data_start, span, votes_source, carry_info) are also written by the job from the
// sessions it read (pa_job.page_words) and replace these on each page, so a new session needs no edit here.
// Kept in this file, not its own module: the state goldens transpile ONE file with no runtime imports
// (web/tools/ts2mjs.mjs). Election results: the Election_Results / District_Vote tabs (pa_elections.py, OpenElections).
const paShared = {
  state: "Pennsylvania", state_abbr: "PA",
  town: "township", towns: "townships", Town: "Township", town_head: "By township",
  data_start: "2023", span: "2023–26", votes_source: "Open States roll calls (2025–26)",
  towns_info: "Census ACS 2020–24 for each township. Where a township is only partly in the district, its numbers are for the whole township, and the share of its land inside the district is shown under its name.",
  carry_info: "Usual for bills like theirs: how many would have got out of committee if their bills did as well as earlier bills (from 2019 on) sent to the same committees by members of the same party standing. Bill names: the titles PA publishes.",
  newest_info: "Their bills this session, newest bill number first. Names are the titles PA publishes.",
  el_need: "",
  el_results_info: "Each bar is the winner's share of the vote, 0–100%, with the tick at 50%; one scale for every race. Primary and general sit together under their year; 2024 adds the presidential vote inside this district's lines, its bar the leading candidate's share on the same scale. Source: OpenElections' Pennsylvania files, compiled from each county's returns. A race counts only when every county of the district reported it; a race short a county says which, and one the source cannot split into people (the same person spelled two ways by two counties) says so instead of showing a number. Shown from 2022, when the current district map took effect.",
};

export const PA_LEGISLATOR_PAGE: LegislatorPageWords = {
  text: {
    foot: "Every number in the body is public record: Census ACS 2020–24, Census 2024 maps, NCES, CMS; PA bill history exports and sponsors; Open States floor roll calls. Elections: OpenElections' Pennsylvania files (county returns, 2022 on). Registered voters are not loaded yet.",
    where: "Where it is in Pennsylvania",
  },
  words: {
    lower: {
      ...paShared, chamber: "House", district_label: "House District", district_abbr: "HD",
      seats_info: "From the House roster feed. Chairs are marked.",
      other_title: "Sen.", other_district: "Senate District", other_abbr: "SD", overlap_label: "Senate overlap",
      el_races: "every House race since they took office",
      el_district_info: "Seat: from the last two general margins — close under 5 points, leans 5 to 10, safe over 10. President: the 2024 presidential vote inside this district's lines, each precinct counted in the district its own House race names (OpenElections, county returns). Registered voters by party: not in the source yet (the PA Department of State's registration statistics are behind a bot challenge). Next election: PA House members serve two-year terms; the general is the first Tuesday after the first Monday in November.",
      el_years: "2026,2024,2022",
      next_election: "Primary spring 2028 · general Nov 7, 2028", next_general: "Nov 7, 2028", title: "Representative",
    },
    upper: {
      ...paShared, chamber: "Senate", district_label: "Senate District", district_abbr: "SD", title: "Senator",
      seats_info: "From the Senate roster feed. Chairs are marked.",
      other_title: "Rep.", other_district: "House District", other_abbr: "HD", overlap_label: "House overlap",
      el_races: "every Senate race since they took office",
      el_district_info: "Seat: from the last two general margins — close under 5 points, leans 5 to 10, safe over 10. President: the 2024 presidential vote inside this district's lines, each precinct counted in the district its own Senate race names (OpenElections, county returns). Registered voters by party: not in the source yet (the PA Department of State's registration statistics are behind a bot challenge). Next election: PA senators serve four-year terms. Odd-numbered districts are elected in presidential years, even-numbered districts in the years between; the general is the first Tuesday after the first Monday in November.",
    },
  },
  // PA's committee-assignment feeds list nobody from sine die (Nov 30) until the new session names its committees
  // (measured 2026-12-01 → audit #178), so the roster tab can be written with no seat. The page then shows none and says so.
  // election results (data/legislator_elections.ts): OpenElections, from 2022, when the current district map took effect
  elections: { since: 2022 },
  rosterEmpty: "No committee seats are listed: PA's committee lists end with the session (Nov 30) and the new session's are not named yet.",
  // Senators serve four years and half the seats are elected each even year: the 25 odd-numbered districts with the
  // presidential election (2024, 2028), the 25 even-numbered between (2022, 2026). A district number that does not read
  // as a number gets no words (types.pageWords), so the page shows the older one rather than a guessed cycle.
  byParity: {
    upper: {
      odd: { el_years: "2024,2020,2016", next_election: "Primary spring 2028 · general Nov 7, 2028", next_general: "Nov 7, 2028" },
      even: { el_years: "2026,2022,2018", next_election: "Primary spring 2030 · general Nov 5, 2030", next_general: "Nov 5, 2030" },
    },
  },
};

export const PA: StateConfig = {
  code: "PA",
  name: "Pennsylvania",
  appName: "PA Bill Tracker",
  sourceName: "PA General Assembly",
  sourceLongName: "the Pennsylvania General Assembly (LDPC bulk feeds)",
  legislatureName: "the General Assembly",
  chambers: { H: "House", S: "Senate" },
  billIdPattern: /^[HS][BR]\d+$/,
  billNumberForm: "spaced",   // the PA legislator page writes "HB 1977"
  stages: [
    { id: "introduced", label: "Introduced" },
    { id: "committee1", label: "Committee" },
    { id: "floor1", label: "Floor" },
    { id: "committee2", label: "Committee" },
    { id: "floor2", label: "Floor" },
    { id: "concurrence", label: "Concurrence / enrolment" },
    { id: "governor", label: "Governor" },
    { id: "law", label: "Law" },
    { id: "adopted", label: "Adopted" },
  ],
  timezone: "America/New_York",
  sessionYears: 2,
  crossoverBySession: {},
  // robots.txt protects /legislation/bills/* and no page URL is verified, so no per-bill link is guessed.
  billUrl: () => "",
  features: { calendar: true, timeline: true, warroom: true, predictions: false, committeeRoster: true, summaries: false, health: "full", calendarWorker: false },
  // Written for when the owner turns predictions on; nothing reads it while features.predictions is false.
  memberCalls: {
    evidence: [["mpat", "this sponsor's bills"], ["mroom", "this committee"], ["msubj", "changes to this law"]],
    note: "How each member would vote if this committee takes the bill up. Most bills never get a committee vote. It says yes or can't call, never no: on past votes its no calls were wrong too often.",
    rule: "yes only when the chance is at least 81 in 100, otherwise can't call. It never calls a no: on past votes those calls were wrong too often. The other party is not called on spending bills, or in a chamber's first 25 committee votes after it changes hands.",
    cardNote: ", if the committee votes",
    callsNo: false, readPerBill: true, leavesOutNone: true,
  },
  legislatorPage: PA_LEGISLATOR_PAGE,   // the approved legislator page's words (Member_Stats job, 2026-12-20)
  // Outside checks (2026-12-15): a job that is not the bill job re-reads the source and compares the published sheet.
  outsideChecks: [
    { cat: "Accuracy", check: "check:accuracy", label: "Accuracy check", proves: "every published title, sponsor and action is in the source" },
    { cat: "Completeness", check: "check:completeness", label: "Completeness check", proves: "every source bill and action is published" },
    { cat: "Stability", check: "check:stability", label: "Stability check", proves: "header, no duplicate bills, payload readable, room under the cell limit" },
    // feed_liveness.py: our copy matching a frozen source passes the three above, so this asks whether the source
    // itself is still publishing (its own stamp under 2 days old). 2026-12-20.
    { cat: "Freshness", check: "check:liveness", label: "Liveness check", proves: "the source itself is still publishing (its own stamp is under 2 days old)" },
  ],
  actionCodePrefix: null,
  jobDaysUTC: [1, 2, 3, 4, 5],
  // The chamber subway (owner 2026-11-02). Concurrence is drawn back on the first chamber's track: an amended bill
  // returns there for agreement. No deadline; resolutions end in one chamber and are not drawn. The Governor forks to
  // law / waiting / vetoed: PA's veto verbs were mapped 2026-12-15 from its own 2009-2023 exports (states/pa_adapter).
  pipelineMap: {
    stations: ["introduced", "committee1", "floor1", "committee2", "floor2", "concurrence"],
    otherChamber: ["committee2", "floor2"],
    mapBills: /^[HS]B\d/,
    idleDays: 365,
    governorOutcomes: ["signed", "awaiting_governor", "vetoed"],
    endedOutcomes: [],
    parkedOutcomes: [],
    stageSource: "pipeline",
    swapLabel: "to the other chamber",
    endedWord: "defeated",
    parkedWord: "parked",
  },   // pa_bill_tracker.yml: cron "23 * * * 1-5" (hourly, weekdays, UTC)
  // PA publishes no feed of FUTURE session days (2026-11-01), so a session day is shown once the export records it.
  calendarNote: "Committee meetings come from the PA General Assembly's committee schedules. Session days are shown "
    + "once they have happened, from the floor actions in the bill history: no future list of session days is published.",
  intakeChecks: [
    { key: "verbs_unclassified", label: "Actions with an action type we do not recognise", limit: 0, cat: "Accuracy" },
    { key: "action_dates_unreadable", label: "Actions with an unreadable date", limit: 0, cat: "Accuracy" },
    { key: "schedule_bill_refs_unmatched", label: "Committee agenda entries naming no known bill", limit: 0, cat: "Completeness" },
    { key: "schedule_dates_unreadable", label: "Committee meetings with an unreadable date", limit: 0, cat: "Completeness" },
    { key: "bills_committee_without_roster", label: "Bills whose committee has no published member list", limit: 0, cat: "Completeness" },
    // CENSUS checks (case law #155): each "unlabelled" bucket holds only what the source leaves unlabelled
    { key: "action_where_unknown", label: "Bill actions with no chamber", limit: 0, cat: "Completeness" },
    { key: "action_short_from_full_unexplained", label: "What's new lines kept as PA wrote them, for no listed reason", limit: 0, cat: "Completeness" },
    { key: "calendar_committee_not_in_roster", label: "Calendar meetings of a House or Senate committee we cannot name", limit: 0, cat: "Completeness" },
    { key: "calendar_no_bills_not_from_source", label: "Meetings shown with no bills although PA lists some", limit: 0, cat: "Accuracy" },
    { key: "links_rejected", label: "Bill documents linked to a site we do not recognise (not shown)", limit: 0, cat: "Accuracy" },
    // The Open States member list the job matches sponsors against (states/members.py). Missing = every sponsor id blank.
    { key: "members_directory_missing", label: "Member list unavailable (sponsor names not linked)", limit: 0, cat: "Completeness" },
    // The publish breaker (publish_breaker.py): runs in a row the bill list was NOT replaced because it shrank within its session.
    { key: "publish_held_runs", label: "Runs held back: the bill list shrank within its session", limit: 0, cat: "Accuracy" },
  ],
};
