/** Five positions, the star and the history (worker/positions.js), on a REAL SQLite engine built from migrations/.
 *  Run: node worker/test_positions.mjs   (needs Node 22.5+ for node:sqlite; CI's web-build job has 24) */
import fs from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { POSITIONS_SQL, STANCE_LABEL, __resetPositionsForTest, changePosition, ensurePositionTables, listPositions,
  positionHistory, validateChange } from "./positions.js";

let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  ok ? pass++ : fail++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`}`);
};
const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf8");
const statements = (text) => text.replace(/^--.*$/gm, "").split(";").map((s) => s.replace(/\s+/g, " ").trim()).filter(Boolean);

/** The database as it is before 0006, with one saved row of each old kind. */
function oldDb() {
  const sql = new DatabaseSync(":memory:");
  const files = fs.readdirSync(new URL("../migrations/", import.meta.url)).filter((f) => f.endsWith(".sql")).sort();
  for (const f of files.filter((x) => x < "0006")) sql.exec(read(`../migrations/${f}`));
  sql.exec(`INSERT INTO users (email, display_name, created_at) VALUES ('dana@example.org', 'Dana Reed', 'x')`);
  const add = sql.prepare("INSERT INTO positions VALUES ('VA', '20271', ?, ?, ?, 'dana@example.org')");
  ["supporting", "watching", "opposing", "involved"].forEach((s, i) => add.run(`HB${i + 1}`, s, `2026-11-0${i + 1}`));
  const stmt = (text, args = []) => ({
    bind: (...a) => stmt(text, a),
    async first() { return sql.prepare(text).get(...args) ?? null; },
    async all() { return { results: sql.prepare(text).all(...args) }; },
    async run() { return { meta: { changes: Number(sql.prepare(text).run(...args).changes) } }; },
  });
  const DB = { prepare: (t) => stmt(t), beforeBatch: null, async batch(list) {
    if (DB.beforeBatch) { const f = DB.beforeBatch; DB.beforeBatch = null; f(sql); }
    sql.exec("BEGIN");
    try { const out = []; for (const s of list) out.push(await s.run()); sql.exec("COMMIT"); return out; }
    catch (e) { sql.exec("ROLLBACK"); throw e; } } };
  return { sql, DB };
}
const at = (bill) => ({ state: "VA", session_code: "20271", bill_number: bill });
const words = (rows) => rows.map((r) => `${r.from_stance ?? "-"}${r.from_involved ? "*" : ""}>${r.to_stance ?? "-"}${r.to_involved ? "*" : ""}`);

console.log("1. One set of words, one schema");
is("the migration file is what the Worker runs", POSITIONS_SQL.map((s) => s.replace(/\s+/g, " ").trim()), statements(read("../migrations/0006_five_positions.sql")));
const page = read("../web/src/state/positions.ts").match(/STANCE_LABEL[^=]*= \{([\s\S]*?)\};/)[1];
is("the page's codes and words are the Worker's", Object.fromEntries([...page.matchAll(/(\w+): "([^"]+)"/g)].map((m) => [m[1], m[2]])), STANCE_LABEL);

console.log("2. Nothing the team saved is lost or guessed");
__resetPositionsForTest();
const { sql, DB } = oldDb();
const before = sql.prepare("SELECT * FROM positions").all();
const got = await listPositions(DB, "VA", "20271");
is("old rows carried over", got.map((r) => [r.bill_number, r.stance, r.involved]),
  [["HB1", "support", 0], ["HB2", "watching", 0], ["HB3", "oppose", 0], ["HB4", null, 1]]);
is("who and when come along", [got[0].updated_by_name, got[0].updated_at], ["Dana Reed", "2026-11-01"]);
is("the old table is untouched", sql.prepare("SELECT * FROM positions").all(), before);
is("history starts with the old entry", words((await positionHistory(DB, "VA", "20271", "HB4")).history), ["->-*"]);
is("another state sees nothing", await listPositions(DB, "PA", "20271"), []);

console.log("3. Changes, the star and the history");
await changePosition(DB, at("HB1"), { stance: "support_if_amended" }, "lee@example.org");
is("a change is saved and dated", await (async () => { const r = (await listPositions(DB, "VA", "20271"))[0]; return [r.stance, r.updated_by_name, r.updated_at > "2026-11-01"]; })(), ["support_if_amended", null, true]);
is("both lines kept, newest first", words((await positionHistory(DB, "VA", "20271", "HB1")).history), ["support>support_if_amended", "->support"]);
await changePosition(DB, at("HB2"), { involved: 1 }, "lee@example.org");
is("the star leaves the position's name and date alone", await (async () => { const r = (await listPositions(DB, "VA", "20271"))[1]; return [r.stance, r.involved, r.updated_by_name, r.updated_at]; })(), ["watching", 1, "Dana Reed", "2026-11-02"]);
is("marking a new bill involved starts it at Watching", (await changePosition(DB, at("SB9"), { involved: 1 }, "lee@example.org")).stance, "watching");
is("marking an involved bill again changes nothing", await changePosition(DB, at("HB4"), { involved: 1 }, "lee@example.org"), { stance: null, involved: 1, unchanged: true });
is("a carried-over star can be given a position", await changePosition(DB, at("HB4"), { stance: "support" }, "lee@example.org"), { stance: "support", involved: 1 });
await changePosition(DB, at("HB3"), { stance: null, involved: 0 }, "lee@example.org");
__resetPositionsForTest(); await ensurePositionTables(DB);   // a new Worker copy starts: the copy runs again
is("a removed position stays removed after the copy runs again", (await listPositions(DB, "VA", "20271")).some((r) => r.bill_number === "HB3"), false);
is("and its history is kept, once", words((await positionHistory(DB, "VA", "20271", "HB3")).history), ["oppose>-", "->oppose"]);

console.log("4. Two people at once, and bad values");
DB.beforeBatch = (s) => s.exec("UPDATE bill_positions SET stance = 'oppose' WHERE bill_number = 'HB1'");
is("a change underneath is a conflict", await changePosition(DB, at("HB1"), { stance: "support" }, "lee@example.org"), { conflict: true });
is("a conflict writes no history", (await positionHistory(DB, "VA", "20271", "HB1")).history.length, 2);
DB.beforeBatch = (s) => s.exec("INSERT INTO bill_positions VALUES ('VA','20271','SB10','oppose',0,'x','y')");
is("so is a teammate's first entry", await changePosition(DB, at("SB10"), { stance: "support" }, "lee@example.org"), { conflict: true });
is("old words are refused", !!validateChange({ ...at("HB1"), stance: "supporting" }).error, true);
is("inherited names are refused", !!validateChange({ ...at("HB1"), stance: "toString" }).error, true);
is("an empty change is refused", !!validateChange(at("HB1")).error, true);
is("a missing state is refused", !!validateChange({ ...at("HB1"), state: undefined, stance: "support" }).error, true);
is("clearing is a real choice", validateChange({ ...at("HB1"), stance: null }), { change: { stance: null } });
for (let i = 0; i < 60; i++) await changePosition(DB, at("SB77"), { stance: i % 2 ? "support" : "oppose" }, "lee@example.org");
const long = await positionHistory(DB, "VA", "20271", "SB77");
is("a long history says older lines were left out", [long.history.length, long.more], [50, true]);

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
