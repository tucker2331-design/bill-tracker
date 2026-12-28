/** Slack digest tests (worker/alerts.js). Run: node worker/test_alerts.mjs — fetch and D1 are fakes. */
import { runAlerts, changeLines, snapshotOf, digestText, sessionFromHeaderRow, parseCsv } from "./alerts.js";
import { positionWords } from "./positions.js";
let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : ` (got ${JSON.stringify(got)}, want ${JSON.stringify(want)})`}`);
  ok ? pass++ : fail++;
};
const q = (s) => `"${String(s).replace(/"/g, '""')}"`;
const csv = (rows) => rows.map((r) => r.map(q).join(",")).join("\n");

// ---- pure pieces ----
const row = ["HB1515", "In Committee", "2/6/2026", JSON.stringify({ tally: "5-Y 3-N", location: "Rules", date: "2/6/2026" }), JSON.stringify([{ date: "2027-01-20", committee: "Rules" }])];
const snap = snapshotOf(row);
is("snapshot vote text", snap.voteText, "5-Y 3-N in Rules (2/6/2026)");
is("snapshot hearing text", snap.hearingText, "2027-01-20, Rules");
is("no change -> no lines", changeLines(snap, snap), []);
is("status change line", changeLines({ ...snap, status: "Prefiled" }, snap), ["status is now In Committee"]);
is("hearing dropped line", changeLines(snap, { ...snap, hearing: "", hearingText: "" }), ["no hearing scheduled now"]);
is("digest template", digestText([{ bill: "HB1515", lines: ["status is now X"] }], { HB1515: "support" }),
   "Bill updates from LIS\n• *HB 1515* (support) — status is now X");
is("digest words: star and position", [positionWords({ involved: 1, stance: "support_if_amended" }), positionWords({ involved: 1, stance: null }), positionWords({ involved: 0, stance: "oppose" })],
   ["involved · support if amended", "involved", "oppose"]);
is("session found by content", sessionFromHeaderRow(["Bill", "Title", "", JSON.stringify({ universe_count: 3, session_code: "20261" })]), "20261");
is("no payload -> null", sessionFromHeaderRow(["Bill", "Title"]), null);
is("csv parser keeps JSON commas", parseCsv(csv([["a", '{"x":1,"y":"z"}']]))[0][1], '{"x":1,"y":"z"}');

// ---- a fake D1 ----
function fakeDb(positions) {
  const alertState = new Map();
  return {
    alertState,
    prepare(sql) {
      const st = { sql, args: [], bind(...a) { st.args = a; return st; },
        async all() {
          if (sql.includes("FROM bill_positions p")) return { results: positions.filter((p) => p.state === st.args[0] && p.session_code === st.args[1]) };
          if (sql.includes("FROM alert_state")) return { results: [...alertState].filter(([k]) => k.startsWith(`${st.args[1]}|`)).map(([k, snapshot]) => ({ bill_number: k.split("|")[1], snapshot })) };
          return { results: [] };
        },
        async run() { if (!/INTO alert_state/.test(sql)) return; alertState.set(`${st.args[1]}|${st.args[2]}`, st.args[3]); } };
      return st;
    },
    batches: [],
    async batch(stmts) { if (stmts.length > 100) throw new Error("D1: too many statements in one batch"); if (/INTO alert_state/.test(stmts[0].sql)) this.batches.push(stmts.length); for (const s of stmts) await s.run(); },
  };
}

let sheetRows, slackOk = true, headerRow, slackPosts = [];
globalThis.fetch = async (url, init = {}) => {
  const u = String(url);
  if (u.startsWith("https://hooks.slack.test")) { slackPosts.push(JSON.parse(init.body).text); return new Response("ok", { status: slackOk ? 200 : 500 }); }
  const p = new URL(u).searchParams;
  // Wire-accurate: a column-select answer has NO header row, it starts at the first matching data row (Codex #244).
  const body = p.get("range") ? csv([headerRow]) : csv(sheetRows);
  return new Response(body, { status: 200, headers: { "content-type": "text/csv" } });
};
const positions = [
  { state: "VA", session_code: "20261", bill_number: "HB1515", stance: "support" },
  { state: "VA", session_code: "20251", bill_number: "HB1", stance: "oppose" },   // an OLD session: must be ignored
];
const env = { DB: fakeDb(positions), SLACK_WEBHOOK_URL: "https://hooks.slack.test/x", SPREADSHEET_ID: "S", BILL_TRACKER_STATE: "VA" };
// the REAL Bill_Tracker row 1 shape: A..T data headers, metadata cells further right
const REAL_HEADER = ["Bill", "Title", "Status (LIS)", "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over",
  "Last Committee", "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)"];
