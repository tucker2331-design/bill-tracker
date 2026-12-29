// Plants each way a page can be broken in a small pretend site, and checks that the opener notices every one and nothing else.
// Run: node tools/page_check/open_all.regression.mjs   (CI: design_match.yml, which has the browser). No network.
import http from "node:http"; import { createRequire } from "node:module";
import { openAll, lists, csvRows } from "./open_all.mjs";
const { chromium } = (process.env.PLAYWRIGHT_FROM ? createRequire(process.env.PLAYWRIGHT_FROM) : createRequire(import.meta.url))("playwright");
let bad = 0;
const is = (what, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) bad++; console.log(`${ok ? "ok  " : "FAIL"} ${what}${ok ? "" : `\n     got  ${JSON.stringify(got)}\n     want ${JSON.stringify(want)}`}`); };

// The pretend site: like the real one it changes page without reloading, a bill sits in .card.bv-pop, a member's page in a shadow root.
const SITE = `<!doctype html><main></main><script>
const main = document.querySelector("main"), plant = JSON.parse(sessionStorage.plant || "{}");
function draw() {
  const [, kind, id] = location.pathname.split("/").map(decodeURIComponent), how = plant[location.pathname] ?? "fine";
  if (!id) { main.textContent = "Search"; return; }
  const names = { M1: "Ann O'Neil", M2: "José Ruiz", "ocd/3": "Kim Lee", OLD1: "Ann O'Neil" };
  const good = kind === "legislators" ? "<h1>" + names[id] + "</h1><a href='/bills/HB1'>HB1</a>" : "<h1>" + id.replace(/(\\D+)/, "$1 ") + "</h1><a href='/legislators/M1'>Ann O'Neil</a>";
  const html = { fine: good, late: "Loading…", empty: "", stuck: good + "<p>Loading…</p>", crash: "Something went wrong rendering this view.", lost: "HB7 is not in this session's bill list.",
    other: "<h1>HB 99</h1>", hole: good + "<p>Sponsor: undefined</p>", script: good, warns: good, request: good, after: good, cut: good, half: good, garbled: good + "<a href='/bills/%E0%A4%A'>x</a>", nowhere: good + "<a href='https://'>site</a>", part: good, silent: good, link: good + "<a href='/bills/HB404'>HB404</a>", near: good + "<a href='HB404'>HB404</a><svg><a href='/bills/HB406'><text>HB406</text></a></svg><a href='https://example.org/bills/HB405'>elsewhere</a>" }[how];
  if (kind === "bills") main.innerHTML = "<div class='card bv-pop'>" + html + "</div>";
  else if (kind === "legislators") { main.innerHTML = "<div class='lg-v6'></div>"; main.firstChild.attachShadow({ mode: "open" }).innerHTML = "<div>" + html + "</div>"; }
  else main.innerHTML = html;
  if (how === "late") setTimeout(() => { main.querySelector(".bv-pop").innerHTML = good; }, 300);
  if (how === "script") setTimeout(() => { throw new Error("planted"); });
  if (how === "part") fetch("/api/slow").then(() => main.querySelector(".bv-pop").insertAdjacentHTML("beforeend", "<p>Members: undefined</p>"));      // a part that fills in later, badly
  if (how === "half") fetch("/api/half").catch(() => {});
  if (how === "cut") fetch("/api/cut").catch(() => {});       // the site itself says nothing about it
  if (how === "silent") fetch("/api/never");
  if (how === "after") setTimeout(() => { throw new Error("planted late"); }, 400);
  if (how === "warns") console.warn("Legislators: read failed");
  if (how === "request") fetch("/api/gone");
}
addEventListener("popstate", draw); draw();
</script>`;
let sheet = {};
const server = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  if (u.pathname === "/api/sheet") { const a = sheet[`${u.searchParams.get("tab")}|${u.searchParams.get("tq").startsWith("select count") ? "count" : "rows"}`]; res.writeHead(a ? 200 : 502); return res.end(a ?? "no"); }
  if (u.pathname === "/api/slow") return setTimeout(() => res.end("ok"), 700);
  if (u.pathname === "/api/never") return;
  if (u.pathname === "/api/cut") return req.socket.destroy();
  if (u.pathname === "/api/half") { res.writeHead(500, { "content-length": "9" }); res.write("no"); return setTimeout(() => req.socket.destroy(), 100); }
  if (u.pathname.startsWith("/api")) { res.writeHead(500); return res.end(); }
  res.writeHead(200, { "content-type": "text/html; charset=utf-8" }); res.end(u.pathname === "/favicon.ico" ? "" : SITE);
});
await new Promise((ok) => server.listen(0, "localhost", ok));
const base = `http://localhost:${server.address().port}`, browser = await chromium.launch();

const bills = (n) => Array.from({ length: n }, (_, i) => `HB${i + 1}`);
const book = (ids, members = [["M1", "Ann O'Neil"], ["M2", "José Ruiz"], ["ocd/3", "Kim Lee"]]) => ({
  bills: ids.map((id) => ({ path: `/bills/${id}`, shows: { bill: id } })), "war-room": ids.map((id) => ({ path: `/war-room/${id}`, shows: { bill: id } })),
  legislators: members.map(([id, name]) => ({ path: `/legislators/${encodeURIComponent(id)}`, shows: { name } })) });
async function run(plant, todo = book(bills(12)), opts = {}) {
  const ctx = await browser.newContext(); await ctx.addInitScript((p) => { sessionStorage.plant = p; }, JSON.stringify(plant));
  const found = [], page = await ctx.newPage();
  const said = await openAll({ page, base, todo, problem: (where, what) => found.push([where, what]), wait: 3000, ...opts });
  await ctx.close(); return { ...said, found };
}

