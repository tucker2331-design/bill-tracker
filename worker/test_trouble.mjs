/** Counting failed reads (worker/trouble.js), on a REAL SQLite engine. Run: node worker/test_trouble.mjs (Node 22.5+) */
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { REPORT_SQL, TROUBLE_SQL, __resetTroubleForTest, countRead, lastDay, saveReport, validateReport } from "./trouble.js";
import { handleSheet } from "./sheets.js";

let pass = 0, fail = 0;
const is = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); ok ? pass++ : fail++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`}`); };
const db = () => { const sql = new DatabaseSync(":memory:");
  const stmt = (text, args = []) => ({ bind: (...a) => stmt(text, a), async all() { return { results: sql.prepare(text).all(...args) }; },
    async run() { return sql.prepare(text).run(...args); } });
  return { sql, prepare: (t) => stmt(t), async batch(l) { for (const s of l) await s.run(); } }; };
const fresh = () => { __resetTroubleForTest(); return { DB: db(), BILL_TRACKER_STATE: "PA", SPREADSHEET_ID: "S" }; };
const T = Date.parse("2027-01-05T12:30:00Z"), H = 3_600_000;
const pick = (d) => [d.read, d.again, d.copy, d.failed, d.unreached, d.gaveup, d.unsaved];
console.error = () => {};

const file = fs.readFileSync(new URL("../migrations/0007_site_trouble.sql", import.meta.url), "utf8").replace(/^--.*$/gm, "").split(";").map((x) => x.trim()).filter(Boolean);
is("the migration is what the code runs", file, [TROUBLE_SQL, REPORT_SQL]);

let env = fresh();
is("nothing counted reads as zero, not as unknown", pick(await lastDay(env, T)), [0, 0, 0, 0, 0, 0, 0]);
for (let i = 0; i < 24; i++) await countRead(env, "Bill_Tracker", "", T);
is("good reads wait to be written together", (await lastDay(env, T)).read, 0);
await countRead(env, "Sheet1", "failed", T);
is("a failure is written at once, with every read before it", pick(await lastDay(env, T)), [25, 0, 0, 1, 0, 0, 0]);
is("and says what failed", (await lastDay(env, T)).where, { Sheet1: { failed: 1 } });
await countRead(env, "Sheet1", "", T); await countRead(env, "Sheet1", "", T + 61_000);
is("a quiet site still writes its reads", (await lastDay(env, T + 61_000)).read, 27);
is("the last 24 hours only", pick(await lastDay(env, T + 25 * H)), [0, 0, 0, 0, 0, 0, 0]);
await countRead(env, "Sheet1", "failed", T + 91 * 24 * H);
is("rows older than 90 days go", env.DB.sql.prepare("SELECT COUNT(*) AS n FROM site_trouble WHERE hour < '2027-02'").get().n, 0);

env = fresh();
const ID = "0b9c6d1e-report-1", report = validateReport({ id: ID, items: [{ what: "contacts", how: "gaveup", n: 2 }, { what: "Sheet1", how: "unreached", n: 1 }] });
await saveReport(env, report, T);
is("a page's report is added", pick(await lastDay(env, T)), [0, 0, 0, 0, 1, 2, 0]);
await saveReport(env, report, T + H);
is("sent again because our answer was lost: still counted once", pick(await lastDay(env, T + H)), [0, 0, 0, 0, 1, 2, 0]);
await saveReport(env, { ...report, id: "0b9c6d1e-report-2" }, T + H);
is("another report with the same numbers is its own", pick(await lastDay(env, T + H)), [0, 0, 0, 0, 2, 4, 0]);
is("a report without an id is refused", typeof validateReport({ items: [{ what: "x", how: "gaveup", n: 1 }] }).error, "string");
for (const [n, body] of [["nothing", null], ["no list", {}], ["an empty list", { items: [] }], ["an ending only the server sees", { items: [{ what: "x", how: "failed", n: 1 }] }],
  ["text in the name", { items: [{ what: "HB17: called <b>", how: "gaveup", n: 1 }] }], ["a silly number", { items: [{ what: "x", how: "gaveup", n: 1e9 }] }], ["too many", { items: Array(41).fill({ what: "x", how: "gaveup", n: 1 }) }]]) {
  is(`refused: ${n}`, typeof validateReport(body && { id: ID, ...body }).error, "string"); }
is("a database that can't be read is unknown, not zero", await lastDay({ DB: { prepare() { throw new Error("down"); } }, BILL_TRACKER_STATE: "PA" }, T), null);

// through the real sheet route
const real = globalThis.fetch, csv = () => new Response("a", { headers: { "content-type": "text/csv" } });
const ask = async (answer, e) => { globalThis.fetch = async () => answer(); try { return (await handleSheet(new URL("https://x/api/sheet?tab=Sheet1"), e)).status; } catch { return "threw"; } };
env = fresh();
is("a good read is served", await ask(csv, env), 200);
is("Google's error page is a counted failure", [await ask(() => new Response("<html>", { status: 429, headers: { "content-type": "text/html" } }), env), (await lastDay(env)).failed], [502, 1]);
is("no answer at all is a counted failure", [await ask(() => { throw new Error("reset"); }, env), (await lastDay(env)).failed, (await lastDay(env)).read], ["threw", 2, 3]);
const broken = { ...env, DB: { prepare() { throw new Error("down"); }, batch() { throw new Error("down"); } } };
__resetTroubleForTest();
is("counting never breaks the read", await ask(csv, broken), 200);
is("nor when the read fails", await ask(() => new Response("x", { status: 500 }), broken), 502);
globalThis.fetch = real;
console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`); process.exit(fail ? 1 : 0);
