// Opens every bill page, every War Room bill page and every member page of one state, the way a person clicking through
// the site does, and says which ones are broken. A steps file for tools/verify_site/run.mjs (which opens the main pages).
// The list of pages comes from the state's own sheet, never from what the site shows, so a page the site lost is a problem too.
//
// Broken = never shows the bill's number or the member's name; empty; still loading, or an error, after WAIT_MS; a value that did not fill in
// ("undefined", "[object Object]"); a script error or warning; a failed request; a link to a bill or member we have no page for.
//
// ASSUMED, how it breaks, what notices:
//   * the site's own error wordings (SAYS_BROKEN). If one is reworded, the page still fails for not showing its number or name.
//   * a page that is broken from the first is broken for good: after GIVE_UP in a row that kind stops. The rest count as not opened, which report.py tells.
//   * the sheet's list is whole: its length is checked against the sheet's own count of rows, asked for separately.

export const KINDS = ["bills", "war-room", "legislators"];
const WORKERS = 4, WAIT_MS = 20000, GIVE_UP = 40;
export const SAYS_BROKEN = /Something went wrong|Couldn.t (?:load|check)|could not be shown|not in this session's bill list/;
const NOT_FILLED_IN = /\bundefined\b|\bNaN\b|\bInvalid Date\b|\[object |\[date\]|\[name\]|\{\{/;

/** CSV -> rows. Quoted cells may hold commas, quotes and new lines. */
export function csvRows(text) {
  const rows = [[]]; let cell = "", quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) { if (c !== '"') cell += c; else if (text[i + 1] === '"') { cell += '"'; i++; } else quoted = false; }
    else if (c === '"') quoted = true;
    else if (c === "," || c === "\n") { rows.at(-1).push(cell); cell = ""; if (c === "\n") rows.push([]); }
    else if (c !== "\r") cell += c;
  }
  rows.at(-1).push(cell);
  return rows.filter((r) => r.some((x) => x.trim() !== ""));
}

/** The columns `cols` of a tab, A first; checked against the sheet's own count. Throws when they still differ on the third look: a job may be writing the tab. */
async function column(page, tab, cols, pause) {
  const ask = async (tq) => {
    const [status, text] = await page.evaluate(async (u) => { const r = await fetch(u); return [r.status, await r.text()]; }, `/api/sheet?tab=${tab}&tq=${encodeURIComponent(tq)}`);
    if (status !== 200) throw new Error(`the ${tab} tab could not be read (${status})`);
    return csvRows(text);
  };
  for (let look = 1; ; look++) {
    const [head, ...rows] = await ask(`select ${cols}`);
    // the header row is left out by name: when every column is text, Google counts it as one more row
    const count = await ask(`select count(A) where A <> '${head?.[0] ?? ""}'`);
    const got = rows.filter((r) => r[0].trim()).map((r) => r.map((c) => c.trim())), want = count.at(-1)?.[0] ?? "none";
    if (got.length && got.length === Number(want)) return got;
    if (look === 3) throw new Error(`the ${tab} tab gave ${got.length} rows and says it holds ${want}`);
    await new Promise((r) => setTimeout(r, pause));
  }
}

/** Everything the state should have a page for: { kind: [{ path, shows }] }. `shows` = what the page must say to be that page. */
export async function lists(page, problem, pause = 20000) {
  const bills = [...new Set((await column(page, "Bill_Tracker", "A", pause)).map((r) => r[0].replace(/\s+/g, "")))];
  // a member who changed chambers keeps the pages of their earlier ids too: bills still name those (the tab's Other IDs)
  const ids = (id, other) => {
    try { return [id, ...JSON.parse(other || "[]")]; } catch { problem(`/legislators/${id}`, "the member's earlier ids (Other IDs) could not be read"); return [id]; }
  };
  const listed = await column(page, "Legislators", "A,B,I", pause);
  // without a name there is nothing to look for on the page, so any page at all would pass for theirs
  for (const [id, name] of listed) if (!/[a-z]/i.test(name.normalize("NFD"))) problem(`/legislators/${id}`, "the list gives no name to look for");
  const members = [...new Map(listed.flatMap(([id, name, other]) => ids(id, other).map((x) => [x, name])))];
  const bill = (kind) => bills.map((id) => ({ path: `/${kind}/${encodeURIComponent(id)}`, shows: { bill: id } }));
  return { bills: bill("bills"), "war-room": bill("war-room"), legislators: members.map(([id, name]) => ({ path: `/legislators/${encodeURIComponent(id)}`, shows: { name } })) };
}

/** Runs in the page: go to `path`, wait until it shows what it should, and return what is on it. */
const visit = async ({ path, shows, broken, wait, stay }) => {
  const plain = (s) => s.normalize("NFD").toLowerCase().replace(/[^a-z]/g, "");
  const is = shows.bill ? new RegExp(`(^|[^A-Za-z])${shows.bill.replace(/^([A-Za-z]+)/, "$1\\s*")}(?!\\d)`, "i") : null;
  const part = () => {
    if (path.startsWith("/bills/")) return document.querySelector(".card.bv-pop") ?? document.querySelector("main") ?? document.body;
    return document.querySelector(".lg-v6")?.shadowRoot ?? document.querySelector("main") ?? document.body;
  };
  const read = () => { const p = part(); return p instanceof ShadowRoot ? [...p.children].filter((e) => e.tagName !== "STYLE").map((e) => e.innerText || "").join("\n") : p.innerText || ""; };
  // read from the attribute: a link inside a drawing (SVG) has no plain a.href
  const goesTo = (a) => { const h = a.getAttribute("href"); return URL.canParse(h, document.baseURI) ? new URL(h, document.baseURI).href : h; };
  let before = stay ? null : read(); const err = new RegExp(broken);
  if (!stay && shows.name && plain(before).includes(plain(shows.name))) {   // the same member under another id is the same text: leave the page first
    history.pushState({}, "", "/search"); dispatchEvent(new PopStateEvent("popstate"));
    for (let i = 0, last = before, calm = 0; i < wait / 25 && calm < 4; i++) { await new Promise((r) => setTimeout(r, 25)); const now = read(); calm = now !== before && now === last ? calm + 1 : 0; last = now; }
    before = read();
  }
  if (!stay) { history.pushState({ from: "/search" }, "", path); dispatchEvent(new PopStateEvent("popstate")); }
  const t0 = performance.now(); let text = "", same = 0, right = false;
  while (performance.now() - t0 < wait) {
    await new Promise((r) => setTimeout(r, 25));
    const now = read();
    same = now === text ? same + 1 : 0; text = now;
    right = now !== before && (is ? is.test(now) : plain(now).includes(plain(shows.name)));
    if (right && !/Loading/.test(now) && same >= (shows.bill ? 2 : 8)) return { text, links: [...part().querySelectorAll("a[href]")].map(goesTo) };
    if (err.test(now) && same >= 80) break;                    // two seconds of the same error: it is not going to fill in
  }
  return { text, right, late: true, links: [] };
};

const decodes = (s) => { try { decodeURIComponent(new URL(s).pathname); return true; } catch { return false; } };

/** Opens every page in `todo`; problem(path, what) for each broken one. Returns { expected, opened } by kind. `opened` counts the pages that were looked at. */
export async function openAll({ page, base, todo, problem, wait = WAIT_MS, giveUp = GIVE_UP }) {
  const expected = {}, opened = {}, links = new Map();
  for (const kind of KINDS) {
    const left = [...todo[kind]]; expected[kind] = left.length; opened[kind] = 0;
    let row = 0;                                               // broken pages in a row, over all workers
    await Promise.all(Array.from({ length: WORKERS }, async () => {
      const p = await page.context().newPage(); let seen = [];
      const asked = new Set(), settled = (r) => asked.delete(r);        // requests still waiting for their answer
      const told = new WeakSet();                              // answered with an error already: its unread body being dropped is the same fault
      p.on("request", (r) => asked.add(r)); p.on("requestfinished", settled);
      p.on("requestfailed", (r) => { settled(r); if (!told.has(r)) seen.push(`${r.failure()?.errorText ?? "no reason given"} asking for ${new URL(r.url()).pathname}`); });
      p.on("pageerror", (e) => seen.push(`script error: ${e.message}`));
      p.on("console", (m) => { if (["error", "warning"].includes(m.type()) && !/Failed to load resource/.test(m.text())) seen.push(`console ${m.type()}: ${m.text().slice(0, 200)}`); });
      p.on("response", (r) => { if (r.status() >= 400) { told.add(r.request()); seen.push(`${r.status()} from ${new URL(r.url()).pathname}`); } });
      await p.goto(`${base}/search`, { waitUntil: "networkidle" });
      while (left.length && row < giveUp) {
        const { path, shows } = left.shift(); const wrong = []; const loose = seen.splice(0);
        for (const s of new Set(loose)) problem("between pages", s);
        try {
          const look = { path, shows, broken: SAYS_BROKEN.source, wait };
          let got = await p.evaluate(visit, look);
          // a part of a page can stay blank, without a "Loading", while its data is on the way: wait for the answers and read the page again
          for (const end = Date.now() + wait; asked.size && !got.late;) {
            while (asked.size && Date.now() < end) await new Promise((r) => setTimeout(r, 25));
            if (asked.size) { wrong.push(`no answer from ${new URL([...asked][0].url()).pathname} after ${wait / 1000} seconds`); asked.clear(); break; }
            got = await p.evaluate(visit, { ...look, stay: true });
          }
          const says = got.text.match(new RegExp(`.*(?:${SAYS_BROKEN.source}).*`))?.[0];
          if (!got.text.trim()) wrong.push("the page is empty");
          else if (says) wrong.push(`the page says: ${says.trim().slice(0, 160)}`);
          else if (got.late) wrong.push(!got.right ? "the page never showed what it is about" : /Loading/.test(got.text) ? "the page is still loading" : "the page never stopped changing");
          const hole = got.text.split("\n").find((l) => NOT_FILLED_IN.test(l));
          if (hole) wrong.push(`a value is missing its text: ${hole.match(NOT_FILLED_IN)[0]}`);
          for (const l of got.links) if (!links.has(l)) links.set(l, path);
          opened[kind]++;
        } catch (e) { wrong.push(`could not be opened: ${(e?.message || String(e)).split("\n")[0].slice(0, 160)}`); }
        wrong.push(...new Set(seen.splice(0)));
        for (const w of wrong) problem(path, w);
        row = wrong.length ? row + 1 : 0;
      }
      await new Promise((r) => setTimeout(r, 1000));                // what the last page still had to say
      for (const s of new Set(seen.splice(0))) problem("after the last page", s);
      await p.close();
    }));
    if (left.length) problem(left[0].path, `opening stopped after ${giveUp} broken pages in a row`);
  }
  const have = new Set(KINDS.flatMap((k) => todo[k].map((x) => decodeURIComponent(x.path))));
  for (const [href, from] of links) {
    if (!URL.canParse(href) || !decodes(href)) { problem(from, `a link that is no address: ${href.slice(0, 120)}`); continue; }
    const url = new URL(href), to = decodeURIComponent(url.pathname);
    if (url.origin === new URL(base).origin && KINDS.some((k) => to.startsWith(`/${k}/`)) && !have.has(to)) problem(from, `links to a page that does not exist: ${to}`);
  }
  return { expected, opened };
}

export default async ({ page, base, state, problem }) => {
  await page.goto(`${base}/search`, { waitUntil: "networkidle" });
  const said = await openAll({ page, base, todo: await lists(page, problem), problem });
  console.log(state, KINDS.map((k) => `${k} ${said.opened[k]} of ${said.expected[k]}`).join(", "));
  return said;
};
