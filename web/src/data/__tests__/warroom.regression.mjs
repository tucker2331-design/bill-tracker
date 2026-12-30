/**
 * War Room list rules — groups, the order inside them, and reading the served calls tab.
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/data/warroom_rules.ts /tmp/warroom_rules.mjs \
 *         && node web/src/data/__tests__/warroom.regression.mjs
 */
import { parseCallsGrid, callsFor, groupOf, sortGroup, dateKeyOf, CALLS_HEADER, laneBills, dayCount, daySlots, testWords, parseCountsGrid, billQuery, memberList, listsAge, NO_LIST } from "/tmp/warroom_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

// ---- groups (today = Mon 2 Feb 2026)
const T = "2026-02-02";
is("decided wins over a calendar date", groupOf("signed", "2026-02-03", T), "decided");
is("carried over is decided", groupOf("carried_over", "", T), "decided");
is("an adopted resolution is decided (PA, Codex #258)", groupOf("adopted", "", T), "decided");
is("hearing tomorrow -> next 7 days", groupOf("in_progress", "2026-02-03", T), "next7");
is("hearing in exactly 7 days -> next 7 days", groupOf("in_progress", "2026-02-09", T), "next7");
is("hearing in 8 days -> scheduled later", groupOf("in_progress", "2026-02-10", T), "later");
is("M/D/YYYY reads the same", groupOf("in_progress", "2/3/2026", T), "next7");
is("no date -> nothing scheduled", groupOf("in_progress", "", T), "none");
is("a date in the past -> nothing scheduled", groupOf("in_progress", "2026-01-30", T), "none");
is("awaiting the Governor has no next room", groupOf("awaiting_governor", "", T), "none");
is("unreadable date -> empty key", dateKeyOf("next week"), "");

// ---- order inside a group with a next room: most yes still needed, then most no, then most can't call
const c = (yesNeeded, calledYes, calledNo, cantCall) => ({ yesNeeded, calledYes, calledNo, cantCall });
const items = [
  { bill: "HB10", calls: c(3, 3, 0, 2) },   // already has enough called yes -> needs 0 -> bottom
  { bill: "HB2", calls: c(6, 1, 4, 6) },    // needs 5
  { bill: "HB3", calls: c(6, 1, 2, 8) },    // needs 5, fewer no than HB2
  { bill: "HB4", calls: c(6, 1, 2, 9) },    // needs 5, same no as HB3, more can't call
  { bill: "HB5", calls: null },             // no member data: after the ranked ones
  { bill: "HB1", calls: null },
];
is("least likely to pass first", sortGroup(items, "next7").map((x) => x.bill), ["HB2", "HB4", "HB3", "HB10", "HB1", "HB5"]);
is("nothing scheduled keeps bill-number order", sortGroup(items, "none").map((x) => x.bill),
   ["HB1", "HB2", "HB3", "HB4", "HB5", "HB10"]);

// ---- the served tab
const head = [...CALLS_HEADER, "", JSON.stringify({ mode: "replay", test_year: 2026, call_edge: 0.31, ballots: 5, called: 3,
  called_right: 2, cant_call: 2, bills: 1, generated_utc: "2026-10-29T22:00:00Z" })];
const mem = JSON.stringify([
  { who: "Tran", party: "D", p: 0.95, call: "yes", actual: "yes", ev: { mpat: [61, 62] } },
  { who: "A", party: "D", p: .9, call: "yes", actual: "yes", ev: {} },
  { who: "B", party: "D", p: .9, call: "yes", actual: "yes", ev: {} },
  { who: "C", party: "R", p: .1, call: "no", actual: "no", ev: {} },
  { who: "D", party: "R", p: .5, call: "cant_call", actual: "no", ev: {} },
]);
const grid = [head, ["HB1515", "2026", "Rules", "2026-02-06", "5", "3", "3", "1", "1", "3", mem], ["", "", ""]];
const r = parseCallsGrid(grid);
is("tab parses", r.status, "ok");
is("summary read from M1", r.summary && [r.summary.called, r.summary.calledRight], [3, 2]);
is("2026 regular session maps to 20261", callsFor(r.byBill, "HB1515", "20261")?.yesNeeded, 3);
is("a special session never borrows regular calls", callsFor(r.byBill, "HB1515", "20262"), null);
is("evidence survives as k-of-n", callsFor(r.byBill, "HB1515", "20261").members[0].ev.mpat, [61, 62]);
is("wrong sheet (gviz served another tab) -> unavailable", parseCallsGrid([["Date", "Time"], ["x", "y"]]).status, "unavailable");
is("unreadable members JSON -> that bill has no calls", parseCallsGrid([head, ["HB2", "2026", "", "", "1", "1", "0", "0", "1", "0", "{oops"]]).byBill.size, 0);

