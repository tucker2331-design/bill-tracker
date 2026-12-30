/**
 * Legislator page rules — reading the Legislators tab (states/members.py) and the facts the page shows about a member.
 * Rows are shaped like the real PA tab built 2026-12-19 (palegis member ids, Open States offices).
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/data/legislators_rules.ts /tmp/legislators_rules.mjs \
 *         && node web/src/data/__tests__/legislators.regression.mjs
 */
import {
  parseLegislatorsGrid, LEGISLATORS_HEADER, billsOf, originOf, outOfCommittee, passedChamber, becameLaw,
  repeatCosigners, sponsorsTheySign, crossPartyBills, seatsOf, idsOf, kOfN, MIN_SHARED, findMembers, searchText, districtQuery, patronShort, seatOptions,
} from "/tmp/legislators_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

const CH = { H: "House", S: "Senate" };                 // PA's prefix map (states/pa.ts)
const row = (id, name, ch, d, p, serving = "yes", offices = "[]", links = "{}", other = "[]") =>
  [id, name, ch, d, p, serving, offices, links, other, "Open States (CC0)", "2026-12-19T08:00:00Z"];

// ── the tab ──
const grid = [LEGISLATORS_HEADER,
  row("1001", "Ann Able", "House", "10", "D", "yes",
      JSON.stringify([{ kind: "capitol", address: "1 Main", phone: "555" }, { kind: "district", address: "", phone: "" }]),
      JSON.stringify({ page: "https://example.org/able" })),
  row("1002", "Bo Baker", "Senate", "3", "R", "yes", "[]", "{}", JSON.stringify(["0999"])),
  row("1003", "Cy Cole", "House", "12", "D"),
  row("1004", "Di Dunn", "House", "14", "R"),
  row("1005", "Ed Ely", "House", "15", "D", "no", "not json"),
  ["", "", "", "", "", "", "", "", "", "", ""],
];
const r = parseLegislatorsGrid(grid);
is("reads the tab", r.status, "ok");
is("one row per member", r.list.map((l) => l.id), ["1001", "1002", "1003", "1004", "1005"]);
is("offices with no address and no phone are dropped", r.byId.get("1001").offices.length, 1);
is("official page from Links", r.byId.get("1001").page, "https://example.org/able");
is("an old id finds the same member", r.byId.get("0999").id, "1002");
is("serving is the literal yes", [r.byId.get("1001").serving, r.byId.get("1005").serving], [true, false]);
is("an unreadable JSON cell is counted, row kept", [r.unreadable, r.byId.get("1005").offices], [1, []]);
is("source and as-of carried", [r.source, r.asOf], ["Open States (CC0)", "2026-12-19T08:00:00Z"]);
is("wrong header -> unavailable", parseLegislatorsGrid([["Member", "Name"], ["1", "x"]]).status, "unavailable");
is("header only -> unavailable (empty)", parseLegislatorsGrid([LEGISLATORS_HEADER]), { status: "unavailable", reason: "empty" });
is("idsOf includes the old ids", [...idsOf(r.byId.get("1002"))], ["1002", "0999"]);

// ── Email and Chamber Since: read by name after the fixed header; a missing column is null, never "" (audit pt 15) ──
is("a tab written before the new columns: null, not empty", [r.byId.get("1001").email, r.byId.get("1001").chamberSince], [null, null]);
const g2 = [[...LEGISLATORS_HEADER, "Email", "Chamber Since"],
  [...row("1001", "Ann Able", "House", "10", "D"), " ann@example.org ", "2022-01-12"],
  [...row("1002", "Bo Baker", "Senate", "3", "R"), "", ""]];
const r2 = parseLegislatorsGrid(g2);
is("email and service start read by header name, trimmed", [r2.byId.get("1001").email, r2.byId.get("1001").chamberSince], ["ann@example.org", "2022-01-12"]);
is("an empty cell is '' (the state publishes none / not on record)", [r2.byId.get("1002").email, r2.byId.get("1002").chamberSince], ["", ""]);

