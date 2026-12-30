/**
 * F2 write path — the Worker in front of the SPA.
 *
 * THE DEPLOY RISK THIS FILE IS WRITTEN AROUND: `wrangler.toml` was assets-only. Adding `main` makes this
 * script run for every request that does NOT match a static asset — including deep links like `/search`,
 * which previously fell through to `not_found_handling = "single-page-application"` on their own. If this
 * script forgets to delegate, every deep link 404s and the live site breaks. So the default branch here is
 * "hand it back to ASSETS", and only `/api/*` is claimed.
 *
 * AUTH FAILS CLOSED, and the mechanism CHANGED 2026-07-27. Cloudflare Access was rejected on its pricing
 * MODEL, not its price: $7/user/month past 50 seats, against a user base of volunteers that grows with
 * adoption — our cost would scale with our own success at the segment least able to pay
 * (docs/architecture/verification_durability.md, "AUTH DECISION"). Replaced by application-level Google
 * sign-in, which has no per-seat cost and which we needed anyway, because the interaction log is worthless
 * without knowing WHO made contact.
 *
 * EVERY /api route except /health requires a verified identity -- reads included. `authenticate()`
 * returns null on any failure and the handler rejects on null. Two distinct reasons, both load-bearing:
 * an unauthenticated WRITE path silently accepts data that outlives the mistake, and an unauthenticated
 * READ path discloses the org's stances and its contact history to anyone who guesses a URL. For this
 * product disclosure is the worse of the two -- a leaked whip count is a leaked strategy.
 */

import { lookupDistricts } from "./districts.js";
import { withSecurityHeaders } from "./headers.js";
import { verifyGoogleIdToken } from "./auth.js";
import { membership, ownerSet, teamGateFor } from "./team.js";
import * as teamdb from "./teamdb.js";
import { handleSheet } from "./sheets.js";
import { CSRF_HEADER, clearCookie, createSession, endSession, lookupSession, readCookie } from "./session.js";
import { validateContact } from "./contacts.js";
import { runAlerts } from "./alerts.js";
import { startDaily } from "./daily.js";
import { changePosition, listPositions, positionHistory, validateChange } from "./positions.js";
import { lastDay, saveReport, validateReport } from "./trouble.js";
import { offerTicks, TICK_STATE } from "./ticks.js";

const JSON_HEADERS = { "content-type": "application/json; charset=utf-8" };

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: JSON_HEADERS });

/**
 * The signed-in user's verified email, or null.
 *
 * ASYNC — verification fetches Google's signing keys. Every call site must await it; a forgotten await
 * yields a Promise, which is truthy, and would let EVERY request through as authenticated. That is the
 * failure mode this comment exists to prevent.
 *
 * Callers MUST treat null as "reject", never as "anonymous is fine" — the sentinel-collision trap
 * (assumptions_audit #53) applied to auth: absence of an identity must not read as a valid one.
 */