// Malformed probabilities and count drift must withhold the entire bill, never silently drop a member.
const corrupt = (change) => { const row = [...grid[1]]; const people = JSON.parse(row[10]); change(row, people);
  row[10] = JSON.stringify(people); return parseCallsGrid([head, row]).byBill.size; };
is("null probability is not zero", corrupt((_r, m) => { m[0].p = null; }), 0);
is("out-of-range probability rejected", corrupt((_r, m) => { m[0].p = 1.1; }), 0);
is("numeric string probability rejected", corrupt((_r, m) => { m[0].p = "0.95"; }), 0);
is("duplicate member rejected", corrupt((_r, m) => { m[1].who = m[0].who; }), 0);
is("count/member disagreement rejected", corrupt((r) => { r[6] = "4"; }), 0);
is("partial numeric count rejected", corrupt((r) => { r[4] = "5 people"; }), 0);
is("impossible evidence rejected", corrupt((_r, m) => { m[0].ev.mpat = [63, 62]; }), 0);
is("duplicate bill/session withheld", parseCallsGrid([head, grid[1], grid[1]]).byBill.size, 0);
const badDuplicate = [...grid[1]]; badDuplicate[10] = "{bad";
is("malformed duplicate cannot leave a competing valid row", parseCallsGrid([head, grid[1], badDuplicate]).byBill.size, 0);

// ── the lanes (owner-approved 2026-12-21) ──
const lb = (bill, chamber, next, outcome = "in_progress", calls = null) => ({ bill, chamber, outcome, next, calls });
const cl = (need, yes) => ({ yesNeeded: need, calledYes: yes, calledNo: 0, cantCall: 0, ballots: 22 });
const L = laneBills([
  lb("HB 9", "House", "2027-01-15"), lb("HB 2", "House", "2027-01-13", "in_progress", cl(12, 11)), lb("HB 3", "House", "2027-01-13", "in_progress", cl(12, 2)),
  lb("HB 4", "House", ""), lb("HB 1", "House", "2026-12-01"), lb("SB 5", "Senate", "1/14/2027"), lb("HB 7", "Senate", "2027-01-14"),
  lb("SB 1", "Senate", "", "dead"), lb("HR 1", "", ""),
], "2027-01-10");
is("hearing set: earliest day first, same day least likely first", L.House.set.map((x) => x.bill), ["HB 3", "HB 2", "HB 9"]);
is("no hearing yet: none, or a past date; bill-number order", L.House.none.map((x) => x.bill), ["HB 1", "HB 4"]);
is("a crossed-over bill sits in the lane it is in now", L.Senate.set.map((x) => x.bill), ["HB 7", "SB 5"]);
is("decided bills leave the lanes", L.decided.map((x) => x.bill), ["SB 1"]);
is("a bill with no chamber is listed, never dropped", L.other.map((x) => x.bill), ["HR 1"]);
is("a day: each bill once, meetings that list a bill", dayCount([{ bills: [{ bill: "HB1" }, { bill: "HB2" }] }, { bills: [{ bill: "HB1" }] }, { bills: [] }]), { bills: ["HB1", "HB2"], meetings: 2 });

// ---- a clicked day as a timeline (owner 2026-12-21, option B)
const mt = (committee, chamber, time, minutes, bills, unresolved = false) => ({ committee, chamber, time, minutes, unresolved, bills: bills.map((bill) => ({ bill })) });
const slots = daySlots([
  mt("Senate Local Government", "Senate", "2:00 PM", 840, ["SB839"]),
  mt("House Courts of Justice", "House", "9:00 AM", 540, ["HB1538"]),
  mt("Senate Judiciary", "Senate", "9:00 AM", 540, ["SB840"]),
  mt("House Education", "House", "9:00 AM", 540, ["HB1534"]),
  mt("Senate Convenes", "Senate", "12:00 PM", 720, []),
  mt("Joint Rules", null, "8:00 AM", 480, ["HJ1"]),
  mt("Senate Finance", "Senate", "Time unresolved", 9999, ["SB900"], true),
]);
is("timeline: unresolved first, then morning first; no-bill meetings left out",
  slots.map((x) => x.time), ["Time unresolved", "8:00 AM", "9:00 AM", "2:00 PM"]);
