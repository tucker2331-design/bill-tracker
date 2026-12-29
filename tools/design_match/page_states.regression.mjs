// The approved legislator page, run on every kind of member the real data holds: new (no bills, no votes), few of
// either, and with each source missing. Written 2026-12-29 after 35 new members' pages showed only a script error:
// every check until then had used members with a record. Two rules: no part ever prints a missing value (undefined,
// NaN, null), and "there is nothing" never reads the same as "it could not be loaded".
import fs from "node:fs"; import path from "node:path"; import { fileURLToPath } from "node:url";
import { loadApproved, moduleSource } from "./approved_port.mjs";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const a = loadApproved(path.join(ROOT, "web/approved_designs/legislator_page"));
const src = moduleSource(a).replace(/^export /gm, "");
const run = new Function("requestAnimationFrame", "cancelAnimationFrame", "performance", src + "\nreturn run;")(() => 0, () => {}, { now: () => 0 });
let pass = 0, fail = 0;
const t = (name, ok, why = "") => { console.log(`  ${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : ": " + why}`); ok ? pass++ : fail++; };

/** What each part of the page says, as text: a stand-in document that only keeps what the script writes to it. */
function draw(change) {
  const page = structuredClone(a.fixture); change(page);
  const els = {};
  const el = () => { const x = { innerHTML: "", textContent: "", hidden: false, style: { setProperty() {} }, dataset: {}, children: [], offsetHeight: 0,
    classList: { add() {}, toggle() {} }, setAttribute() {}, addEventListener() {}, appendChild() {}, getAttribute: () => "#x",
    getBoundingClientRect: () => ({ top: 0, left: 0, width: 0, height: 0 }) }; return x; };
  const doc = { getElementById: (i) => (els[i] ??= el()), querySelector: el, querySelectorAll: () => [], addEventListener() {}, documentElement: el(), body: el() };
  const win = { addEventListener() {}, innerHeight: 900, innerWidth: 1440, scrollY: 0 };
  globalThis.dmap = doc.getElementById("dmap");
  run(doc, win, page, { opens: () => true, route: () => "" });
  const text = (x) => (x.innerHTML || x.textContent).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
  return { raw: Object.fromEntries(Object.entries(els).map(([k, v]) => [k, v.innerHTML || v.textContent])), ...Object.fromEntries(Object.entries(els).map(([k, v]) => [k, text(v)])) };
}
const noBills = (p) => { p.DATA.carry = []; p.BILLS = []; p.DATA.v5.first_session[p.DATA.district] = null; p.DATA.work.cross_party_on_hers = "0 of 0";
  Object.assign(p.DATA.v5.legislator, { her_bills: 0, signers_pattern: [], signers_pattern_count: 0, signers_total: 0, signers_habitual: [] }); };
const noVotes = (p) => { p.DATA.votes = []; p.DATA.vote_rule = { sessions: ["2025–26"], min: 40 }; };
const noTies = (p, n, others) => Object.assign(p.DATA.v5.legislator, { her_bills: n, signers_pattern: [], signers_pattern_count: 0, signers_total: others });
const S = {
  "with a record": draw(() => {}),
  "new: no bills and no votes": draw((p) => { noBills(p); noVotes(p); }),
  "bills but no votes": draw(noVotes),
  "votes but no bills": draw(noBills),
  "votes could not be read": draw((p) => { p.DATA.votes = []; p.DATA.vote_rule = { sessions: [], min: 40 }; }),
  "bills only from a session with nothing before it": draw((p) => { p.DATA.carry = []; p.BILLS = []; }),
  "alone in their party": draw((p) => { p.DATA.votes = p.DATA.votes.slice(-1); p.DATA.votes[0].rank_in_party = "1 of 1 (1 = most loyal)"; }),
  "3 bills, no co-signer rule possible": draw((p) => noTies(p, 3, 9)),
  "40 bills, no co-signers recorded": draw((p) => noTies(p, 40, 0)),
  "40 bills, nobody meets the rule": draw((p) => noTies(p, 40, 30)),
  "a neighborhood with no town named": draw((p) => { p.DETAIL.tracts.forEach((x) => { x.town = null; }); }),
  "no committee": draw((p) => { p.DATA.seats = []; p.DATA.chairs = []; p.words.seats_info = "No committee, and why."; }),
  "elections not loaded": draw((p) => { p.EL = { races: {}, seat: "", president: null, missing: {}, none: "Not loaded yet." }; }),
  "elections failed": draw((p) => { p.EL = { races: {}, seat: "", president: null, missing: {}, none: "Could not be loaded.", failed: true }; }),
  "last session's record only": draw((p) => { p.DATA.carry.forEach((c) => { c.open = false; }); }),
};
for (const [name, s] of Object.entries(S)) {
  const bad = Object.entries(s.raw).filter(([, x]) => /undefined|NaN|\bnull\b|\[object|Infinity/.test(x)).map(([k, x]) => `${k}: ${/.{30}(undefined|NaN|\bnull\b|\[object|Infinity).{20}/.exec(x)?.[0] ?? x.slice(0, 60)}`);
  t(`${name}: no missing value is printed`, !bad.length, bad.join(" | "));
  const blank = ["name", "headline", "seatsLine", "keys", "sec-ca", "sec-co", "sec-vo", "sec-wo", "sec-is", "sec-el"].filter((k) => !s[k]);
  t(`${name}: no part is blank`, !blank.length, blank.join(", "));
}
const n = S["new: no bills and no votes"];
t("a new member: the page says there is nothing yet", /No bills on record/.test(n["sec-ca"]) && /Fewer than 40 contested floor votes on record \(2025–26\)/.test(n["sec-vo"]) && /No bills on record/.test(n.keys) && /not known yet/.test(n.seatsLine), n["sec-ca"] + n["sec-vo"]);
const differ = (name, part, ...states) => { const x = states.map((k) => S[k][part]); t(name, new Set(x).size === x.length, x.join(" | ")); };
differ("votes: too few, none loaded, and alone in the party read differently", "sec-vo", "bills but no votes", "votes could not be read", "alone in their party");
differ("the same three in the key numbers", "keys", "bills but no votes", "votes could not be read", "alone in their party");
differ("bills: none, and none we can compare, read differently", "sec-ca", "votes but no bills", "bills only from a session with nothing before it");
differ("co-signers: no bills, too few, none recorded, nobody meets the rule", "sec-wo", "votes but no bills", "3 bills, no co-signer rule possible", "40 bills, no co-signers recorded", "40 bills, nobody meets the rule");
differ("elections: not loaded yet, and failed", "sec-el", "elections not loaded", "elections failed");
t("a failure is coloured as one, a plain gap is not", /--stale/.test(S["elections failed"].raw["sec-el"]) && !/--stale/.test(S["elections not loaded"].raw["sec-el"]));
t("a party standing from a finished session names that session", / party in 20/.test(S["last session's record only"].seatsLine) && !/ party in 20/.test(S["with a record"].seatsLine), S["last session's record only"].seatsLine);
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
