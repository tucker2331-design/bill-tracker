/** The approved legislator page assembled at view time (web/src/data/legislator_assemble.ts) from the Member_Stats
 *  row, the Legislators and Committee_Roster tabs and the per-district census files. Real files: Virginia's House
 *  chamber file and HD 1's neighbourhood file; the approved demo's own data for the shape the page reads. */
import fs from "node:fs";
import { STATS_HEADER, parseMemberStats, assemblePage, jobWords, contact, seatsNote } from "/tmp/legislator_assemble.mjs";
import { unpackDetail } from "/tmp/legislator_detail.mjs";
let pass = 0, fail = 0;
const ok = (n, c, why = "") => { console.log(`  ${c ? "ok  " : "FAIL"} ${n}${c ? "" : " — " + why}`); c ? pass++ : fail++; };
const throws = (f) => { try { f(); return false; } catch { return true; } };

// ── the Member_Stats row ──────────────────────────────────────────────────────────────────────────────────────────
const rec = { id: "H0219", first_session: "20251", carry: [{ session: "2026–27", bills: 2, out: 1, expected: 0.8, passed: 1, law: 0, open: true, standing: "majority" }],
  votes: [], work: { cross_party_on_hers: "0 of 3", cross_party_she_signs: "1 of 4" }, ties: { member: "H0219", signers_pattern: [] }, bills: [{ s: "2026–27", id: "HB 1" }] };
const text = JSON.stringify(rec);
const head = [...STATS_HEADER, "Stats 2"];
const row = ["H0219", "2026-12-20T09:20:00Z", text.slice(0, 40), text.slice(40)];
let r = parseMemberStats([head, ["H0001", "t", "{}", ""], row], "H0219");
ok("a record split across cells is joined back whole", r.status === "ok" && JSON.stringify(r.stats) === text && r.asOf === "2026-12-20T09:20:00Z", JSON.stringify(r));
r = parseMemberStats([["Bill", "Title", "Patron ID"], ["HB 1", "x", "H0219"]], "H0219");
ok("another tab's rows (gviz's missing-tab answer) are never read as stats", r.status === "none", JSON.stringify(r));
ok("no row for the member: the older page", parseMemberStats([head], "H0219").status === "none");
ok("an unreadable row is an error, not the older page", parseMemberStats([head, ["H0219", "t", "{not json", ""]], "H0219").status === "error");
ok("a row for someone else's record is an error", parseMemberStats([head, ["H0219", "t", JSON.stringify({ ...rec, id: "H0001" }), ""]], "H0219").status === "error");

// ── the page ──────────────────────────────────────────────────────────────────────────────────────────────────────
const chamber = JSON.parse(fs.readFileSync("web/districts/va/lower.json", "utf8"));
const detail = unpackDetail(JSON.parse(fs.readFileSync("web/districts/va/detail/lower/001.json", "utf8")));
const nb = detail.neighbors.map((n) => n.d);
const m = (id, chamber, district, serving = true, otherIds = []) => ({ id, otherIds, name: id + " Name", chamber, district, party: "D", serving });
const me = m("H0219", "House", "1", true, ["H0100"]);
const members = [me, m("H0002", "House", String(Number(nb[0]))), m("H0050", "House", "50"), m("S0040", "Senate", "40"),
  m("S0099", "Senate", "40", false), m("H0003", "House", String(Number(nb[0])), false)];
const committees = [{ key: "House Rules", seats: [{ memberId: "H0219", role: "Member" }] },
  { key: "House Courts of Justice", seats: [{ memberId: "H0100", role: "Chair" }] },
  { key: "House Finance", seats: [{ memberId: "H0002", role: "Chair" }] }];