is("timeline: same hour, opposite chambers side by side", [slots[2].House.length, slots[2].Senate.length], [2, 1]);
is("timeline: same chamber, same hour stack (option B), by name", slots[2].House.map((m) => m.committee), ["House Courts of Justice", "House Education"]);
is("timeline: a joint meeting is kept, across both", slots[1].both.map((m) => m.committee), ["Joint Rules"]);

is("the test line says what was tested, and that earlier calls do worse",
  testWords({ mode: "replay", testYear: 2026, testLabel: "2026", callEdge: 0.31, ballots: 22163, called: 14092, calledRight: 13393, cantCall: 8071, bills: 1989, generatedUtc: "" }),
  "Tested on 2026, the evening before each vote: calls were right 13,393 of 14,092; 8,071 of 22,163 votes were can't call. Calls made further ahead are right less often.");
is("a header with rows folded into it (gviz, all-text tab) is refused, not half read",
  parseCallsGrid([CALLS_HEADER.map((h) => `${h} HB1 HB2`)]).status, "unavailable");

// ---- a tab too big to load whole (Pennsylvania): the list reads counts, a bill page reads its own row
const S = JSON.stringify({ mode: "live", test_year: 2025, test_label: "2025 and 2026", call_edge: 0.31, ballots: 5, called: 3, called_right: 2, cant_call: 2, bills: 1 });
const cHead = [...CALLS_HEADER.slice(0, 10), S];
const row = ["HB20", "2027", "House HEALTH", "", "26", "14", "14", "0", "12", "0", ""];
const cg = parseCountsGrid([cHead, row, ["", "", ""], ["HB21", "2027", "House HEALTH", "", "26", "14", "14", "0", "11", "0", ""], ["HB22", "2027", "House HEALTH", "", "", "14", "14", "0", "12", "0", ""]]);
is("counts tab parses, and a row whose counts don't add up or are missing is withheld", [cg.status, cg.byBill.size], ["ok", 1]);
is("Pennsylvania's regular session code finds its row", callsFor(cg.byBill, "HB20", "2027_0")?.calledYes, 14);
is("Pennsylvania's special session never borrows it", callsFor(cg.byBill, "HB20", "2027_1"), null);
is("the wrong tab is refused", parseCountsGrid([["Date"], ["x"]]).status, "unavailable");
is("a two-year test names both years", testWords(cg.summary).startsWith("Tested on 2025 and 2026, "), true);
is("a bill number can't break out of the query", billQuery("HB1' or A != '"), "select * where A = 'HB1A'");

