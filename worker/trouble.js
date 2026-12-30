/**
 * How often the site's reads fail for real visitors, and how each one ended (2026-12-29).
 *
 * WHY. A read that failed left one line in the visitor's own browser and nowhere else, so nobody could say how often a
 * page breaks, or whether a fix helped. The owner: "how about it doesnt break in the first place".
 *
 * WHAT. One row per hour, state, thing read and ending, with a count. No person, bill, address or text is ever stored.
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
/** Reports from pages already added, so one whose answer was lost on the way back is not added again. */
export const REPORT_SQL = `CREATE TABLE IF NOT EXISTS site_report (
  id    TEXT PRIMARY KEY CHECK (length(id) BETWEEN 8 AND 64),
  hour  TEXT NOT NULL,
  added INTEGER NOT NULL DEFAULT 0
)`;
const FROM_PAGE = new Set(["unreached", "gaveup", "unsaved"]);
const WHAT = /^[A-Za-z0-9_ ]{1,64}$/;
const KEEP_DAYS = 90, GROUP = 25, GROUP_MS = 60_000;

const hourOf = (now) => new Date(now).toISOString().slice(0, 13);

let made = false;
let held = new Map(), heldSince = 0;   // reads not written yet, in this instance
export const __resetTroubleForTest = () => { made = false; held = new Map(); heldSince = 0; };

async function ready(env) {
  if (made) return;
  await env.DB.batch([env.DB.prepare(TROUBLE_SQL), env.DB.prepare(REPORT_SQL)]);
  made = true;
}

/** `report`: the id of a page's report. All of it is one transaction, so a report is added whole and once, or not at all. */
async function write(env, rows, now, report = null) {
  if (!env.DB || !/^[A-Z]{2}$/.test(env.BILL_TRACKER_STATE || "") || !rows.length) return;
  await ready(env);
  const hour = hourOf(now), tooOld = hourOf(now - KEEP_DAYS * 86_400_000);
  await env.DB.batch([
    ...(report ? [env.DB.prepare("INSERT INTO site_report (id, hour) VALUES (?, ?) ON CONFLICT (id) DO NOTHING").bind(report, hour)] : []),
    ...rows.map(([what, how, n]) => env.DB.prepare(
      `INSERT INTO site_trouble (hour, state, what, how, n)
       SELECT ?1, ?2, ?3, ?4, ?5 WHERE ?6 IS NULL OR EXISTS (SELECT 1 FROM site_report WHERE id = ?6 AND added = 0)
       ON CONFLICT (hour, state, what, how) DO UPDATE SET n = n + ?5`).bind(hour, env.BILL_TRACKER_STATE, what, how, n, report)),
    ...(report ? [env.DB.prepare("UPDATE site_report SET added = 1 WHERE id = ?").bind(report)] : []),
    env.DB.prepare("DELETE FROM site_trouble WHERE hour < ?").bind(tooOld),
    env.DB.prepare("DELETE FROM site_report WHERE hour < ?").bind(tooOld),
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

/** What a page may report: known endings, plain names, sensible numbers. Anything else is refused whole. */
export function validateReport(body) {
  const items = body?.items, id = body?.id;
  if (typeof id !== "string" || !/^[A-Za-z0-9-]{8,64}$/.test(id)) return { error: "a report needs its id" };
  if (!Array.isArray(items) || !items.length || items.length > 40) return { error: "items must be a list of 1 to 40" };
  const rows = [];
  for (const i of items) {
    if (!WHAT.test(i?.what ?? "") || !FROM_PAGE.has(i?.how) || !Number.isInteger(i?.n) || i.n < 1 || i.n > 1000) return { error: "an item is not one we know" };
    rows.push([i.what, i.how, i.n]);
  }
  return { id, rows };
}
export const saveReport = (env, report, now = Date.now()) => write(env, report.rows, now, report.id);

/** The last 24 hours by ending, with the failures by thing read; null when it can't be read (never "no trouble"). */
export async function lastDay(env, now = Date.now()) {
  if (!env.DB || !env.BILL_TRACKER_STATE) return null;
  try {
    await ready(env);
    const { results } = await env.DB.prepare(
      "SELECT what, how, SUM(n) AS n FROM site_trouble WHERE state = ? AND hour > ? GROUP BY what, how ORDER BY what, how",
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