let r = await run({ "/bills/HB3": "late" });
is("a good site, one page slow: nothing to report", r.found, []);
is("every page on the list was opened", [r.expected, r.opened], [{ bills: 12, "war-room": 12, legislators: 3 }, { bills: 12, "war-room": 12, legislators: 3 }]);
for (const [how, want] of Object.entries({ empty: "the page is empty", stuck: "the page is still loading", crash: "the page says: Something went wrong rendering this view.",
  lost: "the page says: HB7 is not in this session's bill list.", other: "the page never showed what it is about", hole: "a value is missing its text: undefined",
  script: "script error: planted", warns: "console warning: Legislators: read failed", request: "500 from /api/gone", link: "links to a page that does not exist: /bills/HB404" })) {
  for (const path of ["/bills/HB7", "/war-room/HB7", "/legislators/M2"]) is(`planted on ${path}: ${how}`, (await run({ [path]: how })).found.map(([w, s]) => [s === "script error: planted" || s.startsWith("console") || s.startsWith("500") ? path : w, s]), [[path, want]]);
}
is("a badly written address is one bad link, not the end of the run", (await run({ "/bills/HB7": "garbled" })).found.map(([w, s]) => [w, s.replace(/http:\/\/localhost:\d+/, "")]), [["/bills/HB7", "a link that is no address: /bills/%E0%A4%A"]]);
is("a link without its folder and one inside a drawing are followed too, and another site's is not", (await run({ "/bills/HB7": "near" })).found,
  [["/bills/HB7", "links to a page that does not exist: /bills/HB404"], ["/bills/HB7", "links to a page that does not exist: /bills/HB406"]]);
is("a link that is no address is reported", (await run({ "/bills/HB7": "nowhere" })).found, [["/bills/HB7", "a link that is no address: https://"]]);
is("a part that loads late, with no Loading, is waited for", (await run({ "/bills/HB7": "part" })).found, [["/bills/HB7", "a value is missing its text: undefined"]]);
is("a request nobody answers is reported", (await run({ "/bills/HB7": "silent" })).found, [["/bills/HB7", "no answer from /api/never after 3 seconds"]]);
const twice = [...Array(5)].flatMap(() => [["M1", "Ann O'Neil"], ["OLD1", "Ann O'Neil"]]);
is("the same member under an earlier id, opened next: not a fault", (await run({}, book(bills(1), twice))).found, []);
is("an error answer whose text is dropped is told once", (await run({ "/bills/HB7": "half" })).found, [["/bills/HB7", "500 from /api/half"]]);
is("a request cut off on the way is reported", (await run({ "/bills/HB7": "cut" })).found, [["/bills/HB7", "net::ERR_EMPTY_RESPONSE asking for /api/cut"]]);
is("an error after the very last page is still reported", (await run({ "/legislators/M1": "after" }, book(bills(1), [["M1", "Ann O'Neil"]]))).found, [["after the last page", "script error: planted late"]]);
r = await run(Object.fromEntries(bills(60).map((b) => [`/bills/${b}`, "empty"])), book(bills(60)), { giveUp: 8, wait: 200 });
is("everything broken: it stops early and the count says so", [r.opened.bills < 20, r.expected.bills, r.opened["war-room"], r.found.some(([, s]) => s.startsWith("opening stopped"))], [true, 60, 60, true]);

is("a quoted cell keeps its commas, quotes and line breaks", csvRows('"a","b"\n"x, ""y""\nz","2"\n'), [["a", "b"], ['x, "y"\nz', "2"]]);
const page = await (await browser.newContext()).newPage(); await page.goto(base);
const whole = { "Bill_Tracker|rows": '"Bill"\n"HB1"\n"SB 2"', "Bill_Tracker|count": '"count"\n"2"', "Legislators|rows": '"Member ID","Name","Other"\n"S1","Ann O\'Neil","[""H9""]"', "Legislators|count": '"count"\n"1"' };
const noted = [], note = (where, what) => noted.push([where, what]);
sheet = whole; const l = await lists(page, note, 0);
is("the list comes from the sheet, earlier member ids included", [l.bills.map((x) => x.path), l.legislators.map((x) => x.path)], [["/bills/HB1", "/bills/SB2"], ["/legislators/S1", "/legislators/H9"]]);
is("a healthy sheet gives nothing to report", noted, []);
sheet = { ...whole, "Legislators|rows": '"Member ID","Name","Other"\n"S1","Ann O\'Neil","[H9"' };
is("one member's unreadable earlier ids: that member is reported and still opened", [(await lists(page, note, 0)).legislators.map((x) => x.path), noted],
  [["/legislators/S1"], [["/legislators/S1", "the member's earlier ids (Other IDs) could not be read"]]]);
noted.length = 0; sheet = { ...whole, "Legislators|rows": '"Member ID","Name","Other"\n"S1","","[]"' };
await lists(page, note, 0); is("a member without a name is reported: any page would pass for theirs", noted, [["/legislators/S1", "the list gives no name to look for"]]);
const why = async (s) => { sheet = s; try { await lists(page, note, 0); return "no complaint"; } catch (e) { return e.message; } };
is("a list cut short is refused", await why({ ...whole, "Bill_Tracker|count": '"count"\n"3"' }), "the Bill_Tracker tab gave 2 rows and says it holds 3");
is("an empty list is refused", await why({ ...whole, "Legislators|rows": '"Member ID","Name","Other"', "Legislators|count": '"count"\n"0"' }), "the Legislators tab gave 0 rows and says it holds 0");
is("a sheet that can't be read is refused", await why({}), "the Bill_Tracker tab could not be read (502)");
await browser.close(); server.close();
console.log(bad ? `\n${bad} FAILED` : "\nALL PASS"); process.exit(bad ? 1 : 0);
