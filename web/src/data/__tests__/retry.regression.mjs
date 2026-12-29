// One failed read must not leave a screen stuck (audit #211). Runs the real retry.ts with a fake clock.
import { READ_WAITS_S, RECOVER_WAITS_S, START_WAITS_S, keepAsking, retryableStatus, withRetry } from "/tmp/retry.mjs";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
console.warn = () => {};
let bad = 0;
const is = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) bad++; console.log(ok ? "ok  " : "FAIL", name, ok ? "" : `got ${JSON.stringify(got)} want ${JSON.stringify(want)}`); };
const run = async (answers, waits) => {
  const waited = []; let n = 0;
  const once = async () => { const a = answers[Math.min(n++, answers.length - 1)]; if (a instanceof Error) throw a; return { status: a }; };
  const out = await withRetry(once, (r) => retryableStatus(r.status), waits, async (s) => { waited.push(s); }).then((r) => r.status, (e) => e.message);
  return { out, tries: n, waited };
};
const off = new Error("Failed to fetch");
is("a good read is asked once", await run([200], READ_WAITS_S), { out: 200, tries: 1, waited: [] });
is("a dropped read is asked again", await run([off, 200], READ_WAITS_S), { out: 200, tries: 2, waited: READ_WAITS_S });
is("a server failure is asked again", await run([502, 200], READ_WAITS_S), { out: 200, tries: 2, waited: READ_WAITS_S });
is("a refusal is an answer, not asked again", await run([401], START_WAITS_S), { out: 401, tries: 1, waited: [] });
is("a tab waking up waits for the network", await run([off, off, off, 200], START_WAITS_S), { out: 200, tries: 4, waited: START_WAITS_S });
is("a real outage is still reported", await run([off], READ_WAITS_S), { out: "Failed to fetch", tries: 2, waited: READ_WAITS_S });
is("a real server failure is still reported", await run([503], READ_WAITS_S), { out: 503, tries: 2, waited: READ_WAITS_S });
is("no wait is zero, so an outage is never hammered", [...READ_WAITS_S, ...START_WAITS_S, ...RECOVER_WAITS_S].every((s) => s > 0), true);

// keepAsking: the calendar's reads (audit: one failed read stuck on Calendar, Today and the War Room).
const settle = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
const asking = (answers, waits = [5, 15]) => {
  const seen = [], waited = []; let n = 0, next = null;
  const k = keepAsking(async () => { const a = answers[Math.min(n++, answers.length - 1)]; if (a instanceof Error) throw a; return a; },
    (r) => seen.push(r), (why) => seen.push(`failed: ${why}`), waits, (go, s) => { waited.push(s); next = go; return () => { next = null; }; });
  return { seen, waited, tries: () => n, tick: async () => { const g = next; next = null; g?.(); await settle(); }, ...k };
};
{ const a = asking([off, off, off, "schedule"]); await settle(); await a.tick(); await a.tick(); await a.tick(); await a.tick();
  is("a failed schedule read recovers by itself", [a.seen, a.waited, a.tries()], [["failed: Failed to fetch", "failed: Failed to fetch", "failed: Failed to fetch", "schedule"], [5, 15, 15], 4]); }
{ const a = asking([off, "schedule"]); await settle(); a.now(); await settle(); await a.tick();
  is("coming back to the tab asks at once, and only once", [a.seen, a.tries()], [["failed: Failed to fetch", "schedule"], 2]); }
{ const a = asking([off, "schedule"]); await settle(); a.stop(); await a.tick(); a.now(); await settle();
  is("a closed screen stops asking", [a.seen, a.tries()], [["failed: Failed to fetch"], 1]); }

// Every sheet read goes through sheet_read.ts, or a new reader quietly loses the second try and the time limit.
const data = join(dirname(fileURLToPath(import.meta.url)), "..");
const stray = readdirSync(data).filter((f) => f.endsWith(".ts") && f !== "sheet_read.ts" && /apiFetch\(\s*(sheetUrl|url\b|gvizUrl)/.test(readFileSync(join(data, f), "utf8")));
is("no sheet read goes around sheet_read.ts", stray, []);
process.exit(bad ? 1 : 0);
