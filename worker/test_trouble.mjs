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
const item = (id, what, how, age = 0) => ({ id: `0b9c6d1e-${id}`, what, how, age });
const A = item(1, "contacts", "gaveup"), B = item(2, "contacts", "gaveup"), C = item(3, "Sheet1", "unreached");
await saveReport(env, validateReport({ items: [A, C] }).items, T);
is("what a page tells us is added", pick(await lastDay(env, T)), [0, 0, 0, 0, 1, 1, 0]);
await saveReport(env, [A, B, C], T + H);
is("told twice, by two tabs or because our answer was lost: only the new one is added", pick(await lastDay(env, T + H)), [0, 0, 0, 0, 1, 2, 0]);
await saveReport(env, [item(6, "Sheet1", "gaveup", 30 * H), item(7, "Sheet1", "gaveup", 5 * H)], T + H);
is("a failure told to us days later counts on the day it happened", [(await lastDay(env, T + H)).gaveup, (await lastDay(env, T - 24 * H)).gaveup], [3, 4]);
env.DB.sql.exec("DELETE FROM site_report WHERE id IN ('0b9c6d1e-6','0b9c6d1e-7')");
await countRead(env, "contacts", "failed", T + H);
is("our own counts and the pages' add up by thing read", (await lastDay(env, T + H)).where.contacts, { failed: 1, gaveup: 2 });
await saveReport(env, [item(4, "Sheet1", "gaveup")], T + 91 * 24 * H);
is("what pages told us goes after 90 days too", env.DB.sql.prepare("SELECT COUNT(*) AS n FROM site_report").get().n, 1);
for (const [n, body] of [["nothing", null], ["no list", {}], ["an empty list", { items: [] }], ["no id", { items: [{ what: "x", how: "gaveup", age: 0 }] }], ["no age", { items: [{ ...A, age: undefined }] }], ["an age that is not a number", { items: [{ ...A, age: "5" }] }], ["a time to come", { items: [{ ...A, age: -1 }] }], ["an ending only the server sees", { items: [item(5, "x", "failed")] }],
  ["text in the name", { items: [item(5, "HB17: called <b>", "gaveup")] }], ["a name that is not text", { items: [item(5, ["x"], "gaveup")] }], ["too many", { items: Array(201).fill(A) }]]) {
  is(`refused: ${n}`, typeof validateReport(body).error, "string"); }
is("nowhere to store it: an error, so the page keeps it", await saveReport({}, [A], T).then(() => "saved", () => "threw"), "threw");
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
