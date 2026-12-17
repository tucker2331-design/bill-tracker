/**
 * Top-bar update speed and red line (data/speed_rules.ts).
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/data/speed_rules.ts /tmp/speed_rules.mjs \
 *         && node web/src/data/__tests__/speed.regression.mjs
 */
import { SPEED_WORDS, SPEED_DETAIL, speedWords, staleAfterHours } from "/tmp/speed_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

// Every speed the switch accepts (cadence.py KNOWN_PROFILES) has words and a hover explanation.
for (const s of ["daily", "4h", "fast", "instant", "slow"]) {
  is(`${s}: has words`, typeof SPEED_WORDS[s] === "string" && SPEED_WORDS[s].length > 0, true);
  is(`${s}: has a hover explanation`, typeof SPEED_DETAIL[s] === "string" && SPEED_DETAIL[s].length > 0, true);
}
is("daily reads as daily", speedWords("daily"), "updates daily");
is("an unknown speed is shown as itself, not relabelled", speedWords("hourly"), "updates: hourly");

// The case that produced this (VA on daily, data 18 h old): the daily limit is 37 h, so 18 h is on time.
is("daily: red only past its own limit", staleAfterHours(37, 12), 37);
is("no fixed promise: the flat limit", staleAfterHours(null, 12), 12);

console.log(fail ? `\n${fail} FAILED (${pass} ok)` : `\nALL PASS (${pass} ok)`);
process.exit(fail ? 1 : 0);