// ── bill stages ──
const bill = (bill, patronId, extra = {}) => ({
  bill, title: bill, statusLis: "", outcome: "in_progress", patron: "", patronId, chamber: bill[0] === "S" ? "Senate" : "House",
  crossedOver: false, floorHouse: "", floorSenate: "", lastCommittee: "", copatrons: [], ...extra,
});
const cos = (...ids) => ids.map((memberId) => ({ name: memberId, memberId, role: "" }));
is("origin from the state's prefix map", [originOf(bill("HB 1", ""), CH), originOf(bill("SB 1", ""), CH)], ["House", "Senate"]);
is("the map wins over the bill's current chamber", originOf(bill("HB 1", ""), { H: "Senate" }), "Senate");
is("unknown prefix falls back to the bill's own chamber",
   originOf({ ...bill("XB 1", ""), chamber: "Senate" }, CH), "Senate");
is("unknown prefix after crossing: the other chamber",
   originOf({ ...bill("XB 1", ""), chamber: "Senate", crossedOver: true }, CH), "House");
is("in committee: not out", outOfCommittee(bill("HB 1", "")), false);
is("a floor vote either way is out of committee", outOfCommittee(bill("HB 1", "", { floorHouse: "defeated" })), true);
const ORDER = ["introduced", "committee1", "floor1", "committee2", "floor2", "concurrence", "governor", "law", "adopted"];
is("reported out, no floor vote yet: the published stage says out (Codex, PR #315)",
   outOfCommittee(bill("HB 1", "", { pipeline: { stage: "floor1", parked: false } }), ORDER), true);
is("still at its first committee stage: not out", outOfCommittee(bill("HB 1", "", { pipeline: { stage: "committee1", parked: false } }), ORDER), false);
is("no stage published (VA): the event fields decide", outOfCommittee(bill("HB 1", "", { pipeline: null }), ORDER), false);
is("signed without a recorded floor event still counts as out", outOfCommittee(bill("HB 1", "", { outcome: "signed" })), true);
is("passed the origin floor", passedChamber(bill("SB 1", "", { floorSenate: "passed" }), CH), true);
is("passing the OTHER floor is not passing the origin", passedChamber(bill("SB 1", "", { floorHouse: "passed" }), CH), false);
is("law = signed or adopted", [becameLaw(bill("HB 1", "", { outcome: "signed" })), becameLaw(bill("HR 1", "", { outcome: "adopted" })),
   becameLaw(bill("HB 1", "", { outcome: "vetoed" }))], [true, true, false]);

const B = [
  bill("HB 1", "1001", { floorHouse: "passed", outcome: "signed", copatrons: cos("1003", "1004") }),
  bill("HB 2", "1001", { floorHouse: "passed", copatrons: cos("1003") }),
  bill("HB 3", "1001", { copatrons: cos("1003", "1004") }),
  bill("HB 4", "1001", { copatrons: cos("1003", "1001") }),   // a source that repeats the sponsor among co-sponsors
  bill("HB 5", "1003", { copatrons: cos("1001") }),
  bill("HB 6", "1003", { copatrons: cos("1001") }),
  bill("HB 7", "1003", { copatrons: cos("1001", "1005") }),
  bill("HB 8", "1003", { copatrons: [] }),
  bill("HB 9", "1005", { copatrons: cos("1004") }),
  bill("HB 10", "1005", { copatrons: [] }),
  bill("HB 11", "1005", { copatrons: [] }),
  bill("SB 1", "0999", { copatrons: cos("1001") }),         // Baker under an old id
  bill("SB 2", "1002", { copatrons: null }),                 // the source had no co-sponsor list: never counted as "none"
];
const mb = billsOf(idsOf(r.byId.get("1001")), B, CH);
is("carried by Patron ID", mb.carried.map((b) => b.bill), ["HB 1", "HB 2", "HB 3", "HB 4"]);
is("co-signed by member_id, not counting their own", mb.cosigned.map((b) => b.bill), ["HB 5", "HB 6", "HB 7", "SB 1"]);
is("out / passed / law", [mb.out.length, mb.passed.length, mb.law.length], [2, 2, 1]);
is("old id counts as the same member", billsOf(idsOf(r.byId.get("1002")), B, CH).carried.map((b) => b.bill), ["SB 1", "SB 2"]);