// ── every way to have no list says its own thing, and a forecast never looks like a vote (owner's standard test, 2026-12-29) ──
const st = (over = {}) => JSON.stringify({ session: "2026", checked_utc: "2026-02-05T10:00:00Z", none: { no_committee_yet: "HB1 HB2", role_not_recognised: "HB3", new_reason: "HB4" }, waiting: "", late: "", ...over });
const load = (cell, rows = [grid[1]]) => parseCallsGrid([[...CALLS_HEADER, "", head[12], cell], ...rows]);
const bl = (bill, over = {}) => ({ bill, outcome: "in_progress", lastCommittee: "Rules", latestVote: { date: "" }, ...over });
const open_ = [...grid[1]]; open_[3] = ""; open_[9] = "0"; open_[10] = JSON.stringify(JSON.parse(mem).map((m) => ({ ...m, actual: "" })));
const says = (l, b, code = "20261") => { const x = memberList(l, b, code); return [x.kind, x.trouble, x.say]; };
const seen = {
  "failed load": says({ status: "unavailable", reason: "no_tab" }, bl("HB1")),
  "stage": says(load(st()), bl("HB1")),
  "our fault": says(load(st()), bl("HB3")),
  "a reason the page has no words for": says(load(st()), bl("HB4")),
  "no reason cell": says(load(""), bl("HB1")),
  "another session's cell": says(load(st({ session: "2025" })), bl("HB1")),
  "special session": says(load(st()), bl("HB1"), "20262"),
  "new bill": says(load(st()), bl("HB99")),
  "decided": says(load(st()), bl("HB99", { outcome: "dead" })),
  "unreadable row": says(load(st(), [["HB5", "2026", "Rules", "", "1", "1", "0", "0", "1", "0", "{oops"]]), bl("HB5")),
  "voted, scored": says(load(st()), bl("HB1515")),
  "forecast": says(load(st(), [open_]), bl("HB1515")),
  "wrong room": says(load(st(), [open_]), bl("HB1515", { lastCommittee: "Finance" })),
  "voted since": says(load(st(), [open_]), bl("HB1515", { latestVote: { date: "2/5/2026" } })),
  "names not out": says(load(st({ waiting: "HB1515" }), [open_]), bl("HB1515")),
  "names late": says(load(st({ waiting: "HB1515", late: "HB1515" }), [open_]), bl("HB1515")),
  "another kind of vote": says(load(st({ other_vote: "HB1515" }), [open_]), bl("HB1515")),
};
const ours = Object.entries(seen).filter(([, x]) => x[1]);
is("each kind of trouble at our end is told apart for our count", ours.map(([k, x]) => [k, x[1]]),
  [["failed load", "not loaded"], ["our fault", "role_not_recognised"], ["a reason the page has no words for", "unknown reason"], ["no reason cell", "no reasons cell"], ["unreadable row", "unreadable"]]);
is("and never described to a visitor: no line, or that there is no forecast", [...new Set(ours.map(([, x]) => x[2]))].sort(), ["", "No forecast for this bill"]);
const facts = Object.entries(seen).filter(([k, x]) => !x[1] && k !== "names late");
is("no two facts read alike", new Set(facts.map(([, x]) => x[2])).size, facts.length);
is("only a list still waiting for its vote is called a forecast", Object.entries(seen).filter(([, x]) => x[0] === "open").map(([k]) => k), ["forecast", "wrong room"]);
is("an old vote in another chamber does not end a forecast", says(load(st(), [open_]), bl("HB1515", { latestVote: { date: "1/20/2026" } }))[0], "open");
const day = (x) => x.slice(0, 10), at = (h) => Date.parse("2026-02-05T10:00:00Z") + h * 3600e3;
is("checked yesterday: no warning", listsAge(load(st()), "20261", at(47), day), "");
is("not checked for two days: says the date", listsAge(load(st()), "20261", at(49), day).includes("2026-02-05"), true);
is("a cell that is not a status is no status", load(JSON.stringify({ session: "2026", checked_utc: "soon", none: {} })).lists, null);
is("a second row for a bill in the counts reading withholds both", (() => { const g = parseCountsGrid([[...CALLS_HEADER.slice(0, 10), head[12], st()], grid[1].slice(0, 10), grid[1].slice(0, 10)]); return [g.byBill.size, [...g.unreadable], g.lists.none.get("HB1")]; })(), [0, ["2026|HB1515"], "no_committee_yet"]);
// the jobs' reasons and the page's sentences are the same set
const { readFileSync } = await import("node:fs");
const jobs = ["tools/calibration/live_calls.py", "tools/calibration/pa/pa_live_calls.py"].map((f) => readFileSync(new URL(`../../../../${f}`, import.meta.url), "utf8")).join("\n");
const given = new Set([...jobs.matchAll(/why\[bill\] = "(\w+)"(?: if [^\n]*? else "(\w+)")?/g)].flatMap((x) => [x[1], x[2]]).concat([...jobs.matchAll(/none\.update\(\{b: "(\w+)"/g)].map((x) => x[1])).filter((x) => x && x !== "voted"));
is("the page knows every reason a job gives, and no other", [...given].sort(), Object.keys(NO_LIST).sort());
const trouble = new Set(/TROUBLE = \{([^}]*)\}/.exec(readFileSync(new URL("../../../../tools/calibration/list_status.py", import.meta.url), "utf8"))[1].match(/\w+/g));
is("what the page leaves to our alarm = told to Slack", Object.keys(NO_LIST).filter((k) => NO_LIST[k].ours).sort(), [...trouble].sort());

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
