// End-to-end: the REAL built site + the REAL Worker, with Google's sheet and D1 faked, in a real browser.
// Proves the owner's two complaints are gone: (1) away for hours -> still signed in; (2) new data appears
// without a reload -- bill data (even when the first full re-read is an older copy), and a teammate's position.
import http from "node:http"; import fs from "node:fs"; import path from "node:path";
import os from "node:os"; import { fileURLToPath } from "node:url";
import { createRequire } from "node:module"; const { chromium } = createRequire(import.meta.url)("playwright");
// Run from the repo:  npm --prefix web run build && node tools/e2e/live_refresh.mjs
// Needs Playwright with Chromium (not a CI dependency: the gate's rules are golden-tested in CI by
// web/src/data/__tests__/refresh.regression.mjs; this is the whole-page check, run before shipping a change here).
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const worker = (await import(ROOT + "/worker/index.js")).default;
const { createSession, COOKIE } = await import(ROOT + "/worker/session.js");

// ---- fake Google sheet ----
const HEADER = ["Bill", "Title", "Status (LIS)", "Outcome", "Patron", "Patron ID", "Chamber", "Crossed Over", "Last Committee",
  "Referrals", "Last Action", "Latest Vote (JSON)", "Upcoming (JSON)", "History (JSON)", "Data As Of (UTC)", "Source",
  "House Floor", "Senate Floor", "Outcome Origin", "Class", "Co-Patrons (JSON)"];
const sheet = { v: 1, stamp: "2026-12-16T06:00:00Z", titles: ["Alpha water bill", "Alpha school bill"] };
let old = null;            // the previous version, served by a "lagging" full read
let lagReads = 0;          // how many upcoming FULL reads return the old version (a stale upstream copy)
let failReads = 0;
let stallPositions = false, releaseStall = null, stalledReads = 0;   // see the http server below         // how many upcoming FULL reads fail outright (upstream error)
const q = (x) => '"' + String(x).replace(/"/g, '""') + '"';
function csv(s) {
  const rows = [HEADER];
  s.titles.forEach((t, i) => rows.push([`HB${i + 1}`, t, "in committee", "in_progress", "Del. Smith", "H001", "House", "", "Finance",
    "", "Referred", "", "[]", "[]", s.stamp, "LIS", "", "", "", "bill", "[]"]));
  return rows.map((r) => r.map(q).join(",")).join("\n");
}
const reads = { full: 0, cell: 0 };
const realFetch = globalThis.fetch;
globalThis.fetch = async (input, init) => {
  const u = new URL(typeof input === "string" ? input : input.url);
  if (u.hostname !== "docs.google.com") return realFetch(input, init);
  const tab = u.searchParams.get("sheet"), range = u.searchParams.get("range");
  const ok = (body) => new Response(body, { status: 200, headers: { "content-type": "text/csv; charset=utf-8" } });
  if (tab === "Bill_Tracker" && range === "O2") { reads.cell++; return ok(q(sheet.stamp)); }
  if (tab === "Bill_Tracker" && !range) {
    reads.full++;
    if (failReads > 0) { failReads--; return new Response("upstream error", { status: 500, headers: { "content-type": "text/html" } }); }
    if (lagReads > 0 && old) { lagReads--; return ok(csv(old)); }
    return ok(csv(sheet));
  }
  return ok("");             // every other tab: empty (the views say "unavailable", which is fine here)
};

// ---- fake D1: sessions + positions + users ----
const sessions = new Map(), positions = new Map();
const DB = { prepare(sql) { let a = []; const st = { bind: (...x) => { a = x; return st; },
  async run() {
    if (/^INSERT INTO sessions/.test(sql)) sessions.set(a[0], { email: a[1], name: a[2], created_at: a[3], seen_at: a[4], expires_at: a[5] });
    if (/^DELETE FROM sessions WHERE id_hash/.test(sql)) sessions.delete(a[0]);
    if (/^UPDATE sessions/.test(sql)) { const r = sessions.get(a[a.length - 1]); if (r) { r.seen_at = a[0]; r.expires_at = a[1]; } }
    if (/INSERT INTO bill_positions/.test(sql)) positions.set(a[2], { bill_number: a[2], stance: a[3], involved: a[4], updated_at: a[5], updated_by: a[6] });
    return { meta: { changes: 1 } }; },
  async first() { if (/FROM sessions/.test(sql)) return sessions.get(a[0]) ?? null;
    if (/FROM bill_positions/.test(sql)) return positions.get(a[2]) ?? null;
    if (/FROM users/.test(sql)) return { email: a[0], display_name: "Test Person", home_state: "VA", district_house: "1", district_senate: "1", districts_confirmed_at: "2026-12-01" }; return null; },
  async all() { if (/FROM bill_positions/.test(sql)) return { results: [...positions.values()] }; return { results: [] }; } }; return st; },
  async batch(list) { const out = []; for (const x of list) out.push(await x.run()); return out; } };

const DIST = ROOT + "/web/dist";
const ASSETS = { fetch: async (req) => { const u = new URL(req.url); let f = path.join(DIST, u.pathname);
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(DIST, "index.html");
  const ct = f.endsWith(".js") ? "text/javascript" : f.endsWith(".css") ? "text/css" : f.endsWith(".svg") ? "image/svg+xml" : "text/html";
  return new Response(fs.readFileSync(f), { headers: { "content-type": ct } }); } };
const env = { GOOGLE_CLIENT_ID: "test-client", TEAM_EMAILS: "tester@example.org", DB, ASSETS, SPREADSHEET_ID: "fake" };
const srv = http.createServer(async (req, res) => {
  const chunks = []; for await (const c of req) chunks.push(c);
  const r = new Request("http://localhost:8792" + req.url, { method: req.method, headers: req.headers, body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks) });
  const out = await worker.fetch(r, env, {});
  const h = {}; out.headers.forEach((v, k) => { h[k] = v; });
  const buf = Buffer.from(await out.arrayBuffer());
  // Stall a positions READ mid-body: headers and half the body now, the rest when the test releases it
  // (Codex #299: a save that completes while a background read's body is still streaming).
  if (stallPositions && req.method === "GET" && req.url.startsWith("/api/bill-positions")) {
    stallPositions = false;
    res.writeHead(out.status, h); res.write(buf.subarray(0, buf.length >> 1));
    await new Promise((r) => { releaseStall = r; }); stalledReads++;
    res.end(buf.subarray(buf.length >> 1)); return;
  }
  res.writeHead(out.status, h); res.end(buf);
}).listen(8792);

