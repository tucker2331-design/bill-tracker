/**
 * Pipeline list order (data/drill_rules.ts; owner 2026-12-19, mockup v2).
 * Run:  node web/tools/ts2mjs.mjs web/src/data/drill_rules.ts /tmp/drill_rules.mjs \
 *         && node web/src/data/__tests__/drill.regression.mjs
 */
import { byCommitteeFor, groupDrill } from "/tmp/drill_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };
const row = (id, committee, latest, meets = null) => ({ item: id, id, committee, latest, meets });
const shape = (gs) => gs.map((g) => [g.kind, g.day ?? g.committee ?? null, g.items]);

console.log("which stops keep the committee grouping");
is("committee 1st", byCommitteeFor("at|committee1|Senate"), true);
is("committee 2nd", byCommitteeFor("at|committee2|House"), true);
is("a committee sub-list (stuck, carried over)", byCommitteeFor("sub|committee1|Senate|parked"), true);
is("all carried over", byCommitteeFor("tot|parked"), true);
is("prefiled / introduced", [byCommitteeFor("at|prefiled|House"), byCommitteeFor("at|introduced|House")], [false, false]);
is("floors", [byCommitteeFor("at|floor1|Senate"), byCommitteeFor("at|floor2|House")], [false, false]);
is("governor, law, vetoed", [byCommitteeFor("at|governor|House"), byCommitteeFor("out|signed"), byCommitteeFor("out|vetoed")], [false, false, false]);
is("all ended", byCommitteeFor("tot|ended"), false);

console.log("committee stop: agenda first, then the caller's committee order");
const c = groupDrill([
  row("SB9", "Senate Commerce", "2026-11-17"), row("SB838", "Senate Commerce", "2026-12-01", "2027-01-14"),
  row("SB10", "Senate Courts", "2026-11-17"), row("SB837", "Senate Courts", "2026-12-11", "2027-01-14"),
  row("SB2", "Senate Courts", "2026-11-17"), row("SB5", "Senate Finance", "2026-12-02", "2027-01-21"),
], true);
is("agenda days soonest first, then committees; an agenda bill is not listed again", shape(c), [
  ["agenda", "2027-01-14", ["SB837", "SB838"]], ["agenda", "2027-01-21", ["SB5"]],
  ["committee", "Senate Commerce", ["SB9"]], ["committee", "Senate Courts", ["SB10", "SB2"]],
]);
is("every bill appears exactly once", c.flatMap((g) => g.items).sort(), ["SB10", "SB2", "SB5", "SB837", "SB838", "SB9"]);

console.log("date stop: agenda first, then newest first");
const d = groupDrill([
  row("HB1534", "House · not yet in committee", "2026-10-16"), row("HB1538", "House · not yet in committee", "2026-12-18"),
  row("HB1541", "House · not yet in committee", "2026-12-18"), row("HB1532", "House · not yet in committee", null),
  row("HB1540", "House · not yet in committee", "2026-12-18"), row("HB1537", "House · not yet in committee", "2026-12-04"),
  row("HB1539", "House · not yet in committee", "2026-12-18", "2027-01-15"),
], false);
is("agenda, then latest-action days newest first, bill numbers in order, no date last", shape(d), [
  ["agenda", "2027-01-15", ["HB1539"]], ["date", "2026-12-18", ["HB1538", "HB1540", "HB1541"]],
  ["date", "2026-12-04", ["HB1537"]], ["date", "2026-10-16", ["HB1534"]], ["date", null, ["HB1532"]],
]);
is("numeric bill order (HB2 before HB10)", shape(groupDrill([row("HB10", "x", "2026-12-01"), row("HB2", "x", "2026-12-01")], false)),
  [["date", "2026-12-01", ["HB2", "HB10"]]]);
is("nothing on an agenda: no agenda group", groupDrill([row("HB1", "x", "2026-12-01")], false).some((g) => g.kind === "agenda"), false);
is("empty list", groupDrill([], true), []);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
