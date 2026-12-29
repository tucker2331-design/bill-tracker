/** The legislator page's elections block (web/src/data/legislator_elections.ts). Real rows: PA House 168 from the
 *  Election_Results and District_Vote tabs, the rows the approved v9 demo's EL was built from (its numbers must come
 *  back exactly). */
import fs from "node:fs";
import { buildElections, noElections, rowsOf, RESULTS_HEADER, DISTRICT_HEADER } from "/tmp/legislator_elections.mjs";
let pass = 0, fail = 0;
const ok = (n, c, why = "") => { console.log(`  ${c ? "ok  " : "FAIL"} ${n}${c ? "" : " — " + why}`); c ? pass++ : fail++; };

const f = JSON.parse(fs.readFileSync("web/src/data/__tests__/el_hd168.json", "utf8"));
const results = rowsOf(f.results, RESULTS_HEADER), district = rowsOf(f.district, DISTRICT_HEADER);
ok("the tabs' headers are read", results && district && results.length === 12 && district.length === 1);
const el = buildElections({ results, district, chamber: "House", seat: "168", years: ["2026", "2024", "2022"], since: 2022 });
// the approved demo's EL (v10.html), apart from the hole wording (the tab does not carry the job's reason)
const g = (y) => el.races[y].general;
ok("2022 general: the demo's numbers", JSON.stringify(g("2022")) === '{"share":0.5605,"margin":0.1211,"unopposed":false}', JSON.stringify(g("2022")));
ok("2026 general: the demo's numbers", JSON.stringify(g("2026")) === '{"share":0.6635,"margin":0.3282,"unopposed":false}', JSON.stringify(g("2026")));
ok("an unopposed primary", JSON.stringify(el.races["2022"].primary) === '{"share":1,"margin":1,"unopposed":true}');
ok("a race the job did not reconcile is a hole, never a number", "hole" in el.races["2024"].primary && "hole" in el.races["2026"].primary);
ok("seat from the last two complete generals", el.seat === "safe — won by 33 and 16 pts", el.seat);
ok("president inside the district", Math.abs(el.president.d - 0.5961281876998212) < 1e-12 && el.president.complete === true);
ok("a district number written with leading zeros still matches",
  JSON.stringify(buildElections({ results, district, chamber: "House", seat: "0168", years: ["2022"], since: 2022 }).races) === JSON.stringify({ 2022: el.races["2022"] }));
ok("years before the source's map are left out", !("2020" in buildElections({ results, district, chamber: "House", seat: "168", years: ["2022", "2020"], since: 2022 }).races));
ok("the other chamber's rows are never read", buildElections({ results, district, chamber: "Senate", seat: "168", years: ["2022"], since: 2022 }).races["2022"].general === null);
const one = buildElections({ results: results.filter((r) => !r.Date.startsWith("2026")), district, chamber: "House", seat: "168", years: ["2026", "2024", "2022"], since: 2022 });
ok("a year with no row: no race (the page says 'no race in the source')", one.races["2026"].general === null);
const part = results.map((r) => (r.Date.startsWith("2026") && r.Stage === "general" ? { ...r, Complete: "N", "Missing Counties": "PHILADELPHIA" } : r));
const p = buildElections({ results: part, district, chamber: "House", seat: "168", years: ["2026", "2024", "2022"], since: 2022 });
ok("a race short a county names it", p.races["2026"].general.partial === "Philadelphia County missing", JSON.stringify(p.races["2026"].general));
ok("a partial general does not count toward the seat", p.seat === "safe — won by 16 and 12 pts", p.seat);
const close = results.map((r) => (r.Date.startsWith("2026") && r.Stage === "general" && r.Rank === "1" ? { ...r, Margin: "0.046" } : r));
ok("a 4.6-point margin is close (classified before rounding)", buildElections({ results: close, district, chamber: "House", seat: "168", years: ["2026", "2024", "2022"], since: 2022 }).seat.startsWith("close — won by 5 "));
ok("a lettered seat is never matched by its number", buildElections({ results: results.map((r) => ({ ...r, District: "168A" })), district, chamber: "House", seat: "168B", years: ["2022"], since: 2022 }).races["2022"].general === null);
ok("another tab's rows (gviz's missing-tab answer) are not results", rowsOf([["Bill", "Title"], ["HB 1", "x"]], RESULTS_HEADER) === null);
const none = noElections(["2025", "2023"], "VA results not loaded yet");
ok("no source: every year a hole that says so", none.races["2025"].general.hole === "VA results not loaded yet" && none.president === null && none.seat.includes("not loaded"));
ok("no source: the page is given one sentence to say it once", none.none === "VA results not loaded yet" && p.none === undefined);
ok("not loaded yet is not a failure; a source that did not answer is", none.failed === false && noElections(["2025"], "x", true).failed === true);
ok("no source: the seat line is escaped", !noElections(["2025"], "<b>x").seat.includes("<b>"));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
