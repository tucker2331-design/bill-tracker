// Opens the REAL site the way a signed-in person does, so a change is checked by using it, not only by tests.
// The built site runs behind the real Worker code, with a throwaway in-memory database built from the real
// migrations, and reads the live sheet (read-only). Nothing is deployed and nothing live is written.
//
//   npm run build --prefix web                       (VA; for another state see the verify skill)
//   node tools/verify_site/run.mjs --state VA --dist web/dist --out <folder> [--pages /,/search] [--steps file.mjs]
//
// Every page is opened at desktop and phone width and FAILS on: a script error, a console error, a failed request to
// our own server, sideways scrolling, or an empty page. --steps runs your own clicks after that: the file exports
// default async ({ page, base, shot }) => {...} and throws when something is wrong.
// --json <file> also saves what was found, written only once everything has been opened: no file means it stopped partway.
// Exit 0 = every page and step passed; 1 = something failed (listed); 2 = could not run.
import fs from "node:fs"; import http from "node:http"; import path from "node:path";
import { createRequire } from "node:module"; import { DatabaseSync } from "node:sqlite";
import { fileURLToPath, pathToFileURL } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const arg = (name, dflt) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; };
const quit = (why) => { console.error(`could not run: ${why}`); process.exit(2); };
const STATE = arg("state", "VA"), OUT = arg("out");
const DIST = path.resolve(arg("dist", path.join(ROOT, "web", "dist")));
if (!OUT) quit("--out <folder> is required (where the screenshots go)");
if (!fs.existsSync(path.join(DIST, "index.html"))) quit(`no built site in ${DIST}; build it first`);
fs.mkdirSync(OUT, { recursive: true });

// the state's own settings file is found by the state it names, so a new state needs no edit here
const conf = fs.readdirSync(ROOT).filter((f) => /^wrangler(\..+)?\.toml$/.test(f))
  .map((f) => fs.readFileSync(path.join(ROOT, f), "utf8"))
  .find((t) => new RegExp(`^\\s*BILL_TRACKER_STATE\\s*=\\s*"${STATE}"`, "m").test(t));
const sheet = conf?.match(/^\s*SPREADSHEET_ID\s*=\s*"([^"]+)"/m)?.[1];
if (!sheet) quit(`no wrangler file names a sheet for state ${STATE}`);

const sql = new DatabaseSync(":memory:");
for (const f of fs.readdirSync(path.join(ROOT, "migrations")).filter((f) => f.endsWith(".sql")).sort()) {
  sql.exec(fs.readFileSync(path.join(ROOT, "migrations", f), "utf8"));
}
const stmt = (text, args = []) => ({
  bind: (...a) => stmt(text, a),
  async first() { return sql.prepare(text).get(...args) ?? null; },
  async all() { return { results: sql.prepare(text).all(...args), meta: {} }; },
  async run() { const r = sql.prepare(text).run(...args); return { results: [], meta: { changes: Number(r.changes) } }; },
});
const DB = { prepare: (t) => stmt(t),
  async batch(list) { sql.exec("BEGIN"); try { const out = []; for (const s of list) out.push(await s.run()); sql.exec("COMMIT"); return out; }
    catch (e) { sql.exec("ROLLBACK"); throw e; } } };

const EMAIL = "check@example.org", now = new Date().toISOString();
sql.prepare("INSERT INTO users (email, display_name, home_state, district_house, district_senate, districts_confirmed_at, created_at) VALUES (?,?,?,?,?,?,?)")
  .run(EMAIL, "Check Person", STATE, "1", "1", now, now);
const worker = (await import(pathToFileURL(path.join(ROOT, "worker", "index.js")))).default;
const { createSession, COOKIE } = await import(pathToFileURL(path.join(ROOT, "worker", "session.js")));
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".html": "text/html" };
const ASSETS = { fetch: async (req) => {
  let f = path.join(DIST, decodeURIComponent(new URL(req.url).pathname));
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(DIST, "index.html");
  return new Response(fs.readFileSync(f), { headers: { "content-type": TYPES[path.extname(f)] || "application/octet-stream" } });
} };
const env = { GOOGLE_CLIENT_ID: "local-check", TEAM_EMAILS: EMAIL, OWNER_EMAILS: EMAIL, DB, ASSETS, BILL_TRACKER_STATE: STATE, SPREADSHEET_ID: sheet,
  ...(process.env.GCP_CREDENTIALS && { GCP_SA_JSON: process.env.GCP_CREDENTIALS }) };   // in GitHub: read the sheet the way the live site does
