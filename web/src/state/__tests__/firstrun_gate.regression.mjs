/**
 * The three-state profile gate (F3), plus the mandatory fields (owner 2026-12-21).
 *
 * Two states would be a bug: if "not checked yet" and "no profile" were the same value, the first-run form
 * would FLASH on every page load for people who already filled it in. And if a FAILED read fell back to
 * "no profile", a network hiccup would ask a user to re-enter a profile they already have.
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/state/profile.ts /tmp/profile.mjs \
 *         && node web/src/state/__tests__/firstrun_gate.regression.mjs
 */
import { showFirstRun } from "/tmp/profile.mjs";

let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = g === w;
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n} -> ${g}${ok ? "" : ` (want ${w})`}`); ok ? pass++ : fail++; };

const FULL = { display_name: "Tucker Ward", district_house: "57", district_senate: "11" };

is("signed out, not checked        -> hidden", showFirstRun(false, undefined), false);
is("signed out, stale null         -> hidden", showFirstRun(false, null),      false);
is("signed in, NOT CHECKED YET     -> hidden", showFirstRun(true, undefined),  false);
is("signed in, no profile          -> SHOWN",  showFirstRun(true, null),       true);
is("signed in, complete profile    -> hidden", showFirstRun(true, FULL),       false);
is("first name only                -> SHOWN",  showFirstRun(true, { ...FULL, display_name: "Tucker" }), true);
is("no House district              -> SHOWN",  showFirstRun(true, { ...FULL, district_house: null }), true);
is("blank Senate district          -> SHOWN",  showFirstRun(true, { ...FULL, district_senate: " " }), true);
is("Congress missing is fine       -> hidden", showFirstRun(true, { ...FULL, district_congress: null }), false);
is("empty-object profile           -> SHOWN",  showFirstRun(true, {}),         true);

console.log(`\n${pass} of ${pass + fail} passed`);
process.exit(fail ? 1 : 0);
