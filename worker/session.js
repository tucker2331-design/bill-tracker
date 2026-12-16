/**
 * Login sessions — so a signed-in person STAYS signed in (owner 2026-12-16).
 *
 * THE BUG THIS FIXES: the browser held Google's ID token in memory and sent it on every call. Google's ID tokens
 * live one hour, so an hour after sign-in the next call (the background freshness poll, which fires the moment
 * the tab regains focus) got a 401 and the app signed the person out. From the chair it looked like "I stepped
 * away and it logged me out", and a page that cannot poll never refreshes its data either. A reload also signed
 * you out, because memory does not survive one. The owner's standing rule (docs/ideas/war_room_scoping.md, the
 * auth section): after the first login it is automatic, via a session cookie.
 *
 * THE DESIGN: the Google token is verified ONCE (POST /api/session), then traded for a random session id held in
 * an HttpOnly cookie. Page scripts cannot read it, which keeps the property the in-memory design was protecting
 * (one XSS must not be a stolen identity that outlives the page). Only the id's SHA-256 is stored, so a leaked
 * database row cannot be replayed as a cookie.
 *
 *   - Sliding 30 days (server-side), capped at 90 from sign-in; the cookie itself lives the 90 days. Membership is still checked on EVERY request from TEAM_EMAILS,
 *     so taking someone off the list cuts them off at once, cookie or not.
 *   - SameSite=Strict + a required header on cookie-authenticated writes (CSRF_HEADER): a cross-site page can
 *     neither send the cookie nor set the header.
 *   - The table is created by migrations/0004_sessions.sql AND ensured here with the same IF NOT EXISTS
 *     statement, because migrations are applied by hand and a missing table must not sign everyone out
 *     (the 0002 deploy-order lesson, Codex #243). If D1 is down the browser keeps the old one-hour token path:
 *     a session that cannot be stored degrades to today's behaviour, never to "nobody can sign in".
 */

export const COOKIE = "__Host-bt_session";
export const CSRF_HEADER = "x-bt-client";
const DAY = 86_400_000;
const IDLE_MS = 30 * DAY;      // sliding window
const MAX_MS = 90 * DAY;       // absolute cap from sign-in
const TOUCH_MS = DAY;          // write `seen_at` at most once a day per session (D1 write budget)

const DDL = `CREATE TABLE IF NOT EXISTS sessions (
  id_hash    TEXT PRIMARY KEY,
  email      TEXT NOT NULL,
  name       TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  seen_at    INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
)`;

let ensured = false;   // per isolate
async function ensureTable(db) {
  if (ensured) return;
  await db.prepare(DDL).run();
  ensured = true;
}
export const __resetForTest = () => { ensured = false; };

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
export async function sha256hex(s) {
  return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
}

/** The raw session id from the Cookie header, or "". Only our cookie name; anything malformed reads as none. */
export function readCookie(request) {
  const raw = request.headers.get("Cookie") || "";
  for (const part of raw.split(";")) {
    const i = part.indexOf("=");
    if (i < 0) continue;
    if (part.slice(0, i).trim() === COOKIE) {
      const v = part.slice(i + 1).trim();
      return /^[0-9a-f]{64}$/.test(v) ? v : "";
    }
  }
  return "";
}

const cookie = (value, maxAgeSec) =>
  `${COOKIE}=${value}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=${maxAgeSec}`;
export const clearCookie = () => cookie("", 0);

/** Start a session for a VERIFIED email. Returns the Set-Cookie value. */
export async function createSession(db, email, name, now = Date.now()) {
  await ensureTable(db);
  const id = hex(crypto.getRandomValues(new Uint8Array(32)));
  await db.prepare("DELETE FROM sessions WHERE expires_at < ?").bind(now).run();   // housekeeping, cheap
  await db.prepare(
    "INSERT INTO sessions (id_hash, email, name, created_at, seen_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
  ).bind(await sha256hex(id), email, name, now, now, now + IDLE_MS).run();
  // The cookie lives the ABSOLUTE cap; the server enforces the 30-day idle limit. A 30-day cookie would be dropped
  // by the browser at day 30 however active the person was, because the slide only moved the D1 row (PR #298 review).
  return cookie(id, Math.floor(MAX_MS / 1000));
}

/**
 * The session's {email, name}, or null. Null on ANY failure -- callers reject on null, never treat it as anonymous
 * (the sentinel-collision trap, assumptions_audit #53). Slides the expiry at most once a day.
 */
export async function lookupSession(db, id, now = Date.now()) {
  if (!db || !id) return null;
  await ensureTable(db);
  const h = await sha256hex(id);
  const row = await db.prepare("SELECT email, name, created_at, seen_at, expires_at FROM sessions WHERE id_hash = ?")
    .bind(h).first();
  if (!row) return null;
  if (row.expires_at < now || row.created_at + MAX_MS < now) {
    await db.prepare("DELETE FROM sessions WHERE id_hash = ?").bind(h).run();
    return null;
  }
  if (now - row.seen_at > TOUCH_MS) {
    const exp = Math.min(now + IDLE_MS, row.created_at + MAX_MS);
    await db.prepare("UPDATE sessions SET seen_at = ?, expires_at = ? WHERE id_hash = ?").bind(now, exp, h).run();
  }
  return { email: row.email, name: row.name };
}

export async function endSession(db, id) {
  if (!db || !id) return;
  await ensureTable(db);
  await db.prepare("DELETE FROM sessions WHERE id_hash = ?").bind(await sha256hex(id)).run();
}