// ── who they work with ──
const able = r.byId.get("1001");
const signers = repeatCosigners(idsOf(able), able, B, r.byId);
// An unknown co-sponsor list is not "nobody signed": three Able bills with copatrons: null must not dilute Cole's rate.
const withUnknown = [...B, bill("HB 90", "1001", { copatrons: null }), bill("HB 91", "1001", { copatrons: null }),
                     bill("HB 92", "1001", { copatrons: null })];
is("bills with an unknown co-sponsor list stay out of the member's denominator (Codex, PR #315)",
   repeatCosigners(idsOf(r.byId.get("1001")), r.byId.get("1001"), withUnknown, r.byId).map((t) => [t.id, t.shared, t.of]),
   [["1003", 4, 4]]);
// Cole signed 4 of 4 of Able's bills; of the other D bills he could sign (1005's three) he signed none -> a tie.
// Dunn (R) signed 2 of 4 — below MIN_SHARED -> not listed.
is("MIN_SHARED is 3", MIN_SHARED, 3);
is("repeat co-signer listed with k of n", signers.map((t) => [t.id, t.shared, t.of]), [["1003", 4, 4]]);
is("below the floor is left out", signers.some((t) => t.id === "1004"), false);
// A habitual signer of every D bill is NOT a tie: make 1005 sign all of Cole's and Ely's too.
const habit = B.map((b) => (b.patronId === "1001" || b.patronId === "1003" || b.patronId === "1005") && b.patronId !== "1004"
  ? { ...b, copatrons: [...(b.copatrons ?? []), ...cos("1004")].filter((c, i, a) => a.findIndex((x) => x.memberId === c.memberId) === i) } : b);
is("a habitual signer of every same-party bill is left out (rate rule)",
   repeatCosigners(idsOf(able), able, habit, r.byId).some((t) => t.id === "1004"), false);
const sponsors = sponsorsTheySign(idsOf(able), B, r.byId);
is("whose bills they sign: Cole, 3 of 4", sponsors.map((t) => [t.id, t.shared, t.of]), [["1003", 3, 4]]);
is("cross-party: k of n of their bills with another party's co-signer", crossPartyBills(idsOf(able), able, B, r.byId), { k: 2, n: 4 });
is("a bill with no co-sponsor list is not in the denominator",
   crossPartyBills(idsOf(r.byId.get("1002")), r.byId.get("1002"), B, r.byId), { k: 1, n: 1 });

// ── committee seats ──
const committees = [
  { chamber: "House", name: "Education", seats: [{ memberId: "1001", role: "" }, { memberId: "1003", role: "Chair" }] },
  { chamber: "House", name: "Appropriations", seats: [{ memberId: "1001", role: "Vice Chair" }] },
  { chamber: "House", name: "Aging", seats: [{ memberId: "1001", role: "Chair" }] },
];
is("seats by id, officers first", seatsOf(idsOf(able), committees).map((s) => [s.committee, s.role]),
   [["Aging", "Chair"], ["Appropriations", "Vice Chair"], ["Education", ""]]);
is("k of n prints with thousands", kOfN(1234, 5290), "1,234 of 5,290");

