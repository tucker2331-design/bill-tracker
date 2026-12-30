// Team access, end to end in a real browser: the built SPA (web/dist) + the real Worker + a fake D1.
// Run: (cd web && npm run build) && node tools/e2e/team_access.mjs [screenshot-dir]
//
// Walks the three ways in the owner asked for (2026-12-17) and the one way that must stay shut:
//   a stranger asks to join -> an admin approves on the Team screen -> the stranger's page opens on its own;
//   a volunteer opens an invite link -> joins, and the secret leaves the address bar;
//   a used-up link says so in words and lets nobody in.
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
const { chromium } = createRequire(process.env.PLAYWRIGHT_FROM || import.meta.url)("playwright");   // the preinstalled browser, as live_refresh.mjs does
import worker from "../../worker/index.js";
import { COOKIE, createSession } from "../../worker/session.js";
import { fakeDb } from "../../worker/fake_team_d1.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const SHOTS = process.argv[2] || null;
const DIST = ROOT + "/web/dist";
const PORT = 8793;
const DB = fakeDb();
const ASSETS = { fetch: async (req) => { const u = new URL(req.url); let f = path.join(DIST, u.pathname);
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(DIST, "index.html");
  const ct = f.endsWith(".js") ? "text/javascript" : f.endsWith(".css") ? "text/css" : f.endsWith(".svg") ? "image/svg+xml" : "text/html";
  return new Response(fs.readFileSync(f), { headers: { "content-type": ct } }); } };
const OWNER = "owner@example.org";
const env = { GOOGLE_CLIENT_ID: "test-client", OWNER_EMAILS: OWNER, BILL_TRACKER_STATE: "VA", DB, ASSETS };
const srv = http.createServer(async (req, res) => {
  const chunks = []; for await (const c of req) chunks.push(c);
  const r = new Request(`http://localhost:${PORT}` + req.url, { method: req.method, headers: req.headers,
    body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks) });
  const out = await worker.fetch(r, env, {});
  const h = {}; out.headers.forEach((v, k) => { h[k] = v; });
  res.writeHead(out.status, h); res.end(Buffer.from(await out.arrayBuffer()));
}).listen(PORT);

let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed++; console.log(ok ? "PASS" : "FAIL", name, detail); };
const b = await chromium.launch();
const pageAs = async (email) => {
  // A complete profile on file (state/profile.ts: two names and both districts), so the first-run form (a modal) is not open over the screen under test.
  if (!DB.users.has(email)) DB.users.set(email, { display_name: `${email.split("@")[0]} Tester`, home_state: "VA", district_house: "1", district_senate: "1" });
  const sc = await createSession(DB, email, email.split("@")[0], Date.now());
  const ctx = await b.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: SHOTS ? 2 : 1 });
  await ctx.addCookies([{ name: COOKIE, value: sc.split(";")[0].split("=")[1], domain: "localhost", path: "/",
    secure: true, httpOnly: true, sameSite: "Strict" }]);
  const p = await ctx.newPage();
  p.on("pageerror", (e) => { failed++; console.log("FAIL pageerror", e.message); });
  return p;
};
const text = async (p) => (await p.textContent("body")).replace(/\s+/g, " ");
const shot = async (p, name) => { if (SHOTS) await p.screenshot({ path: path.join(SHOTS, name), fullPage: true }); };

