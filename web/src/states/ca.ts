// California — its own site, built from the same code with VITE_STATE=CA. Mirrors the Python states/ca.py: two-year
// session, a house-of-origin deadline (the crossover marker), chaptering or veto, the Assembly shown as a label.
// Data: Legislative Counsel's pubinfo bulk database (public domain, Gov. Code §10248.5), refreshed DAILY.
import type { StateConfig } from "./types";

export const CA: StateConfig = {
  code: "CA",
  name: "California",
  appName: "CA Bill Tracker",
  sourceName: "California Legislature (Legislative Counsel pubinfo)",
  sourceLongName: "the California Legislature (Legislative Counsel's pubinfo database)",
  legislatureName: "the Legislature",
  chambers: { A: "House", S: "Senate", H: "House" },
  chamberLabels: { House: "Assembly", Senate: "Senate" },
  sourceMinIntervalHours: 24,   // Legislative Counsel publishes pubinfo once a day
  // pubinfo has no committee membership: Open States' public-domain (CC0) people data, from the chambers' own pages
  rosterSourceName: "Open States",
  billIdPattern: /^(AB|SB|ACA|SCA|ACR|SCR|AJR|SJR|HR|SR)\d+$/,
  billNumberForm: "joined",   // not yet decided for California: shown as stored until its pages are designed
  stages: [
    { id: "introduced", label: "Introduced" },
    { id: "committee1", label: "Committee" },
    { id: "floor1", label: "Floor" },
    { id: "crossover", label: "House of origin deadline", marker: true },
    { id: "committee2", label: "Committee" },
    { id: "floor2", label: "Floor" },
    { id: "concurrence", label: "Concurrence / enrollment" },
    { id: "governor", label: "Governor" },
    { id: "law", label: "Chaptered" },
    { id: "adopted", label: "Adopted" },
  ],
  timezone: "America/Los_Angeles",
  sessionYears: 2,
  crossoverBySession: {},
  // leginfo bill pages sit behind a bot challenge and are never fetched; no per-bill link is guessed.
  billUrl: () => "",
  features: { calendar: true, timeline: true, warroom: true, predictions: false, committeeRoster: true, summaries: false, health: "full", calendarWorker: false },
  memberCalls: {
    evidence: [["mpat", "this author's bills"], ["mroom", "this room"], ["sim", "similar bills"], ["msubj", "this subject"]],
    rule: "yes or no only when the chance is at least 81 in 100 either way, otherwise can't call.",
    note: "", cardNote: "", callsNo: true, readPerBill: false, leavesOutNone: false,
  },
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
  jobDaysUTC: [0, 1, 2, 3, 4, 5, 6],
  pipelineMap: {
    stations: ["introduced", "committee1", "floor1", "committee2", "floor2", "concurrence"],
    otherChamber: ["committee2", "floor2"],
    mapBills: /^(AB|SB)\d/,
    idleDays: 365,
    governorOutcomes: ["signed", "vetoed", "awaiting_governor"],
    endedOutcomes: ["dead"],
    parkedOutcomes: [],
    stageSource: "pipeline",
    swapLabel: "House of origin deadline",
    endedWord: "died",
    parkedWord: "parked",
  },
  calendarNote: "Committee hearings and floor sessions come from the Legislature's daily data file, with each bill's vote. "
    + "A floor session lists the bills voted on once it has happened; upcoming floor agendas are not listed.",
  intakeChecks: [
    { key: "end_status_unclassified", label: "Actions with a status we do not recognise", limit: 0, cat: "Accuracy" },
    { key: "rows_with_wrong_field_count_total", label: "Source rows we could not read", limit: 0, cat: "Completeness" },
    { key: "committee_house_prefix_disagrees", label: "Committees whose code and history name different houses", limit: 0, cat: "Accuracy" },
    { key: "calendar_floor_desc_unclassified", label: "Floor sessions of a kind we do not recognise", limit: 0, cat: "Accuracy" },
    { key: "calendar_slot_code_unknown", label: "Calendar meetings at a place we cannot name", limit: 0, cat: "Completeness" },
    { key: "calendar_agenda_bills_unmatched", label: "Hearing bills not in the bill list", limit: 0, cat: "Completeness" },
    { key: "calendar_hearings_without_agenda", label: "Hearings with no meeting time in the source", limit: 0, cat: "Completeness" },
    { key: "bills_committee_without_roster", label: "Bills whose committee has no member list", limit: 0, cat: "Completeness" },
    { key: "roster_files_unreadable", label: "Member-list files we could not read", limit: 0, cat: "Completeness" },
    { key: "action_where_unknown", label: "Bill actions at a place we cannot name", limit: 0, cat: "Completeness" },
    { key: "titles_blank", label: "Bills with no subject line in the source (House and Senate resolutions)", limit: 300, cat: "Completeness" },
    // The Open States member list the job matches sponsors against (states/members.py). Missing = every sponsor id blank.
    { key: "members_directory_missing", label: "Member list unavailable (sponsor names not linked)", limit: 0, cat: "Completeness" },
    // The publish breaker (publish_breaker.py): runs in a row the bill list was NOT replaced because it shrank within its session.
    { key: "publish_held_runs", label: "Runs held back: the bill list shrank within its session", limit: 0, cat: "Accuracy" },
  ],
};
