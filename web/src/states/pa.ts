// Pennsylvania — its own site, built from the same code with VITE_STATE=PA (owner 2026-11-01). Mirrors the Python
// states/pa.py: two-year session, NO crossover, concurrence, adopted resolutions. test_states.py checks the two agree.
import type { StateConfig } from "./types";

export const PA: StateConfig = {
  code: "PA",
  name: "Pennsylvania",
  appName: "PA Bill Tracker",
  sourceName: "PA General Assembly",
  sourceLongName: "the Pennsylvania General Assembly (LDPC bulk feeds)",
  legislatureName: "the General Assembly",
  chambers: { H: "House", S: "Senate" },
  billIdPattern: /^[HS][BR]\d+$/,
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
  sessionYears: 2,
  crossoverBySession: {},
  // robots.txt protects /legislation/bills/* and no page URL is verified, so no per-bill link is guessed.
  billUrl: () => "",
  features: { calendar: true, timeline: true, warroom: true, predictions: false, committeeRoster: true, summaries: false, health: "full", calendarWorker: false },
  // Outside checks (2026-12-15): a job that is not the bill job re-reads the source and compares the published sheet.
  outsideChecks: [
    { cat: "Accuracy", check: "check:accuracy", label: "Accuracy check", proves: "every published title, sponsor and action is in the source" },
    { cat: "Completeness", check: "check:completeness", label: "Completeness check", proves: "every source bill and action is published" },
    { cat: "Stability", check: "check:stability", label: "Stability check", proves: "header, no duplicate bills, payload readable, room under the cell limit" },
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