try {
  // 1. A stranger: the join panel, not a broken app.
  const eve = await pageAs("eve@example.org");
  await eve.goto(`http://localhost:${PORT}/`);
  await eve.waitForSelector("text=not on the Virginia team", { timeout: 8000 }).catch(() => {});
  let t = await text(eve);
  check("stranger sees the join panel", /not on the Virginia team yet/.test(t), t.slice(0, 120));
  check("…and no app chrome", !/War Room|Calendar/.test(t));
  await shot(eve, "1_join_panel.png");
  await eve.fill("textarea", "Policy intern, Richmond office");
  await eve.click("text=Ask to join");
  await eve.waitForSelector("text=waiting for an admin", { timeout: 5000 }).catch(() => {});
  t = await text(eve);
  check("asking shows 'waiting for an admin'", /waiting for an admin/.test(t), t.slice(0, 120));
  await shot(eve, "2_pending.png");

  // 2. The owner's Team screen: the request is there; approve it; make an invite link.
  const owner = await pageAs(OWNER);
  await owner.goto(`http://localhost:${PORT}/team`);
  await owner.waitForSelector("text=Asking to join", { timeout: 8000 }).catch(() => {});
  t = await text(owner);
  check("owner sees the Team tab", (await owner.locator("nav a", { hasText: "Team" }).count()) === 1);
  check("owner sees eve's request and note", /eve@example\.org/.test(t) && /Policy intern/.test(t), t.slice(0, 160));
  await owner.selectOption("select >> nth=0", "5");
  await owner.click("text=Make link");
  await owner.waitForSelector("input[aria-label='Invite link']", { timeout: 5000 });
  const link = await owner.inputValue("input[aria-label='Invite link']");
  check("a link is made, secret in the #fragment", /\/#invite=[0-9a-f]{64}$/.test(link), link.replace(/[0-9a-f]{64}/, "<secret>"));
  await shot(owner, "3_team_screen.png");
  await owner.click("text=Approve");
  await owner.waitForSelector("text=Asking to join", { state: "detached", timeout: 5000 }).catch(() => {});
  t = await text(owner);
  check("approved: eve moves to Members", !/Asking to join/.test(t) && /eve@example\.org/.test(t));

  // 3. Eve's page opens on its own when she comes back to it.
  await eve.evaluate(() => window.dispatchEvent(new Event("focus")));
  await eve.waitForSelector("nav", { timeout: 5000 }).catch(() => {});
  t = await text(eve);
  check("eve's page opens after approval, no reload", /War Room/.test(t) && !/waiting for an admin/.test(t), t.slice(0, 120));
  check("a member does not see the Team tab", (await eve.locator("nav a", { hasText: "Team" }).count()) === 0);

  // 4. An invite link: a volunteer joins; the secret leaves the address bar.
  const val = await pageAs("val@example.org");
  await val.goto(link.replace(/^https?:\/\/[^/]+/, `http://localhost:${PORT}`));
  await val.waitForSelector("nav", { timeout: 8000 }).catch(() => {});
  t = await text(val);
  check("invite link: the volunteer is in", /War Room/.test(t), t.slice(0, 120));
  check("…and the secret is gone from the URL", !val.url().includes("invite="), val.url());

  // 4b. The connection drops while the link is being accepted: the link is not lost, the next visit uses it.
  const dee = await pageAs("dee@example.org");
  await dee.route(/api\/team\/join/, (r) => r.abort(), { times: 1 });
  await dee.goto(link.replace(/^https?:\/\/[^/]+/, `http://localhost:${PORT}`));
  await dee.waitForSelector("text=not on the Virginia team", { timeout: 8000 }).catch(() => {});
  check("a dropped connection: not in yet, and the secret is gone from the URL", !/War Room/.test(await text(dee)) && !dee.url().includes("invite="));
  await dee.goto(`http://localhost:${PORT}/`);
  await dee.waitForSelector("nav", { timeout: 8000 }).catch(() => {});
  check("…the next visit joins with the same link", /War Room/.test(await text(dee)));
  check("…and the browser has let go of the secret", (await dee.evaluate(() => localStorage.getItem("bt.invite"))) === null);

  // 5. A one-use link, spent: the next person is told why, and stays out.
  const one = await (await fetch(`http://localhost:${PORT}/api/team/invites`, { method: "POST",
    headers: { cookie: `${COOKIE}=${(await createSession(DB, OWNER, "o", Date.now())).split(";")[0].split("=")[1]}`,
      "x-bt-client": "1", "content-type": "application/json" }, body: JSON.stringify({ max_uses: 1 }) })).json();
  const a = await pageAs("first@example.org");
  await a.goto(`http://localhost:${PORT}/#invite=${one.token}`);
  await a.waitForSelector("nav", { timeout: 8000 }).catch(() => {});
  const z = await pageAs("second@example.org");
  await z.goto(`http://localhost:${PORT}/#invite=${one.token}`);
  await z.waitForSelector("text=used up", { timeout: 8000 }).catch(() => {});
  t = await text(z);
  check("spent link: says 'used up', in words", /used up/.test(t), t.slice(0, 140));
  check("…and the app stays closed", !/War Room/.test(t));
  await shot(z, "4_used_up.png");
} finally {
  await b.close();
  srv.close();
}
console.log(failed ? `\n${failed} FAILED` : "\nALL PASS");
process.exit(failed ? 1 : 0);
