// One failed read must not leave a screen stuck (audit #211). Runs the real retry.ts with a fake clock.
import { READ_WAITS_S, RECOVER_WAITS_S, START_WAITS_S, retryableStatus, withRetry } from "/tmp/retry.mjs";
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

// Every sheet read goes through sheet_read.ts, or a new reader quietly loses the second try and the time limit.
const data = join(dirname(fileURLToPath(import.meta.url)), "..");
const stray = readdirSync(data).filter((f) => f.endsWith(".ts") && f !== "sheet_read.ts" && /apiFetch\(\s*(sheetUrl|url\b|gvizUrl)/.test(readFileSync(join(data, f), "utf8")));
is("no sheet read goes around sheet_read.ts", stray, []);
process.exit(bad ? 1 : 0);