const payload = (sess) => JSON.stringify({ universe_count: 1, session_code: sess });
headerRow = [...REAL_HEADER, "", payload("20261")];
sheetRows = [row];

let r = await runAlerts(env);
is("first run seeds silently (select has no header row)", [r.alerted, slackPosts.length, env.DB.alertState.has("20261|HB1515")], [0, 0, true]);
is("old-session position ignored", r.watched, 1);
r = await runAlerts(env);
is("nothing changed -> nothing sent", [r.alerted, slackPosts.length], [0, 0]);
sheetRows = [["HB1515", "Reported from Rules", "1/20/2027", row[3], "[]"]];
r = await runAlerts(env);
is("a change sends ONE digest", [r.alerted, slackPosts.length], [1, 1]);
is("digest text", slackPosts[0], "Bill updates from LIS\n• *HB 1515* (support) — status is now Reported from Rules · no hearing scheduled now");
sheetRows = [["HB1515", "Passed House", "1/25/2027", row[3], "[]"]];
slackOk = false;
let threw = false; try { await runAlerts(env); } catch { threw = true; }
is("Slack refusal throws", threw, true);
is("…and the snapshot is NOT advanced (retried next cycle)", JSON.parse(env.DB.alertState.get("20261|HB1515")).status, "Reported from Rules");
slackOk = true;
r = await runAlerts(env);
is("retry succeeds next cycle", [r.alerted, JSON.parse(env.DB.alertState.get("20261|HB1515")).status], [1, "Passed House"]);
// a NEW session reusing a bill number: first sighting again, never compared with last session's HB1515
positions.push({ state: "VA", session_code: "20271", bill_number: "HB1515", stance: "support" });
headerRow = [...REAL_HEADER, "", payload("20271")];
sheetRows = [["HB1515", "Prefiled", "12/1/2026", "", "[]"]];
slackPosts = [];
r = await runAlerts(env);
is("new session, same number -> silent first sighting (Codex #244)", [r.alerted, slackPosts.length, env.DB.alertState.has("20271|HB1515")], [0, 0, true]);
is("…and the old session's snapshot is untouched", JSON.parse(env.DB.alertState.get("20261|HB1515")).status, "Passed House");
// a moved column is caught on row 1
headerRow = [...REAL_HEADER.slice(0, 2), "Outcome", ...REAL_HEADER.slice(3), "", payload("20271")];
threw = false; try { await runAlerts(env); } catch { threw = true; }
is("a moved column -> refuses to guess", threw, true);
// Pennsylvania's sheet names its own publisher in column C (Codex #267): same position, accepted
headerRow = [...REAL_HEADER.slice(0, 2), "Status (PA General Assembly)", ...REAL_HEADER.slice(3), "", payload("20271")];
threw = false; try { await runAlerts(env); } catch { threw = true; }
is("PA's 'Status (PA General Assembly)' column C is accepted (position is the contract)", threw, false);
// more than 100 watched bills: chunked batches
headerRow = [...REAL_HEADER, "", payload("20271")];
for (let i = 1; i <= 150; i++) positions.push({ state: "VA", session_code: "20271", bill_number: `SB${i}`, stance: "watching" });
sheetRows = Array.from({ length: 150 }, (_, i) => [`SB${i + 1}`, "Prefiled", "12/1/2026", "", "[]"]).concat([["HB1515", "Prefiled", "12/1/2026", "", "[]"]]);
env.DB.batches.length = 0;
r = await runAlerts(env);
is("151 bills -> batches of at most 100 (Gemini #244)", env.DB.batches, [100, 51]);
headerRow = ["Bill", "Title"];
threw = false; try { await runAlerts(env); } catch { threw = true; }
is("no session in the sheet -> refuses to run", threw, true);
is("not configured -> skipped", (await runAlerts({ DB: env.DB })).skipped, "not_configured");
is("bad state config -> skipped", (await runAlerts({ ...env, BILL_TRACKER_STATE: "va" })).skipped, "not_configured");

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
