/** Dates and unreadable cells on a bill's row (web/src/data/bill_rules.ts). PA rows copied from the live tab, 2026-12-29. */
import { nextUpcoming, happenedOnItsDate, readCell, isObject } from "/tmp/bill_rules.mjs";
let bad = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w); if (!ok) bad++;
  console.log(ok ? "ok  " : "FAIL", n, ok ? "" : `got ${JSON.stringify(g)} want ${JSON.stringify(w)}`); };
const key = (s) => (/^\d{4}-\d\d-\d\d$/.test(s) ? s : "");
const m = (date) => ({ date, committee: "House Finance" });

is("a meeting already over is not the next one", nextUpcoming([m("2027-01-19"), m("2027-01-26")], "2027-01-20", key)?.date, "2027-01-26");
is("today's meeting still counts", nextUpcoming([m("2027-01-20")], "2027-01-20", key)?.date, "2027-01-20");
is("only past meetings: none", nextUpcoming([m("2027-01-19")], "2027-01-20", key), null);
is("the order written does not matter", nextUpcoming([m("2027-02-02"), m("2027-01-26")], "2027-01-20", key)?.date, "2027-01-26");
is("an unreadable date is never the next meeting", nextUpcoming([m("soon"), m("2027-01-26")], "2027-01-20", key)?.date, "2027-01-26");

is("a journal page note filed in December is not December's news",
  happenedOnItsDate({ action: "(Remarks see House Journal Page 925-927), June 3, 2026", date: "2026-12-17", filed_later: true }), false);
is("an ordinary action is", happenedOnItsDate({ action: "Referred to FINANCE", date: "2026-12-09" }), true);

is("a readable list", readCell('[{"action":"a"}]', [], Array.isArray), { value: [{ action: "a" }], bad: false });
is("an empty cell is empty, not a fault", readCell("", [], Array.isArray), { value: [], bad: false });
is("a cut-off cell is a fault, never 'none'", readCell('[{"action":"a"', [], Array.isArray), { value: [], bad: true });
is("the wrong shape is a fault", readCell('"x"', [], Array.isArray).bad, true);
is("a list where a record belongs is a fault", readCell("[]", {}, isObject).bad, true);
process.exit(bad ? 1 : 0);
