// Design match: the built site's page must be PIXEL-IDENTICAL to the page the owner approved.
//
// Owner, 2026-12-19: "i want exactly how we designed it, not close enough ... we need to ensure 1 to 1 everytime."
// So there is no tolerance here and no judgment: the approved demo (web/approved_designs/<design>/) and the site's page,
// fed the same data, are rendered by the same browser at the same sizes, the compared region is cut out of each, and
// ONE differing pixel fails. The words are compared too, so a failure says what differs in plain text, not only where.
//
// Run:  node tools/design_match/check.mjs <design> <site-dist-dir> <state> [out-dir]
//   e.g. node tools/design_match/check.mjs legislator_page web/dist-pa PA /tmp/dm
// Exit 0 = identical at every viewport; 1 = any difference (details + diff images in out-dir); 2 = could not run.
import http from "node:http"; import fs from "node:fs"; import path from "node:path";
import { fileURLToPath } from "node:url"; import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const [, , DESIGN, DIST, STATE = "VA", OUT = "/tmp/design_match"] = process.argv;
if (!DESIGN || !DIST) { console.error("usage: check.mjs <design> <site-dist-dir> <state> [out-dir]"); process.exit(2); }
const DIR = path.join(ROOT, "web", "approved_designs", DESIGN);
// the approved file, checked against its manifest sha256 (loadApproved throws on any change), with the listed
// amendments (later owner-approved site-wide changes) applied, exactly as the site build applies them
const { loadApproved, amendedApprovedHtml } = await import("./approved_port.mjs");
let A0;
try { A0 = loadApproved(DIR); } catch (e) { console.error(e.message); process.exit(2); }
const manifest = A0.manifest;
for (const a of manifest.amendments || []) console.log(`amendment applied to both sides (${a.approved_on}): ${a.css}`);
const approvedHtml = amendedApprovedHtml(A0, fs.readFileSync(path.join(DIR, manifest.approved), "utf8"));
// what the site must show, and the data it is fed for the comparison (the demo's own data, served as the site's data)
const SITE = JSON.parse(fs.readFileSync(path.join(DIR, "site.json"), "utf8"));
// --self-test <identical|one_letter>: compare the approved page with itself, or with a one-letter change, to prove the
// check neither fails on nothing nor passes on a difference (CI runs both before the real comparison)
const SELF = process.argv.includes("--self-test") ? process.argv[process.argv.indexOf("--self-test") + 1] : "";
// site_one_letter: the real site, fed the approved data with ONE letter of the member's name changed (must fail):
// proves the site side of the comparison is sensitive too, not only the approved side
if (SELF === "identical" || SELF === "one_letter") SITE.route = SELF === "one_letter" ? "/__approved_one_letter" : "/__approved";
else if (SELF && SELF !== "site_one_letter") { console.error(`unknown self-test ${SELF}`); process.exit(2); }
fs.mkdirSync(OUT, { recursive: true });

// ---- the real built site behind the real Worker, signed in, with the comparison data served in place of live data ----
const worker = (await import(ROOT + "/worker/index.js")).default;
const { createSession, COOKIE } = await import(ROOT + "/worker/session.js");
const sessions = new Map();
const DB = { prepare(sql) { let a = []; const st = { bind: (...x) => { a = x; return st; },
  async run() { if (/^INSERT INTO sessions/.test(sql)) sessions.set(a[0], { email: a[1], name: a[2], created_at: a[3], seen_at: a[4], expires_at: a[5] }); return {}; },
  async first() { if (/FROM sessions/.test(sql)) return sessions.get(a[0]) ?? null; if (/FROM users/.test(sql)) return { email: a[0], display_name: SITE.signedInName, district_house: "1", district_senate: "1" }; return null; },   // a COMPLETE profile (state/profile.ts), so the first-run form stays closed
  async all() { return { results: [] }; } }; return st; } };
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".html": "text/html" };
const ASSETS = { fetch: async (req) => { const u = new URL(req.url); let f = path.join(ROOT, DIST, decodeURIComponent(u.pathname));
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(ROOT, DIST, "index.html");
  return new Response(fs.readFileSync(f), { headers: { "content-type": TYPES[path.extname(f)] || "text/html" } }); } };
