/**
 * Pennsylvania's site config (owner 2026-11-01): the screens it offers and the facts it must NOT inherit from Virginia.
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/states/pa.ts /tmp/pa_state.mjs && node web/tools/ts2mjs.mjs web/src/states/va.ts /tmp/va_state.mjs \
 *         && node web/src/states/__tests__/pa.regression.mjs
 */
import { PA } from "/tmp/pa_state.mjs";
import { VA } from "/tmp/va_state.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

is("PA screens: Calendar; War Room without vote predictions, with committee rosters; the chamber subway; full Health without the calendar worker (2026-12-15)",
   PA.features, { calendar: true, timeline: true, warroom: true, predictions: false, committeeRoster: true, summaries: false, health: "full", calendarWorker: false });
is("VA screens unchanged: everything on incl. predictions, no roster section, full Health",
   VA.features, { calendar: true, timeline: true, warroom: true, predictions: true, committeeRoster: false, summaries: true, health: "full", calendarWorker: true });
is("PA's calendar says future session days are not published; VA has no note",
   [/no future list of session days is published/.test(PA.calendarNote), VA.calendarNote], [true, ""]);
is("PA's subway: concurrence back on the first chamber; resolutions not drawn; the Governor forks to law, waiting and vetoed (veto verbs mapped 2026-12-15)",
   [PA.pipelineMap.otherChamber, PA.pipelineMap.mapBills.test("HB20"), PA.pipelineMap.mapBills.test("HR1"), PA.pipelineMap.governorOutcomes],
   [["committee2", "floor2"], true, false, ["signed", "awaiting_governor", "vetoed"]]);
is("one map, two settings: PA vs VA words, sources and the first track change",
   [PA.pipelineMap.stageSource, VA.pipelineMap.stageSource, PA.pipelineMap.swapLabel, VA.pipelineMap.swapLabel,
    PA.pipelineMap.endedWord, VA.pipelineMap.endedWord, PA.pipelineMap.parkedWord, VA.pipelineMap.parkedWord],
   ["pipeline", "derived", "to the other chamber", "Crossover", "defeated", "died", "parked", "carried over"]);
is("VA: dead ends a bill, carried over parks it, the Governor forks three ways, idle after 31 days (measured)",
   [VA.pipelineMap.endedOutcomes, VA.pipelineMap.parkedOutcomes, VA.pipelineMap.governorOutcomes, VA.pipelineMap.idleDays],
   [["dead"], ["carried_over"], ["signed", "awaiting_governor", "vetoed"], 31]);
is("VA stations are its derived stages, second chamber on the other track",
   [VA.pipelineMap.stations, VA.pipelineMap.otherChamber], [["prefiled", "committee1", "floor1", "committee2", "floor2"], ["committee2", "floor2"]]);
is("PA has no crossover stage or dates", [PA.stages.some((s) => s.id === "crossover"), PA.crossoverBySession], [false, {}]);
is("PA two-year session", PA.sessionYears, 2);
is("PA links no per-bill page (robots-protected, unverified)", PA.billUrl("2025_0", "HB17"), "");
is("PA product name", PA.appName, "PA Bill Tracker");
is("PA bill ids", ["HB17", "SR398", "HJ1", "XB1"].map((b) => PA.billIdPattern.test(b)), [true, true, false, false]);
is("PA intake checks are its own keys", PA.intakeChecks.map((c) => c.key),
   ["verbs_unclassified", "action_dates_unreadable", "schedule_bill_refs_unmatched", "schedule_dates_unreadable",
    "bills_committee_without_roster", "action_where_unknown", "action_short_from_full_unexplained",
    "calendar_committee_not_in_roster", "calendar_no_bills_not_from_source", "links_rejected", "members_directory_missing", "publish_held_runs"]);
is("VA has no intake checks (its Health is the full one)", VA.intakeChecks, []);
is("outside checks: PA reads its own Check_Results rows, one per category",
   PA.outsideChecks.map((g) => [g.cat, g.check]),
   [["Accuracy", "check:accuracy"], ["Completeness", "check:completeness"], ["Stability", "check:stability"]]);
is("VA's outside checks are unchanged: its three guard workflows",
   VA.outsideChecks.map((g) => [g.cat, g.check]),
   [["Completeness", "workflow:completeness_tripwire.yml"], ["Accuracy", "workflow:accuracy_sentinel.yml"],
    ["Stability", "workflow:sustainability_audit.yml"]]);

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