// ── finding a member by what a person types (directory box + site search) ──
const ids = (l) => l.map((m) => m.id);
const CA = { House: "Assembly", Senate: "Senate" };
const dirList = [
  ...r.list,
  { ...r.byId.get("1003"), id: "2001", name: "Gus Green", chamber: "Senate", district: "12" },
  { ...r.byId.get("1003"), id: "2002", name: "Hal Hill Jr.", chamber: "House", district: "072" },
];
is("a bare number: every chamber's seat", ids(findMembers(dirList, "12")), ["1003", "2001"]);
is("leading zeros don't matter", ids(findMembers(dirList, "72")), ["2002"]);
is("district word", ids(findMembers(dirList, "district 12")), ["1003", "2001"]);
is("chamber word narrows", ids(findMembers(dirList, "Senate 12")), ["2001"]);
is("HD / SD", [ids(findMembers(dirList, "HD 12")), ids(findMembers(dirList, "sd12"))], [["1003"], ["2001"]]);
is("the state's chamber label (Assembly)", [ids(findMembers(dirList, "Assembly 12", CA)), ids(findMembers(dirList, "AD 12", CA))],
   [["1003"], ["1003"]]);
is("Assembly means nothing where the state has no such label", ids(findMembers(dirList, "Assembly 12")), []);
is("a name, any word order, any case", ids(findMembers(dirList, "able ann")), ["1001"]);
is("a name fragment", ids(findMembers(dirList, "hill")), ["2002"]);
is("only serving members", ids(findMembers(dirList, "ely")), []);
is("blank finds nothing", findMembers(dirList, "  "), []);
// Real names, 2026-12-30: 6 California members have an accent or an apostrophe in their name, 5 in Pennsylvania, 3 in Virginia.
const spelled = [["3001", "Sasha Pérez"], ["3002", "María Elena Durazo"], ["3003", "Jenn O'Mara"], ["3004", "Mark González"]]
  .map(([id, name]) => ({ ...r.byId.get("1003"), id, name, district: "9" }));
is("typed without its accent", [ids(findMembers(spelled, "Sasha Perez")), ids(findMembers(spelled, "maria durazo"))], [["3001"], ["3002"]]);
is("typed with its accent, whole or as letter plus mark", [ids(findMembers(spelled, "Pérez")), ids(findMembers(spelled, "Pe\u0301rez"))], [["3001"], ["3001"]]);
is("a phone's curly apostrophe", ids(findMembers(spelled, "O\u2019Mara")), ["3003"]);
is("a bill's sponsor compares the same way", searchText("AB 1 Housing Mark González").includes(searchText("GONZALEZ")), true);
is("a bill number finds no member", ids(findMembers(dirList, "HB 72")), []);
is("two words before the number is not a district", districtQuery("house rules 3"), null);

// ── the patron beside a bill number ──
is("full names: the surname, never the generation (VA HB28 showed 'Jr.')",
   ["Joseph P. McNamara", "Rozia A. Henson, Jr.", "Luther Cifers, III", "Richard C. \"Rip\" Sullivan, Jr.", "Stuart (S0078)"]
     .map((p) => patronShort(p, true)), ["McNamara", "Henson", "Cifers", "Sullivan", "Stuart"]);
is("short names stay whole (PA initials, CA two-word names tell members apart)",
   ["M. BROWN", "Weber Pierson", "Blanca Pacheco", "RABB"].map((p) => patronShort(p, false)),
   ["M. BROWN", "Weber Pierson", "Blanca Pacheco", "RABB"]);

// ── the sign-up form's district picker ──
{
  const L = parseLegislatorsGrid([LEGISLATORS_HEADER,
    row("a", "Zed Zane", "House", "100", "R"), row("b", "Amy Ash", "House", "9", "D"),
    row("c", "Gone Guy", "House", "5", "D", "no"), row("d", "Sam Sen", "Senate", "2", "I"),
    row("e", "No Party", "House", "12", ""), row("f", "Bea Two", "House", "9", "R")]).list;
  is("house seats: serving only, numeric district order, name + party",
     seatOptions(L, "House"), [{ district: "9", label: "9 — Amy Ash (D), Bea Two (R)" }, { district: "12", label: "12 — No Party" },
                               { district: "100", label: "100 — Zed Zane (R)" }]);
  is("one option per district: values are unique", new Set(seatOptions(L, "House").map((o) => o.district)).size, seatOptions(L, "House").length);
  is("senate seats", seatOptions(L, "Senate").map((o) => o.label), ["2 — Sam Sen (I)"]);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
