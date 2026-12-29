/**
 * A star belongs to a bill of ONE session (2026-12-29). Until then the browser saved the bill number alone, so a new
 * session turned a starred HB 1 into a different HB 1, silently. California had already changed sessions.
 *
 * Run:  for f in state/star_rules states/va states/pa states/ca; do n=$(basename $f); case $f in states/*) n=${n}_state;; esac; \
 *         node web/tools/ts2mjs.mjs web/src/$f.ts /tmp/$n.mjs; done && node web/src/state/__tests__/star_rules.regression.mjs
 */
import { emptyStore, placeOldStars, readIds, readStore, setStar, starPositioned, starsElsewhere } from "/tmp/star_rules.mjs";
import { VA } from "/tmp/va_state.mjs";
import { PA } from "/tmp/pa_state.mjs";
import { CA } from "/tmp/ca_state.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };
const throws = (n, f) => { let t = false; try { f(); } catch { t = true; } is(n, t, true); };
const on = (st, code, s) => s.sets[st.billNumbering(code)]?.ids ?? [];
const list = new Set(["HB1", "HB2", "SB3"]);

console.log("Which sessions share their bill numbers");
is("VA: an odd-year regular session continues the even year's numbers", VA.billNumbering("20271"), VA.billNumbering("20261"));
is("VA: the next even year starts again", VA.billNumbering("20281") !== VA.billNumbering("20271"), true);
is("VA: a special session keeps its own (HR601 was two bills in 2024 special and 2025)",
   [VA.billNumbering("20262"), VA.billNumbering("20272")], ["20262", "20272"]);
is("PA: 2025-26 and 2027-28 are apart", [PA.billNumbering("2025_0"), PA.billNumbering("2027_0")], ["2025_0", "2027_0"]);
is("CA: 2025-26 and 2027-28 are apart", CA.billNumbering("20252026") !== CA.billNumbering("20272028"), true);

console.log("The session changes");
let s = setStar(emptyStore(), PA.billNumbering("2025_0"), "HB1", true);
is("THE BUG: a starred HB1 of 2025-26 is not starred in 2027-28", on(PA, "2027_0", s), []);
is("and it is kept, and counted as belonging elsewhere", [on(PA, "2025_0", s), starsElsewhere(s, "2027_0")], [["HB1"], 1]);
s = starPositioned(s, "2025_0", ["HB2"], false);
s = starPositioned(s, "2027_0", ["HB2"], false);
is("a position on a reused number stars the new bill too", on(PA, "2027_0", s), ["HB2"]);
s = setStar(emptyStore(), VA.billNumbering("20261"), "HB9", true);
is("VA: a bill carried over from 2026 is still starred in 2027", on(VA, "20271", s), ["HB9"]);

console.log("Stars saved before the session was");
const old = { ids: ["HB1", "HB77"], auto: ["HB1"] };
s = placeOldStars(old, PA.oldStarsFrom, "2025_0", list);
is("PA, same session: the listed one stays starred, the other is kept", [on(PA, "2025_0", s), s.unplaced, s.sets["2025_0"].auto], [["HB1"], ["HB77"], ["HB1"]]);
s = placeOldStars(old, PA.oldStarsFrom, "2027_0", list);
is("PA, first opened after the change: none reaches the new session, both are kept", [on(PA, "2027_0", s), on(PA, "2025_0", s), starsElsewhere(s, "2027_0")], [[], ["HB1", "HB77"], 2]);
s = placeOldStars(old, CA.oldStarsFrom, "20272028", list);
is("CA, where it could be either bill: starred, marked unsure", [on(CA, "20272028", s), s.sets["20272028"].unsure, s.unplaced], [["HB1"], ["HB1"], ["HB77"]]);
is("a position, saved with its session, settles it", starPositioned(s, "20272028", ["HB1"], false).sets["20272028"].unsure, []);
is("so does starring it again", setStar(s, "20272028", "HB1", true).sets["20272028"].unsure, []);
is("nothing saved: nothing made up", placeOldStars({ ids: [], auto: [] }, null, "20272028", list), emptyStore());
for (const [st, code] of [[VA, "20271"], [PA, "2025_0"], [PA, "2027_0"], [CA, "20272028"]]) {
  const p = placeOldStars(old, st.oldStarsFrom, st.billNumbering(code), list);
  is(`${st.code} ${code}: every old star is somewhere, once`, [...Object.values(p.sets).flatMap((x) => x.ids), ...p.unplaced].sort(), ["HB1", "HB77"]);
}

console.log("Team positions");
s = starPositioned(emptyStore(), "a", ["HB1"], false);
s = setStar(s, "a", "HB1", false);
is("un-starring a bill with a position sticks", starPositioned(s, "a", ["HB1"], false) === s, true);
is("a position just saved stars it again", starPositioned(s, "a", ["HB1"], true).sets.a.ids, ["HB1"]);

console.log("What is saved");
is("saved and read back the same", readStore(JSON.stringify(s)), s);
is("never saved", [readStore(null), readIds(null)], [null, []]);
throws("a bare text is refused, never split into letters", () => readIds('"HB1"'));
throws("an unknown shape is refused, not read as no stars", () => readStore('{"v":3}'));
throws("broken text is refused", () => readStore("{"));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