const words = { chamber: "House" }, txt = { foot: "f", where: "w" };
const page = assemblePage({ me, stats: rec, members, committees, detail, chamber, prefix: { H: "House", S: "Senate" }, text: txt, words });
const D = page.DATA;
const html = fs.readFileSync("web/approved_designs/legislator_page/v10.html", "utf8");
const demo = JSON.parse(html.match(/const DATA = (\{.*?\});\n/s)[1]);
const used = Object.keys(demo).filter((k) => !(k in D));
ok("every part of the approved page's DATA is there", !used.length, used.join());
ok("no unfilled placeholder in the page a visitor sees: [date], [name]", !/class="(ph|sc)">\[/.test(html));
{ // a member with no seat: which kind of none it is (2026-12-29)
  const who = m("H0364", "House", "3"), cs = (chamber) => [{ key: "x", chamber, seats: [{ memberId: "H0002", role: "Member" }] }];
  const said = [seatsNote(who, cs("House"), "src"), seatsNote(who, cs("Senate"), "src"), seatsNote(who, [], "src", "between sessions")];
  ok("no seat: none for them, none for their chamber yet, and between sessions read differently", new Set(said).size === 3 && !said.includes("src"), said.join(" | "));
  ok("a member with a seat keeps the source note, by an old id too", seatsNote(me, committees, "src") === "src" && seatsNote(m("H9", "House", "3", true, ["H0100"]), committees, "src") === "src");
}
ok("votes: the rule and the sessions read reach the page; an older row gives null", D.vote_rule === null
  && assemblePage({ me, stats: { ...rec, vote_rule: { sessions: ["2026"], min: 40 } }, members, committees, detail, chamber, prefix: { H: "House", S: "Senate" }, text: txt, words }).DATA.vote_rule.min === 40);
ok("body is the chamber's bill prefix", D.body === "H" && D.district === "001");
ok("seats include an old member id's seat; chairs marked", D.seats.join("|") === "House Courts of Justice|House Rules" && D.chairs.join() === "House Courts of Justice", D.seats + " / " + D.chairs);
ok("the other chamber: serving members only, by district", D.senators["040"]?.id === "S0040", JSON.stringify(D.senators["040"]));
ok("neighbour names: this chamber, serving, bordering only", D.names[nb[0]] === "H0002 Name" && !("050" in D.names), JSON.stringify(D.names));
const gaps = D.facts.map((f) => (f.ratio ? Math.abs(Math.log(f.ratio)) : 0));
ok("facts: biggest difference from the state first", gaps.every((g, i) => i === 0 || gaps[i - 1] >= g), gaps.join());
const f0 = D.facts.find((f) => f.k === detail.keys[0]);
const blk = detail.district[detail.keys[0]], sw = chamber.statewide.m[detail.keys[0]];
ok("a fact is the district's count over its own denominator, against the state's", f0.count === blk.count
  && Math.abs(f0.share - blk.count / blk.of) < 1e-4 && Math.abs(f0.state - sw[0] / sw[1]) < 1e-4, JSON.stringify(f0));
ok("first year shown for the member's district", D.v5.first_session["001"] === "2025" && D.first_session_in_data === "20251");
ok("the state's median income is the comparison", page.PA_MEDIAN_INCOME === chamber.statewide.median_income);
ok("bills, words and text pass through", page.BILLS === rec.bills && page.words === words && page.text === txt);
ok("no law list or memos invented (no structural source yet)", D.focus.length === 0 && D.memos.length === 0);
ok("a measure missing from the chamber file fails loudly", throws(() => assemblePage({ me, stats: rec, members, committees, detail,
  chamber: { ...chamber, measures: chamber.measures.slice(1) }, prefix: { H: "House", S: "Senate" }, text: txt, words })));
ok("a chamber with no bill prefix fails loudly", throws(() => assemblePage({ me: { ...me, chamber: "Assembly" }, stats: rec, members,
  committees, detail, chamber, prefix: { H: "House", S: "Senate" }, text: txt, words })));
const derived = assemblePage({ me, stats: { ...rec, words: { chamber: "Senate", span: "2025–28", n: 3 } }, members, committees,
  detail, chamber, prefix: { H: "House", S: "Senate" }, text: txt, words: { chamber: "House", span: "2023–26" } });
ok("the job's derived words replace the state's (a new session rolls the span over with no edit)",
  derived.words.span === "2025–28" && derived.words.chamber === "Senate");
ok("a derived word the state does not declare, or one that is not a string, is ignored",
  !("n" in derived.words) && jobWords({ a: "x" }, { a: 1, b: "y" }).a === "x" && !("b" in jobWords({ a: "x" }, { b: "y" })));
// ── contact: capitol office as published, email and service start with "not written yet" kept apart from "none" ──
const offices = [{ kind: "district-mail", address: "P.O. Box 1", phone: "1" }, { kind: "capitol", address: "Room 706, GAB", phone: "804-698-1074" }];
const c1 = contact({ ...me, offices, email: "a@b.org", chamberSince: "2022-01-12" });
ok("capitol office only (the district office is dropped), address as published", c1.capitol?.address === "Room 706, GAB"
  && c1.capitol?.phone === "804-698-1074" && c1.email === "a@b.org" && c1.since === "2022-01-12", JSON.stringify(c1));
const c2 = contact({ ...me, offices: [offices[0]], email: "", chamberSince: "" });
ok("no capitol office -> null; a state that publishes no email -> ''", c2.capitol === null && c2.email === "" && c2.since === "", JSON.stringify(c2));
const c3 = contact(me);
ok("a tab without the columns -> null (never read as 'none published')", c3.email === null && c3.since === null, JSON.stringify(c3));
ok("the page's member carries them", "capitol" in D.member && "email" in D.member && "since" in D.member, JSON.stringify(D.member));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