const results = [];
const check = (name, ok, detail = "") => { results.push([ok ? "PASS" : "FAIL", name, detail]); console.log(ok ? "PASS" : "FAIL", name, detail); };
const b = await chromium.launch();
try {
  const sc = await createSession(DB, "tester@example.org", "Tester", Date.now());
  const id = sc.split(";")[0].split("=")[1];
  const ctx = await b.newContext();
  await ctx.addCookies([{ name: COOKIE, value: id, domain: "localhost", path: "/", secure: true, httpOnly: true, sameSite: "Strict" }]);
  // full-GA scope so every bill is listed; a fake visibility switch the test can flip
  await ctx.addInitScript(() => {
    try { localStorage.setItem("bt.scope", JSON.stringify("full")); localStorage.setItem("bt.scope.raw", "full"); } catch {}
    let vis = "visible";
    Object.defineProperty(document, "visibilityState", { get: () => vis, configurable: true });
    Object.defineProperty(document, "hidden", { get: () => vis === "hidden", configurable: true });
    window.__setVis = (v) => { vis = v; document.dispatchEvent(new Event("visibilitychange")); window.dispatchEvent(new Event(v === "hidden" ? "blur" : "focus")); };
  });
  const p = await ctx.newPage();
  const errs = []; p.on("pageerror", (e) => errs.push(e.message));
  const logs = []; p.on("console", (m) => { if (/freshness|Positions|re-read/.test(m.text())) logs.push(m.text()); });
  const advance = async (ms) => { for (let left = ms; left > 0; left -= 1000) { await p.clock.runFor(Math.min(1000, left)); await new Promise((r) => setTimeout(r, 15)); } };
  await p.clock.install();
  await p.goto("http://localhost:8792/war-room/HB1");
  await advance(4000);
  const body = async () => (await p.textContent("body")).replace(/\s+/g, " ");
  let t = await body();
  check("signed in on load", !/Sign in with Google|Checking your sign-in/.test(t), t.slice(0, 100));
  check("first data shown", t.includes("Alpha water bill"), "");
  const chosen = async () => (await p.evaluate(() => document.querySelector(".pos-now b")?.textContent || "")).trim();
  check("no position set at load", (await chosen()) === "No position set", await chosen());

  // --- away for 2 hours; meanwhile a worker cycle lands, and the first full re-read is a stale copy ---
  await p.evaluate(() => window.__setVis("hidden"));
  old = JSON.parse(JSON.stringify(sheet));
  sheet.v = 2; sheet.stamp = "2026-12-16T09:00:00Z"; sheet.titles = ["Beta water bill", "Beta school bill"];
  lagReads = 1;
  // a teammate sets a position while we are away
  positions.set("HB1", { bill_number: "HB1", stance: "support", involved: 0, updated_at: new Date().toISOString(), updated_by: "teammate@example.org" });
  await p.clock.fastForward(2 * 3600e3);
  const fullBefore = reads.full;
  await p.evaluate(() => window.__setVis("visible"));
  await advance(3000);
  t = await body();
  check("still signed in after 2 hours away", !/Sign in with Google|Checking your sign-in/.test(t), t.slice(0, 80));
  check("stale first re-read not adopted (still old, will retry)", t.includes("Alpha water bill") && reads.full === fullBefore + 1, `full reads +${reads.full - fullBefore}`);
  check("teammate's position shows after coming back", (await chosen()) === "Support", await chosen());
  await advance(91_000);   // next poll
  t = await body();
  check("new bill data shows on the next poll, no reload", t.includes("Beta water bill") && !t.includes("Alpha water bill"), `full reads +${reads.full - fullBefore}`);
  // --- quiet: no further full reads while nothing changes ---
  const fullQuiet = reads.full;
  await advance(5 * 90_000);
  check("no re-download while nothing changes", reads.full === fullQuiet, `full reads +${reads.full - fullQuiet} over 5 polls`);
  // --- visible the whole time: a cycle lands, picked up within one poll ---
  sheet.stamp = "2026-12-16T12:00:00Z"; sheet.titles = ["Gamma water bill", "Gamma school bill"];
  await advance(91_000);
  t = await body();
  check("cycle while watching shows within one poll", t.includes("Gamma water bill"), "");
  // --- a cycle lands but the full read FAILS: the next poll must still pick it up ---
  sheet.stamp = "2026-12-16T15:00:00Z"; sheet.titles = ["Delta water bill", "Delta school bill"];
  failReads = 2;             // the read and its one retry (web/src/data/retry.ts READ_WAITS_S) both fail
  await advance(91_000);
  t = await body();
  check("failed full read leaves the old data on screen", t.includes("Gamma water bill"), "");
  await advance(91_000);
  t = await body();
  check("... and the next poll picks the cycle up", t.includes("Delta water bill"), "");
  // --- teammate changes a position while we watch ---
  positions.set("HB1", { bill_number: "HB1", stance: "oppose", involved: 0, updated_at: new Date().toISOString(), updated_by: "teammate@example.org" });
  await advance(121_000);
  t = await body();
  check("teammate's change shows within the team interval, no reload", (await chosen()) === "Oppose", await chosen());
  // --- a background positions read is mid-body when we save: the older read must not undo the save ---
  stallPositions = true;
  await advance(121_000);                      // team tick: quiet re-read starts, body stalls (says "opposing")
  const stalledAtSave = releaseStall !== null;
  await p.click(".pos-now .gtoggle");
  await p.click('[role=radio]:has-text("passed as written")');
  await p.click('.pos-ask button:has-text("Change position")');
  await advance(3000);                         // the save completes (server now says "supporting")
  const savedShown = await chosen();
  releaseStall?.(); releaseStall = null;
  await advance(3000);                         // the stale body finishes arriving
  check("a background read was mid-body when we saved", stalledAtSave && stalledReads === 1, `stalled=${stalledAtSave} finished=${stalledReads}`);
  check("our confirmed save is not undone by the older read", savedShown === "Support" && (await chosen()) === "Support", `after save: ${savedShown}; after stale body: ${await chosen()}`);
  check("no page errors", errs.length === 0, errs.join(" | "));
  console.log("logs:", logs.join(" || "));
  await p.screenshot({ path: path.join(os.tmpdir(), "live_refresh_end.png") });
} finally { await b.close(); srv.close(); }
const failed = results.filter((r) => r[0] === "FAIL").length;
console.log(failed ? `${failed} FAILED` : "ALL PASS"); process.exit(failed ? 1 : 0);