async function bearerEmail(request, env) {
  if (!env.GOOGLE_CLIENT_ID) return null;          // unconfigured => nobody is authenticated
  const header = request.headers.get("Authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7).trim() : "";
  if (!token) return null;
  return verifyGoogleIdToken(token, env.GOOGLE_CLIENT_ID);
}

/**
 * Who is calling: `{ email, via }` or null. A Google ID token (`via: "token"`) or a login-session cookie
 * (`via: "cookie"`, worker/session.js). A session lookup that THROWS (D1 down) is logged and reads as null:
 * fail closed, never anonymous.
 */
async function authenticate(request, env) {
  if (!env.GOOGLE_CLIENT_ID) return null;
  const email = await bearerEmail(request, env);
  if (email) return { email, via: "token" };
  const sid = readCookie(request);
  if (!sid || !env.DB) return null;
  try {
    const s = await lookupSession(env.DB, sid);
    return s ? { email: s.email, via: "cookie" } : null;
  } catch (e) {
    console.error("session_lookup_failed", e && e.stack ? e.stack : String(e));
    return null;
  }
}

/** /api/session: start (Google token in), read (cookie), end. Answered before the general gate. */
async function handleSession(request, env) {
  const withCookie = (body, status, setCookie) =>
    new Response(JSON.stringify(body), { status, headers: { ...JSON_HEADERS, "set-cookie": setCookie } });
  if (request.method === "POST") {
    // Only a fresh Google token can START a session -- a cookie cannot mint another cookie.
    if (request.headers.get(CSRF_HEADER) !== "1") return json({ error: "missing client header" }, 403);
    const email = await bearerEmail(request, env);
    if (!email) return json({ error: "not authenticated" }, 401);
    if (!env.DB) return json({ error: "sessions unavailable: database binding missing", category: "API_FAILURE" }, 503);
    const body = await request.json().catch(() => null);
    const name = String(body?.name ?? "").trim().slice(0, 80) || email;   // display only; identity is the email
    try {
      return withCookie({ email, name }, 200, await createSession(env.DB, email, name));
    } catch (e) {
      // The browser keeps its one-hour Google token and carries on: a degraded sign-in, not a failed one.
      console.error("session_create_failed", e && e.stack ? e.stack : String(e));
      return json({ error: "sessions unavailable", category: "API_FAILURE" }, 503);
    }
  }
  const sid = readCookie(request);
  if (request.method === "GET") {
    if (!sid || !env.DB) return json({ error: "no session" }, 401);
    let s = null;
    try { s = await lookupSession(env.DB, sid); } catch (e) {
      console.error("session_lookup_failed", e && e.stack ? e.stack : String(e));
      return json({ error: "sessions unavailable", category: "API_FAILURE" }, 503);
    }
    return s ? json(s) : withCookie({ error: "no session" }, 401, clearCookie());
  }
  if (request.method === "DELETE") {
    if (sid && env.DB) {
      try { await endSession(env.DB, sid); } catch (e) {
        console.error("session_end_failed", e && e.stack ? e.stack : String(e));   // the cookie is cleared anyway
      }
    }
    return withCookie({ ok: true }, 200, clearCookie());
  }
  return json({ error: "method not allowed" }, 405);
}

async function handleApi(request, env, url, ctx) {
  const path = url.pathname.replace(/^\/api/, "");

  if (path === "/health") {
    // Deliberately reports whether auth is ARMED, so a misconfigured deploy is visible rather than quiet.
    return json({
      ok: true,
      db: Boolean(env.DB),
      // How the site's own reads went in the last 24 hours (worker/trouble.js): counts only. null = could not be read.
      reads_24h: await lastDay(env),
      // Whether writes are possible at all, so a half-configured deploy is visible rather than quiet.
      // Reports CONFIGURATION, never the caller's own auth state -- a health endpoint must not become an
      // oracle for probing whether a given token is valid.
      auth_configured: Boolean(env.GOOGLE_CLIENT_ID),
      team_configured: membership("", env) !== "not_configured",
      // Whether anyone can run the Team screen (approve requests, make invite links): OWNER_EMAILS is set.
      owners_configured: ownerSet(env).size > 0,
      // Whether /api/sheet is CONFIGURED to read with a service account. Configured is not working (a bad key,
      // a revoked account, or one never shared on the sheet all still say true) -- the proof is a real read:
      // /api/sheet answers with `x-sheet-auth: service_account` (Codex #242). Configuration only.
      sheet_auth_configured: env.GCP_SA_JSON ? "service_account" : "none",
      // Whether the 15-minute Slack digest can run (worker/alerts.js). Configuration only.
      alerts_configured: Boolean(env.SLACK_WEBHOOK_URL && env.BILL_TRACKER_STATE),
      // Whether this Worker offers Virginia's scheduled ticks (worker/ticks.js): the GH_DISPATCH_TOKEN secret is
      // set AND this is the VA Worker. Configuration only -- a set token can still be wrong; a failed dispatch is
      // logged as "ticks_failed" (Workers Logs) and the GitHub run list shows tick runs as "workflow_dispatch".
      ticks_configured: Boolean(env.GH_DISPATCH_TOKEN) && env.BILL_TRACKER_STATE === TICK_STATE,
      ticks_token_on_wrong_worker: Boolean(env.GH_DISPATCH_TOKEN) && env.BILL_TRACKER_STATE !== TICK_STATE,
    });
  }


  // AUTHENTICATION GATES EVERY ROUTE BELOW, READS INCLUDED (CodeRabbit, 2026-07-28 — a real hole I shipped).
  // Positions and interactions are ORG-PRIVATE: our stance on a bill, and who from the org spoke to which
  // legislator and how it went. I had gated only the mutations, which protects the data from being CHANGED
  // while leaving it readable by anyone who guessed the URL. For this product, disclosure is the worse
  // failure -- a leaked whip count is a leaked strategy.
  if (path === "/session") return handleSession(request, env);

  const who = await authenticate(request, env);
  if (!who) return json({ error: "not authenticated" }, 401);
  const email = who.email;
  // CSRF: a cookie rides along on any request the browser makes, so a cookie-authenticated WRITE must also carry
  // a header only our own page sets. SameSite=Strict already blocks cross-site sends; this is the second lock.
  if (who.via === "cookie" && request.method !== "GET" && request.method !== "HEAD"
      && request.headers.get(CSRF_HEADER) !== "1") {
    return json({ error: "missing client header" }, 403);
  }

  // TEAM GATE for the org-private routes (positions, interactions). Identity is not membership: without this,
  // any Google account could read the org's stances. /me stays open -- it is scoped to the caller's own row.
  // 403 carries a machine-readable reason so the UI can say "not set up yet" vs "not on this team".
  // Membership = the owner list (TEAM_EMAILS, checked first, never needs D1) OR an active row in D1 from an invite
  // or an approved request (worker/teamdb.js). Anything else -- including a D1 read that fails -- is refused.
  const me = await teamdb.resolveMember(email, env);
  const denied = teamGateFor(path, me);
  if (denied) return json(denied.body, denied.status);

  // ---- team access: status / ask to join / accept an invite (any signed-in person), and the admin screen ----
  if (path === "/team" || path.startsWith("/team/")) return handleTeam(request, env, url, path, email, me);

  // Address -> districts for the sign-up form (worker/districts.js). Open to any signed-in person, like /me: the
  // address is used for one Census call and dropped -- never logged, stored or echoed back.
  if (path === "/districts" && request.method === "POST") {
    const r = await lookupDistricts(await request.json().catch(() => null));
    return json(r.body, r.status);
  }

  // Every read of the Google Sheet (bills, calendar, health) — the data itself is behind the team gate now.
  if (request.method === "GET" && path === "/sheet") return handleSheet(url, env, ctx);

  if (!env.DB) return json({ error: "database binding missing" }, 500);

  // A page telling us about failures our server could not see (worker/trouble.js): counts only, nothing about the person.
  if (request.method === "POST" && path === "/trouble") {
    const v = validateReport(await request.json().catch(() => null));
    if (v.error) { console.error("trouble_refused", v.error); return json({ error: v.error }, 400); }   // the page drops it, so say so here
    await saveReport(env, v.items);
    return json({ ok: true });
  }

  // `state` is required on EVERY route. It is never defaulted to 'VA': a caller that forgets it must get a
  // 400, not silently read or write Virginia's data (migrations/0001_init.sql).
  const state = url.searchParams.get("state");

  // The path changed with the five positions (0006): a page still open from before must fail out loud ("couldn't load",
  // "couldn't save"), not show a bill's new position as "no position set".
  if (request.method === "GET" && (path === "/bill-positions" || path === "/bill-positions/history")) {
    const session = url.searchParams.get("session");
    if (!state || !session) return json({ error: "state and session are required" }, 400);
    if (path === "/bill-positions") return json({ positions: await listPositions(env.DB, state, session) });
    const bill = url.searchParams.get("bill_number");
    if (!bill) return json({ error: "bill_number is required" }, 400);
    return json(await positionHistory(env.DB, state, session, bill));
  }

  // Deploy order safety (Codex #243): Workers Builds deploys on merge, but migration 0002 (created_by) is applied
  // by hand. Until it is, the contact queries fail on the missing column -- answer a categorized 503 that names
  // the fix instead of an anonymous 500. Every other error still propagates to the categorized outer handler.
  const needsMigration = (e) => /no such column:?\s*created_by/i.test(String(e?.message || e));
  const migrationAnswer = () => json({ error: "the contact log needs database migration 0002_contact_log.sql",
                                      category: "DATA_ANOMALY", needs_migration: "0002_contact_log.sql" }, 503);

  async function getInteractions() {
    // Two views of the same log: one legislator (the call sheet) or one bill (the bill card). Newest first either
    // way; a member_number is only unique WITHIN a state, and a bill number only within a state + session.
    const member = url.searchParams.get("member_number");
    const bill = url.searchParams.get("bill_number");
    const session = url.searchParams.get("session");
    const cols = "id, member_number, session_code, bill_number, occurred_on, actor, tone, note, created_by";
    if (state && member) {
      const { results } = await env.DB.prepare(
        `SELECT ${cols} FROM interactions WHERE state = ? AND member_number = ?
          ORDER BY occurred_on DESC, id DESC LIMIT 200`,
      ).bind(state, member).all();
      return json({ interactions: results ?? [] });
    }
    if (state && session && bill) {
      const { results } = await env.DB.prepare(
        `SELECT ${cols} FROM interactions WHERE state = ? AND session_code = ? AND bill_number = ?
          ORDER BY occurred_on DESC, id DESC LIMIT 200`,
      ).bind(state, session, bill).all();
      return json({ interactions: results ?? [] });
    }
    return json({ error: "state and member_number, or state, session and bill_number, are required" }, 400);
  }

  if (request.method === "GET" && path === "/interactions") {
    try { return await getInteractions(); } catch (e) { if (needsMigration(e)) return migrationAnswer(); throw e; }
  }


  if (request.method === "PUT" && path === "/bill-positions") {
    const body = await request.json().catch(() => null);
    const v = validateChange(body);
    if (v.error) return json({ error: v.error }, 400);
    const r = await changePosition(env.DB, body, v.change, email);
    if (r.conflict) return json({ error: "a teammate changed this bill at the same moment", reason: "conflict" }, 409);
    return json({ ok: true, stance: r.stance, involved: r.involved });
  }

  if (request.method === "POST" && path === "/interactions") {
    const v = validateContact(await request.json().catch(() => null), email, new Date().toISOString());
    if (v.error) return json({ error: v.error }, 400);
    const r = v.row;
    let res;
    try {
      res = await env.DB.prepare(
      `INSERT INTO interactions
         (state, member_number, session_code, bill_number, occurred_on, actor, tone, note, created_at, created_by)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
    ).bind(r.state, r.member, r.session, r.bill, r.occurred_on, r.actor, r.tone, r.note, r.created_at,
           r.created_by).run();
    } catch (e) { if (needsMigration(e)) return migrationAnswer(); throw e; }
    return json({ ok: true, id: res?.meta?.last_row_id ?? null }, 201);
  }


  // ---- the signed-in user's own profile ----
  // Scoped to `email` from the VERIFIED token, never from the body: a client must not be able to read or
  // write another person's profile by naming them.
  if (path === "/me") {
    if (request.method === "GET") {
      const row = await env.DB.prepare(
        `SELECT email, display_name, home_state, district_house, district_senate, district_congress,
                districts_confirmed_at
           FROM users WHERE email = ?`,
      ).bind(email).first();
      // A first-time user is NOT an error -- `profile: null` means "ask them", which is what the UI needs
      // to distinguish from "we failed to load".
      return json({ profile: row ?? null });
    }

    if (request.method === "PUT") {
      const body = await request.json().catch(() => null);
      const name = (body?.display_name ?? "").trim();
      if (!name) return json({ error: "display_name is required" }, 400);
      // Owner 2026-12-21: first AND last name and House + Senate districts are mandatory at sign-up. Enforced
      // here too, so an old cached page cannot save a profile the team would read as "a teammate".
      if (name.split(/\s+/).length < 2) return json({ error: "first and last name are required" }, 400);
      if (!String(body?.district_house ?? "").trim() || !String(body?.district_senate ?? "").trim())
        return json({ error: "House and Senate districts are required" }, 400);

      // Districts are stored as the user CONFIRMED them. We never store an address; the Census lookup that
      // helps them find these runs in their browser and its input is discarded
      // (docs/knowledge/district_lookup.md). There is deliberately nowhere here to put one.
      const dist = (v) => {
        const t = String(v ?? "").trim();
        return t === "" ? null : t;
      };
      const st = String(body?.home_state ?? "").trim().toUpperCase();
      if (st && !/^[A-Z]{2}$/.test(st)) return json({ error: "home_state must be a 2-letter code" }, 400);

      const now = new Date().toISOString();
      await env.DB.prepare(
        `INSERT INTO users (email, display_name, home_state, district_house, district_senate,
                            district_congress, districts_confirmed_at, created_at)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)
         ON CONFLICT(email) DO UPDATE SET
           display_name = ?2, home_state = ?3, district_house = ?4, district_senate = ?5,
           district_congress = ?6, districts_confirmed_at = ?7`,
      ).bind(email, name, st || null, dist(body?.district_house), dist(body?.district_senate),
             dist(body?.district_congress), now, now).run();
      return json({ ok: true, confirmed_at: now });
    }
  }

  return json({ error: "not found" }, 404);
}

/** /api/team/*. Self-scoped routes are open to any signed-in person (teamGateFor lets them through); every other
 *  route is admin-only, enforced inside worker/teamdb.js against the membership resolved for THIS request. */
async function handleTeam(request, env, url, path, email, me) {
  const send = (r) => json(r.body, r.status);
  const m = request.method;
  if (path === "/team/status" && m === "GET") return send(teamdb.status(me));
  if (!env.DB || !teamdb.stateOf(env)) {
    return json({ error: "team access unavailable: database or state not configured", category: "API_FAILURE" }, 503);
  }
  await teamdb.ensureTeamTables(env.DB);
  const body = m === "POST" || m === "PUT" ? await request.json().catch(() => null) : null;
  if (path === "/team/request" && m === "POST") return send(await teamdb.requestToJoin(env, email, me, body));
  if (path === "/team/join" && m === "POST") return send(await teamdb.joinWithInvite(env, email, me, body));
  if (path === "/team" && m === "GET") return send(await teamdb.listTeam(env, me));
  if (path === "/team/invites" && m === "POST") return send(await teamdb.createInvite(env, email, me, body));
  if (path === "/team/invites" && m === "DELETE") {
    return send(await teamdb.revokeInvite(env, email, me, url.searchParams.get("id")));
  }
  if (path === "/team/decide" && m === "POST") return send(await teamdb.decideRequest(env, email, me, body));
  if (path === "/team/members" && m === "POST") return send(await teamdb.addMember(env, email, me, body));
  if (path === "/team/members" && m === "PUT") return send(await teamdb.setRole(env, email, me, body));
  if (path === "/team/members" && m === "DELETE") {
    return send(await teamdb.removeMember(env, email, me, url.searchParams.get("email")));
  }
  return json({ error: "not found" }, 404);
}

async function route(request, env, ctx) {
  const url = new URL(request.url);
  if (url.pathname === "/api" || url.pathname.startsWith("/api/")) {
    try {
      return await handleApi(request, env, url, ctx);
    } catch (err) {
      // Never leak an internal message to the client, but never swallow it either (Standard #4).
      console.error("api_error", url.pathname, request.method, err && err.stack ? err.stack : String(err));
      return json({ error: "internal error" }, 500);
    }
  }
  // EVERYTHING else is the SPA. This is the line that keeps the existing site working.
  return env.ASSETS.fetch(request);
}

export default {
  async fetch(request, env, ctx) {
    // Every response — API and app pages — leaves with the security headers (worker/headers.js).
    return withSecurityHeaders(await route(request, env, ctx));
  },

  // Cron Trigger (wrangler.toml [triggers]): the Slack digest, and the scheduled ticks for the two Virginia
  // workers (worker/ticks.js -- gated in the workers exactly like GitHub's cron). Each runs even if the other
  // fails; any failure is logged and re-thrown so Cloudflare records the run as failed -- never swallowed.
  async scheduled(event, env, ctx) {
    const errors = [];
    try {
      await runAlerts(env);
    } catch (err) {
      console.error("alerts_error", err && err.stack ? err.stack : String(err));
      errors.push(err);
    }
    try {
      const t = await offerTicks(env);
      if (t.failed.length) errors.push(new Error(`tick dispatch failed: ${t.failed.join(" | ")}`));
    } catch (err) {
      console.error("ticks_error", err && err.stack ? err.stack : String(err));
      errors.push(err);
    }
    try {
      const d = await startDaily(env, event.scheduledTime);
      if (d.failed.length) errors.push(new Error(`daily start failed: ${d.failed.join(" | ")}`));
    } catch (err) {
      console.error("daily_error", err && err.stack ? err.stack : String(err));
      errors.push(err);
    }
    if (errors.length) throw errors[0];
  },
};