const PORT = 8840 + Math.floor(Math.random() * 100);
const env = { GOOGLE_CLIENT_ID: "t", TEAM_EMAILS: "check@example.org", DB, ASSETS, BILL_TRACKER_STATE: STATE, SPREADSHEET_ID: SITE.sheet || "x" };
const srv = http.createServer(async (req, res) => {
  if (req.url === "/__approved") { res.writeHead(200, { "content-type": "text/html; charset=utf-8" }); res.end(approvedHtml); return; }
  // the check's own self-test (CI runs it first): the approved page with ONE letter changed must fail
  if (req.url === "/__approved_one_letter") { res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
    res.end(approvedHtml.replace(">Shade by<", ">Shade bv<")); return; }
  const r = new Request(`http://localhost:${PORT}` + req.url, { method: req.method, headers: req.headers });
  const out = await worker.fetch(r, env, {}); const h = {}; out.headers.forEach((v, k) => { h[k] = v; });
  res.writeHead(out.status, h); res.end(Buffer.from(await out.arrayBuffer()));
}).listen(PORT);

// --serve: only serve the approved page (/__approved) and the site (fed the same data) for a person or a probe to open
if (process.argv.includes("--serve")) {
  const cookie = (await createSession(DB, "check@example.org", SITE.signedInName, Date.now())).split(";")[0].split("=")[1];
  console.log(`serving on http://localhost:${PORT}  approved: /__approved  site: ${SITE.route}  cookie ${COOKIE}=${cookie}`);
  await new Promise(() => {});
}
const browser = await chromium.launch();
let failed = 0;
try {
  const cookie = (await createSession(DB, "check@example.org", SITE.signedInName, Date.now())).split(";")[0].split("=")[1];
  // DM_WIDTHS=1000,1366: extra widths for a robustness sweep (diagnostics only; CI uses the manifest's)
  const extra = (process.env.DM_WIDTHS || "").split(",").filter(Boolean).map((x) => [Number(x), 900]);
  for (const [w, h] of [...manifest.compare.viewports, ...extra]) {
    const shot = async (url, setup) => {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, reducedMotion: "reduce" });
      await ctx.addCookies([{ name: COOKIE, value: cookie, domain: "localhost", path: "/", secure: true, httpOnly: true, sameSite: "Strict" }]);
      const p = await ctx.newPage(); const errs = []; p.on("pageerror", (e) => errs.push(e.message));
      if (setup) await setup(p);
      await p.goto(url, { waitUntil: "networkidle" });
      await p.waitForSelector(manifest.compare.region, { timeout: 20000 });
      // The header above the compared region is the SITE's chrome, not this design, and its height differs between the
      // demo and the site (the site's is 154.5px: a half pixel shifts every glyph's anti-aliasing below it). Both sides
      // get the same header height, so the region starts on the same pixel; nothing inside the region is touched.
      await p.addStyleTag({ content: `${manifest.compare.chrome} { height: ${manifest.compare.chrome_height}px !important; overflow: hidden !important; box-sizing: border-box !important; }` });
      // DM_EXTRA_CSS (diagnostics only, never set in CI): extra CSS for both sides, to test what a difference comes from
      // DM_SITE_CSS: the same, on the site's side only
      const extra = (process.env.DM_EXTRA_CSS || "") + (url.includes("/__approved") ? "" : (process.env.DM_SITE_CSS || ""));
      if (extra) {
        await p.addStyleTag({ content: extra });
        await p.evaluate((css) => { for (const n of document.querySelectorAll("*")) if (n.shadowRoot) {
          const st = document.createElement("style"); st.textContent = css; n.shadowRoot.appendChild(st); } }, extra);
      }
      await p.waitForTimeout(600);
      // the same room below the page's top on both sides: the site header and the demo's header differ in height,
      // and the page sizes its map to the screen left under the header, so the viewport is measured from the top of
      // the compared region, not from the top of the window
      const top = await p.evaluate((sel) => document.querySelector(sel).getBoundingClientRect().top + window.scrollY, manifest.compare.region);
      if (top !== manifest.compare.chrome_height) throw new Error(`${url}: the compared region starts at y=${top}, not ${manifest.compare.chrome_height} (something else sits above it)`);
      await p.setViewportSize({ width: w, height: h + top }); await p.waitForTimeout(300);
      // the whole page in one frame (no scrolling, so nothing sticky moves), then the compared region cut from it.
      // The page re-fits its map to the window on resize, so grow the window until the page stops growing.
      for (let i = 0, last = -1; i < 6; i++) {
        const full = await p.evaluate(() => document.documentElement.scrollHeight);
        if (full === last) break;
        await p.setViewportSize({ width: w, height: full }); await p.waitForTimeout(300); last = full;
      }
      if (await p.evaluate(() => window.scrollY) !== 0) throw new Error(`${url}: page scrolled; the screenshot would not be one frame`);
      // the compared region laid out afresh on both sides at the same moment, just before the picture. Chrome rounds a
      // half-pixel line inside a scroll container by when that container was last laid out: on CI at 1180px the jump
      // bar's 0.5px hairline (225.828px on both sides, identical boxes, identical layers) drew on row 225 in the demo
      // and row 226 on the site, and any fresh layout of the site's side moved it to 225. Taking the region out of the
      // layout and putting it back changes no style and no design; both sides are then drawn the same way, as the
      // approved page's script already is (docs/workflow/approved_designs.md).
      const before = await p.evaluate(() => document.documentElement.scrollHeight);
      await p.evaluate((sel) => { const e = document.querySelector(sel); const d = e.style.display;
        e.style.display = "none"; void e.offsetHeight; e.style.display = d; void e.offsetHeight; }, manifest.compare.region);
      await p.waitForTimeout(300);
      if (await p.evaluate(() => document.documentElement.scrollHeight) !== before) throw new Error(`${url}: the page changed height when laid out afresh`);
      const el = await p.$(manifest.compare.region);
      const png = await el.screenshot({ animations: "disabled" });
      // the words: a page drawn inside a shadow root (the site runs the approved file in one) is read from there
      const text = (await el.evaluate((e, sel) => {
        const host = [...e.querySelectorAll("*")].find((n) => n.shadowRoot);
        return ((host && host.shadowRoot.querySelector(sel)) || e).innerText;
      }, manifest.compare.region)).split("\n").map((s) => s.trim()).filter(Boolean);
      // every element's box inside the region, to fractions of a pixel, so a failure can name the element that sits on
      // a differing row (CI's images can't always be opened where the fix is made; the log always can)
      const boxes = await el.evaluate((e) => {
        const host = [...e.querySelectorAll("*")].find((n) => n.shadowRoot);
        const scope = host ? host.shadowRoot : e;
        const r0 = e.getBoundingClientRect();
        return [...scope.querySelectorAll("*")].map((n) => {
          const r = n.getBoundingClientRect();
          const cls = typeof n.className === "string" ? n.className.trim().split(/\s+/).slice(0, 2).join(".") : "";
          return { who: n.tagName.toLowerCase() + (n.id ? "#" + n.id : "") + (cls ? "." + cls : ""),
                   top: +(r.top - r0.top).toFixed(3), bottom: +(r.bottom - r0.top).toFixed(3), left: +(r.left - r0.left).toFixed(1), w: +r.width.toFixed(1) };
        }).filter((b) => b.w > 0);
      });
      await ctx.close();
      return { png, text, errs, boxes };
    };
    const A = await shot(`http://localhost:${PORT}/__approved`);
    const B = await shot(`http://localhost:${PORT}${SITE.route}`, async (p) => {
      for (const [pattern, file] of Object.entries(SITE.serve || {})) {
        let body = file === "@fixture" ? JSON.stringify(A0.fixture) : fs.readFileSync(path.join(DIR, file));
        if (SELF === "site_one_letter") { const f = JSON.parse(body); f.DATA.member.name = f.DATA.member.name.replace(/.$/, (c) => (c === "x" ? "y" : "x")); body = JSON.stringify(f); }
        await p.route(`**${pattern}`, (r) => r.fulfill({ status: 200, contentType: "application/json", body }));
      }
    });
    fs.writeFileSync(path.join(OUT, `${w}_approved.png`), A.png); fs.writeFileSync(path.join(OUT, `${w}_site.png`), B.png);
    // pixel compare in the browser itself (no image library): decode both, count every differing pixel, paint a diff
    const cmp = await browser.newPage();
    const r = await cmp.evaluate(async ([a, b]) => {
      const load = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
      const [ia, ib] = await Promise.all([load(a), load(b)]);
      const W = Math.max(ia.width, ib.width), H = Math.max(ia.height, ib.height);
      const px = (img) => { const c = new OffscreenCanvas(W, H); const x = c.getContext("2d"); x.fillStyle = "#ff00ff"; x.fillRect(0, 0, W, H);
        x.drawImage(img, 0, 0); return x.getImageData(0, 0, W, H).data; };
      const da = px(ia), db = px(ib);
      const out = new OffscreenCanvas(W, H), ox = out.getContext("2d"); const d = ox.createImageData(W, H);
      let diff = 0, top = -1;
      const rows = new Map();   // y -> [count, xmin, xmax, first differing pixel's colour on each side]
      for (let i = 0; i < da.length; i += 4) {
        const same = da[i] === db[i] && da[i + 1] === db[i + 1] && da[i + 2] === db[i + 2] && da[i + 3] === db[i + 3];
        if (!same) {
          diff++; const y = Math.floor(i / 4 / W), x = (i / 4) % W; if (top < 0) top = y;
          const row = rows.get(y);
          if (row) { row[0]++; row[2] = x; } else rows.set(y, [1, x, x, `rgb(${da[i]},${da[i + 1]},${da[i + 2]})`, `rgb(${db[i]},${db[i + 1]},${db[i + 2]})`]);
        }
        d.data[i] = same ? da[i] >> 2 : 255; d.data[i + 1] = same ? da[i + 1] >> 2 : 0; d.data[i + 2] = same ? da[i + 2] >> 2 : 64; d.data[i + 3] = 255;
      }
      ox.putImageData(d, 0, 0);
      const blob = await out.convertToBlob(); const buf = new Uint8Array(await blob.arrayBuffer());
      let s = ""; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000));
      return { diff, top, sizeA: [ia.width, ia.height], sizeB: [ib.width, ib.height], png: btoa(s),
               rows: [...rows.entries()].slice(0, 12).map(([y, v]) => ({ y, n: v[0], x0: v[1], x1: v[2], approved: v[3], site: v[4] })) };
    }, [`data:image/png;base64,${A.png.toString("base64")}`, `data:image/png;base64,${B.png.toString("base64")}`]);
    await cmp.close();
    fs.writeFileSync(path.join(OUT, `${w}_diff.png`), Buffer.from(r.png, "base64"));
    // the words, line by line: what the approved page says that the site does not, and the reverse
    const onlyA = A.text.filter((l) => !B.text.includes(l)), onlyB = B.text.filter((l) => !A.text.includes(l));
    const same = r.diff === 0 && r.sizeA.join() === r.sizeB.join();
    console.log(`${same ? "IDENTICAL" : "DIFFERENT"} at ${w}px: approved ${r.sizeA.join("x")}, site ${r.sizeB.join("x")}, ` +
      `${r.diff.toLocaleString()} differing pixels${r.top >= 0 ? `, first at y=${r.top}` : ""}`);
    if (A.errs.length || B.errs.length) console.log(`  page errors: approved ${JSON.stringify(A.errs)} site ${JSON.stringify(B.errs)}`);
    if (!same) {
      failed++;
      for (const l of onlyA.slice(0, 25)) console.log(`  - approved only: ${l.slice(0, 140)}`);
      for (const l of onlyB.slice(0, 25)) console.log(`  + site only:     ${l.slice(0, 140)}`);
      if (onlyA.length + onlyB.length > 50) console.log(`  … ${onlyA.length + onlyB.length - 50} more text lines differ`);
      // where: each differing row (first 12), its colour on each side, and the elements whose top or bottom edge lies
      // within 2px of it on each side, to the fraction of a pixel -- a half-pixel offset shows up here as e.g. 224.5 vs 225
      for (const row of r.rows) {
        console.log(`  row y=${row.y}: ${row.n} px differ (x ${row.x0}-${row.x1}); approved ${row.approved}, site ${row.site}`);
        for (const [side, list] of [["approved", A.boxes], ["site", B.boxes]]) {
          const near = list.filter((b) => Math.abs(b.top - row.y) <= 2 || Math.abs(b.bottom - row.y) <= 2).slice(0, 6);
          for (const b of near) console.log(`      ${side.padEnd(8)} ${b.who.slice(0, 60)} top ${b.top} bottom ${b.bottom} left ${b.left} width ${b.w}`);
        }
      }
    }
  }
} catch (e) {
  console.error("design match could not run:", e); process.exitCode = 2;
} finally { await browser.close(); srv.close(); }
if (process.exitCode !== 2) {
  console.log(failed ? `\nFAIL: ${DESIGN} differs from the approved design at ${failed} viewport(s). Images: ${OUT}` : `\nPASS: ${DESIGN} is pixel-identical to the approved design.`);
  process.exitCode = failed ? 1 : 0;
}