const server = http.createServer(async (req, res) => {
  try {
    const chunks = []; for await (const c of req) chunks.push(c);
    const body = chunks.length ? Buffer.concat(chunks) : undefined;
    const out = await worker.fetch(new Request(`${base}${req.url}`, { method: req.method, headers: req.headers, body }), env, { waitUntil() {} });
    const h = {}; out.headers.forEach((v, k) => { h[k] = v; });
    res.writeHead(out.status, h); res.end(Buffer.from(await out.arrayBuffer()));
  } catch (e) { console.error(`server error on ${req.url}: ${e?.stack || e}`); res.writeHead(500); res.end("local server error"); }
});
await new Promise((ok) => server.listen(0, "localhost", ok));
const base = `http://localhost:${server.address().port}`;
const session = (await createSession(DB, EMAIL, "Check Person", Date.now())).split(";")[0].split("=")[1];

const { chromium } = createRequire(import.meta.url)("playwright");
const browser = await chromium.launch();
const problems = []; let stepsSaid = null;
const problem = (where, what) => problems.push({ where, what });
const SIZES = { desktop: { width: 1280, height: 900 }, phone: { width: 390, height: 844 } };
async function open(size) {
  const ctx = await browser.newContext({ viewport: SIZES[size] });
  await ctx.addCookies([{ name: COOKIE, value: session, domain: "localhost", path: "/", secure: true, httpOnly: true, sameSite: "Strict" }]);
  const page = await ctx.newPage(); const seen = [];
  page.on("pageerror", (e) => seen.push(`script error: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) seen.push(`console error: ${m.text().slice(0, 200)}`); });
  page.on("response", (r) => { if (r.url().startsWith(base) && r.status() >= 400) seen.push(`${r.status()} from ${new URL(r.url()).pathname}${new URL(r.url()).search.slice(0, 80)}`); });
  return { ctx, page, seen };
}
// Without --pages: every main page, plus one real bill and one real member, taken from the links the site itself lists.
const PICKED = { "/war-room": (href) => [href, href.replace("/war-room/", "/bills/")], "/legislators": (href) => [href] };
const pages = arg("pages") ? arg("pages").split(",").map((p) => (p.startsWith("/") ? p : `/${p}`)) : ["/", "/calendar", "/search", "/war-room", "/legislators", "/health", "/team"];
await Promise.all(Object.keys(SIZES).map(async (size) => {   // both widths at once; pages one after another
  const todo = [...pages];
  for (const route of todo) {          // a list page adds the page it leads to
    const { ctx, page, seen } = await open(size);
    try {
      await page.goto(base + route, { waitUntil: "networkidle", timeout: 45000 });
      // a quiet network is not a finished page: a big state's data is still being read while the page says "Loading…"
      await page.waitForFunction(() => !/^\s*Loading\b/m.test(document.body.innerText), null, { timeout: 30000 })
        .catch(() => seen.push("still says Loading after 30 seconds"));
      const look = await page.evaluate(() => ({ words: document.body.innerText.trim().length,
        failed: (document.body.innerText.match(/.*Couldn.t load.*/) || [])[0],   // the site's one wording for a failed load
        sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth }));
      if (look.failed) seen.push(`the page says: ${look.failed}`);
      if (look.words < 80) seen.push(`almost empty page (${look.words} characters)`);
      if (look.sideways > 1) seen.push(`scrolls sideways by ${look.sideways}px`);
      if (!arg("pages") && PICKED[route]) {
        const href = await page.evaluate((r) => document.querySelector(`main a[href^="${r}/"]`)?.getAttribute("href"), route);
        if (href) todo.push(...PICKED[route](href)); else console.log(`note ${size.padEnd(7)} ${route} lists nothing to open, so no page behind it was checked`);
      }
    } catch (e) { seen.push(`did not finish loading: ${e.message.split("\n")[0]}`); }
    const file = path.join(OUT, `${size}_${route.replace(/\W+/g, "_").replace(/^_|_$/g, "") || "today"}.png`);
    await page.screenshot({ path: file });
    console.log(`${seen.length ? "FAIL" : "ok  "} ${size.padEnd(7)} ${route}  ${file}`);
    for (const s of new Set(seen)) { console.log(`       ${s}`); problem(`${size} ${route}`, s); }
    await ctx.close();
  }
}));
if (arg("steps")) {
  const { page, seen, ctx } = await open("desktop");
  try {
    stepsSaid = await (await import(pathToFileURL(path.resolve(arg("steps"))))).default({ state: STATE, problem, page, base,
      shot: (name) => page.screenshot({ path: path.join(OUT, `${name}.png`) }) });
  } catch (e) { seen.push(`step failed: ${e.message.split("\n")[0]}`); }
  for (const s of new Set(seen)) problem("steps", s);
  console.log(`${seen.length ? "FAIL" : "ok  "} steps ${seen.join(" | ")}`);
  await ctx.close();
}
await browser.close(); server.close();
if (arg("json")) fs.writeFileSync(arg("json"), JSON.stringify({ state: STATE, steps: stepsSaid ?? null, problems }));
console.log(problems.length ? `\n${problems.length} problem(s)` : "\nevery page passed");
process.exit(problems.length ? 1 : 0);
