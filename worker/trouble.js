/**
 * How often the site's reads fail for real visitors, and how each one ended (2026-12-29).
 *
 * WHY. A read that failed left one line in the visitor's own browser and nowhere else, so nobody could say how often a
 * page breaks, or whether a fix helped. The owner: "how about it doesnt break in the first place".
 *
 * WHAT. One row per hour, state, thing read and ending, with a count; one row per failure a page tells us about. No person, bill, address or text is ever stored.
 *   read      a read that reached Google. The "out of how many". Kept in memory and written in groups, so a few are lost
 *             when Cloudflare stops an instance: the true number is this or higher, and a rate from it is never flattering.
 *   again     worked on our server's second try
 *   copy      Google failed; the last good copy was sent
 *   failed    Google failed and there was no copy
 *   unreached the page could not reach our server, then did (told by the page afterwards)
 *   gaveup    the page used all its tries and got nothing (told by the page afterwards)
 *   unsaved   a team entry was held in the browser because it could not be stored yet (told by the page)
 * /api/health gives the last 24 hours, the guard turns it into a Health row (tools/verification/site_probe.py).
 *
 * The tables are made on first use, as positions.js does; migrations/0007_site_trouble.sql holds the same statements.
 */
export const TROUBLE_SQL = `CREATE TABLE IF NOT EXISTS site_trouble (
  hour  TEXT NOT NULL CHECK (hour GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]'),
  state TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  what  TEXT NOT NULL,
  how   TEXT NOT NULL CHECK (how IN ('read','again','copy','failed','unreached','gaveup','unsaved')),
  n     INTEGER NOT NULL,
  PRIMARY KEY (hour, state, what, how)
)`;
/** What pages tell us: one row per failure under the id the page gave it, so one that arrives twice is one row. */
export const REPORT_SQL = `CREATE TABLE IF NOT EXISTS site_report (
  id    TEXT PRIMARY KEY CHECK (length(id) BETWEEN 8 AND 64),
  hour  TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  what  TEXT NOT NULL,
  how   TEXT NOT NULL CHECK (how IN ('unreached','gaveup','unsaved'))
)`;
const FROM_PAGE = new Set(["unreached", "gaveup", "unsaved"]);
const WHAT = /^[A-Za-z0-9_ ]{1,64}$/;
const KEEP_DAYS = 90, GROUP = 25, GROUP_MS = 60_000, REPORT_MAX = 200;

const hourOf = (now) => new Date(now).toISOString().slice(0, 13);

let made = false;
let held = new Map(), heldSince = 0;   // reads not written yet, in this instance
export const __resetTroubleForTest = () => { made = false; held = new Map(); heldSince = 0; };

async function ready(env) {
  if (made) return;
  await env.DB.batch([env.DB.prepare(TROUBLE_SQL), env.DB.prepare(REPORT_SQL)]);
  made = true;
}

const works = (env) => env.DB && /^[A-Z]{2}$/.test(env.BILL_TRACKER_STATE || "");
const tooOld = (now) => hourOf(now - KEEP_DAYS * 86_400_000);

async function write(env, rows, now) {
  if (!works(env)) return;
  await ready(env);
  const hour = hourOf(now);
  await env.DB.batch([
    ...rows.map(([what, how, n]) => env.DB.prepare(
      `INSERT INTO site_trouble (hour, state, what, how, n) VALUES (?1, ?2, ?3, ?4, ?5)
       ON CONFLICT (hour, state, what, how) DO UPDATE SET n = n + ?5`).bind(hour, env.BILL_TRACKER_STATE, what, how, n)),
    env.DB.prepare("DELETE FROM site_trouble WHERE hour < ?").bind(tooOld(now)),
  ]);
}

/** Count one read and how it ended ("" = first try). Never throws: counting must not break the read it counts. */
export async function countRead(env, what, how = "", now = Date.now()) {
  held.set(what, (held.get(what) || 0) + 1);
  if (!heldSince) heldSince = now;
  let total = 0;
  for (const n of held.values()) total += n;
  if (!how && total < GROUP && now - heldSince < GROUP_MS) return;
  const rows = [...held].map(([w, n]) => [w, "read", n]);
  if (how) rows.push([what, how, 1]);
  held = new Map(); heldSince = 0;
  try { await write(env, rows, now); } catch (e) { console.error("trouble_not_counted", JSON.stringify(rows), String(e)); }
}

/** What a page may report: known endings, plain names, each under its own id. Anything else is refused whole. */
export function validateReport(body) {
  const items = body?.items;
  if (!Array.isArray(items) || !items.length || items.length > REPORT_MAX) return { error: `items must be a list of 1 to ${REPORT_MAX}` };
  for (const i of items) {
    if (typeof i?.id !== "string" || !/^[A-Za-z0-9-]{8,64}$/.test(i.id) || typeof i.what !== "string" || !WHAT.test(i.what) || !FROM_PAGE.has(i.how)
        || !Number.isSafeInteger(i.age) || i.age < 0) return { error: "an item is not one we know" };
  }
  return { items: items.map(({ id, what, how, age }) => ({ id, what, how, age })) };
}
/** Each failure is filed under the hour it happened, which may be days ago: someone can close the page and come back later.
 *  The page sends its age, not its time, so a visitor's wrong clock doesn't matter. */
export async function saveReport(env, items, now = Date.now()) {
  if (!works(env)) throw new Error("nowhere to store a report");   // the page keeps it and asks again
  await ready(env);
  await env.DB.batch([
    env.DB.prepare(`INSERT INTO site_report (id, hour, state, what, how)
       SELECT json_extract(value, '$.id'), json_extract(value, '$.hour'), ?1, json_extract(value, '$.what'), json_extract(value, '$.how') FROM json_each(?2) WHERE true
       ON CONFLICT (id) DO NOTHING`).bind(env.BILL_TRACKER_STATE,
      JSON.stringify(items.map(({ id, what, how, age }) => ({ id, what, how, hour: hourOf(now - Math.min(age, (KEEP_DAYS + 1) * 86_400_000)) })))),
    env.DB.prepare("DELETE FROM site_report WHERE hour < ?").bind(tooOld(now)),
  ]);
}

/** The last 24 hours by ending, with the failures by thing read; null when it can't be read (never "no trouble"). */
export async function lastDay(env, now = Date.now()) {
  if (!env.DB || !env.BILL_TRACKER_STATE) return null;
  try {
    await ready(env);
    const { results } = await env.DB.prepare(
      `SELECT what, how, SUM(n) AS n FROM (
         SELECT what, how, n FROM site_trouble WHERE state = ?1 AND hour > ?2
         UNION ALL SELECT what, how, 1 FROM site_report WHERE state = ?1 AND hour > ?2) GROUP BY what, how ORDER BY what, how`,
    ).bind(env.BILL_TRACKER_STATE, hourOf(now - 86_400_000)).all();
    const out = { read: 0, again: 0, copy: 0, failed: 0, unreached: 0, gaveup: 0, unsaved: 0, where: {} };
    for (const r of results ?? []) {
      out[r.how] += r.n;
      if (r.how !== "read") out.where[r.what] = { ...out.where[r.what], [r.how]: r.n };
    }
    return out;
  } catch (e) {
    console.error("trouble_not_read", String(e));
    return null;
  }
}
