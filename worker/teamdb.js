/**
 * Team access in the database — invite links and ask-to-join (owner 2026-12-17: "prepare to implement both 1 and 2").
 *
 * WHY: until now the ONLY way onto a state's team was the owner editing the `TEAM_EMAILS` Cloudflare secret, one
 * volunteer at a time. Joining cannot be automatic -- a member reads the team's positions and contact log, the
 * reason worker/team.js exists -- so the aim is "a person still decides, in one click, and it need not be the owner"
 * (docs/ideas/state_admin_role.md).
 *
 * THE MODEL
 *   - OWNERS are `OWNER_EMAILS` (a Worker secret). Always members, the only ones who can make admins, never stored
 *     here, never removable from the app. Checked before the database, so an outage never locks them out.
 *   - `TEAM_EMAILS` (the original Worker secret) is the BREAK-GLASS MEMBER list: plain members, also checked before
 *     the database, managed only in Cloudflare. It is NOT an owner list: promoting everyone already on it would have
 *     silently handed each listed volunteer the power to make admins.
 *   - `team_members` holds everyone else, one row per (state, email), with a status:
 *       active   -> on the team (role member | admin)
 *       pending  -> asked to join; an admin decides
 *       declined -> an admin said no; they cannot ask again (an admin can still invite them)
 *       removed  -> was on the team; may ask again
 *     An admin's no beats every link made before it: someone removed or declined can only come in with a link made
 *     afterwards. Otherwise a link that still has uses left would let them straight back in.
 *   - `team_invites`: a link an admin makes. Only the SHA-256 of its secret is stored (a leaked row cannot be
 *     replayed). Expires (1-14 days), limited uses (1-100), revocable. The secret rides in the URL FRAGMENT
 *     (`#invite=`), which browsers never send to a server, so it is not in any request log.
 *   - `team_audit`: every change, who made it, when.
 *
 * WHO MAY DO WHAT (least privilege)
 *   admin: make/revoke member invites, approve/decline requests, add a member by email, remove a MEMBER.
 *   owner: all of that, plus make someone admin, demote an admin, remove an admin.
 *   Nobody acts on an owner, and nobody changes their own access.
 *
 * FAILS CLOSED. No owner list => nobody is a member ("not_configured"). A database read that throws => "unavailable"
 * (403 with that reason), never "member". Owners are checked before the database, so they are never locked out by it.
 * Tables are created here with IF NOT EXISTS (as worker/session.js does), so a deploy that lands before
 * migrations/0005_team.sql is applied still works.
 */
import { ownerSet, teamSet } from "./team.js";
import { sha256hex } from "./session.js";

const DAY = 86_400_000;
export const INVITE_MAX_DAYS = 14;
export const INVITE_MAX_USES = 100;
export const MAX_ACTIVE_INVITES = 20;
const NOTE_MAX = 280;

export const TEAM_DDL = [
  `CREATE TABLE IF NOT EXISTS team_members (
    state        TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
    email        TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('member','admin')),
    status       TEXT NOT NULL CHECK (status IN ('active','pending','declined','removed')),
    name         TEXT,
    note         TEXT,
    via          TEXT NOT NULL CHECK (via IN ('invite','request','added')),
    requested_at INTEGER,
    updated_at   INTEGER NOT NULL,
    updated_by   TEXT NOT NULL,
    PRIMARY KEY (state, email)
  )`,
  `CREATE TABLE IF NOT EXISTS team_invites (
    id         TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    state      TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
    created_by TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    max_uses   INTEGER NOT NULL CHECK (max_uses BETWEEN 1 AND 100),
    uses       INTEGER NOT NULL DEFAULT 0,
    revoked_at INTEGER
  )`,
  `CREATE TABLE IF NOT EXISTS team_audit (
    id     INTEGER PRIMARY KEY,
    state  TEXT NOT NULL,
    at     INTEGER NOT NULL,
    actor  TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT,
    detail TEXT
  )`,
];

let ensured = false;   // per isolate
export async function ensureTeamTables(db) {
  if (ensured) return;
  for (const sql of TEAM_DDL) await db.prepare(sql).run();
  ensured = true;
}
export const __resetTeamForTest = () => { ensured = false; };

const norm = (e) => String(e ?? "").trim().toLowerCase();
const hex = (bytes) => [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
const EMAIL_RE = /^[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+$/;

/** The state this Worker serves. Required: a Worker without it must not guess Virginia (Standard #6). */
export function stateOf(env) {
  const s = String(env?.BILL_TRACKER_STATE ?? "").trim().toUpperCase();
  return /^[A-Z]{2}$/.test(s) ? s : null;
}

/**
 * Who the caller is to this team. Never throws.
 *   { membership: "member", role: "owner" | "admin" | "member" }
 *   { membership: "not_member", request: null | "pending" | "declined" | "removed" }
 *   { membership: "not_configured" }   -- neither list is set: the root of trust is missing
 *   { membership: "unavailable" }      -- could not read the team table; fail closed
 */
export async function resolveMember(email, env) {
  const owners = ownerSet(env);
  const listed = teamSet(env);
  if (!owners.size && !listed) return { membership: "not_configured" };
  const e = norm(email);
  if (!e) return { membership: "not_member", request: null };
  if (owners.has(e)) return { membership: "member", role: "owner" };
  if (listed?.has(e)) return { membership: "member", role: "member" };   // break-glass member, no DB needed
  const state = stateOf(env);
  if (!env?.DB || !state) return { membership: "unavailable" };
  try {
    await ensureTeamTables(env.DB);
    const row = await env.DB.prepare("SELECT role, status FROM team_members WHERE state = ? AND email = ?")
      .bind(state, e).first();
    if (row && row.status === "active") return { membership: "member", role: row.role === "admin" ? "admin" : "member" };
    return { membership: "not_member", request: row ? row.status : null };
  } catch (err) {
    console.error("team_lookup_failed", err && err.stack ? err.stack : String(err));
    return { membership: "unavailable" };
  }
}

const isAdmin = (me) => me?.membership === "member" && (me.role === "owner" || me.role === "admin");

const auditRow = (db, state, actor, action, target, detail, now) =>
  db.prepare("INSERT INTO team_audit (state, at, actor, action, target, detail) VALUES (?, ?, ?, ?, ?, ?)")
    .bind(state, now, actor, action, target ?? null, detail ?? null);

/** Upsert a person's row to a status AND write its audit row, together or not at all (joinWithInvite reads the audit
 *  to know who an admin turned away, so a change without its audit row would leave an old link open). One statement
 *  for every transition, so the rules live in the callers. `also`: more statements for the same transaction. */
async function setRow(db, state, email, fields, actor, now, [action, detail], also = []) {
  await db.batch([db.prepare(
    `INSERT INTO team_members (state, email, role, status, name, note, via, requested_at, updated_at, updated_by)
     VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)
     ON CONFLICT(state, email) DO UPDATE SET role = ?3, status = ?4, name = COALESCE(?5, name),
       note = COALESCE(?6, note), via = ?7, requested_at = COALESCE(?8, requested_at), updated_at = ?9, updated_by = ?10`,
  ).bind(state, email, fields.role, fields.status, fields.name ?? null, fields.note ?? null, fields.via,
         fields.requested_at ?? null, now, actor), auditRow(db, state, actor, action, email, detail, now), ...also]);
}

/** The links someone made as an admin stop with their admin rights: they may have kept copies. */
const linksOff = (db, state, email, now) =>
  db.prepare("UPDATE team_invites SET revoked_at = ? WHERE created_by = ? AND state = ? AND revoked_at IS NULL")
    .bind(now, email, state);

const getRow = (db, state, email) =>
  db.prepare("SELECT email, role, status FROM team_members WHERE state = ? AND email = ?").bind(state, email).first();

/** Result helper: `{ status, body }` -- the caller turns it into a Response. */
const out = (status, body) => ({ status, body });

// ---------------------------------------------------------------------------------------------------------------
// Self-scoped: any signed-in person, member or not.

/** GET /team/status */
export function status(me) {
  if (me.membership === "member") return out(200, { membership: "member", role: me.role });
  return out(200, { membership: me.membership, request: me.request ?? null });
}

/** POST /team/request {note?, name?} -- ask to join. */
export async function requestToJoin(env, email, me, body, now = Date.now()) {
  if (me.membership === "member") return out(409, { error: "already on this team" });
  if (me.membership !== "not_member") return out(403, { error: "team list unavailable", reason: me.membership });
  if (me.request === "declined") {
    return out(409, { error: "an admin declined this request; ask them for an invite link", reason: "declined" });
  }
  if (me.request === "pending") return out(200, { ok: true, request: "pending" });
  const note = String(body?.note ?? "").trim().slice(0, NOTE_MAX) || null;
  const name = String(body?.name ?? "").trim().slice(0, 80) || null;
  const state = stateOf(env);
  const e = norm(email);
  await setRow(env.DB, state, e, { role: "member", status: "pending", name, note, via: "request", requested_at: now },
    e, now, ["request", note]);
  return out(201, { ok: true, request: "pending" });
}

/** POST /team/join {token} -- accept an invite link. A use is consumed only when it actually adds someone. */
export async function joinWithInvite(env, email, me, body, now = Date.now()) {
  if (me.membership === "member") return out(200, { ok: true, membership: "member", role: me.role, already: true });
  if (me.membership !== "not_member") return out(403, { error: "team list unavailable", reason: me.membership });
  const token = String(body?.token ?? "");
  if (!/^[0-9a-f]{64}$/.test(token)) return out(400, { error: "that invite link is not valid", reason: "invalid" });
  const state = stateOf(env);
  const hash = await sha256hex(token);
  const e = norm(email);
  // ONE TRANSACTION (D1 batch): the membership, its audit row, and the spent use commit together or not at all, so a
  // failed write can never leave a one-use link spent with nobody added (PR #305 Codex P2). The first two are guarded
  // by the same "is this link claimable" test the claim uses; inside one transaction all three see the same rows, so
  // either all three happen or none do. The claim's WHERE re-checks every condition in the statement that spends the
  // use, so two people racing for the last use cannot both get it, and an expired or revoked link spends nothing.
  const claimable = `EXISTS (SELECT 1 FROM team_invites WHERE token_hash = ?3 AND state = ?1 AND revoked_at IS NULL
                                AND expires_at > ?4 AND uses < max_uses
                                AND NOT EXISTS (SELECT 1 FROM team_audit a WHERE a.state = ?1 AND a.target = ?2
                                  AND a.action IN ('member_remove', 'request_decline') AND a.at >= team_invites.created_at))`;
  const [, , claim] = await env.DB.batch([
    env.DB.prepare(
      `INSERT INTO team_members (state, email, role, status, name, note, via, requested_at, updated_at, updated_by)
       SELECT ?1, ?2, 'member', 'active', NULL, NULL, 'invite', NULL, ?4, ?2 WHERE ${claimable}
       ON CONFLICT(state, email) DO UPDATE SET role = 'member', status = 'active', via = 'invite', updated_at = ?4,
         updated_by = ?2`,
    ).bind(state, e, hash, now),
    env.DB.prepare(
      `INSERT INTO team_audit (state, at, actor, action, target, detail)
       SELECT ?1, ?4, ?2, 'join_invite', ?2, NULL WHERE ${claimable}`,
    ).bind(state, e, hash, now),
    env.DB.prepare(
      `UPDATE team_invites SET uses = uses + 1
        WHERE token_hash = ?3 AND state = ?1 AND revoked_at IS NULL AND expires_at > ?4 AND uses < max_uses
          AND ${claimable}`,
    ).bind(state, e, hash, now),
  ]);
  if (!claim?.meta || claim.meta.changes !== 1) {
    // Say WHY, from the row itself, so the person knows whether to ask for a new link.
    const inv = await env.DB.prepare(
      "SELECT expires_at, revoked_at, uses, max_uses FROM team_invites WHERE token_hash = ? AND state = ?",
    ).bind(hash, state).first();
    const reason = !inv ? "invalid" : inv.revoked_at ? "revoked" : inv.expires_at <= now ? "expired"
      : inv.uses >= inv.max_uses ? "used_up" : "invalid";      // live, but older than an admin's no to this person
    const words = { invalid: "that invite link is not valid", revoked: "that invite link was turned off",
      expired: "that invite link has expired", used_up: "that invite link has been used up" }[reason];
    return out(410, { error: `${words}; ask your team admin for a new one`, reason });
  }
  return out(201, { ok: true, membership: "member", role: "member" });
}

// ---------------------------------------------------------------------------------------------------------------
// Admin: owners and admins of THIS state's team.

/** GET /team -- the roster, pending requests, live invites. Owners' addresses are shown only to owners. */
export async function listTeam(env, me, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  const state = stateOf(env);
  const people = await env.DB.prepare(
    `SELECT m.email, m.role, m.status, m.name, m.note, m.via, m.requested_at, m.updated_at, m.updated_by,
            u.display_name, u.district_house, u.district_senate, u.district_congress
       FROM team_members m LEFT JOIN users u ON u.email = m.email COLLATE NOCASE
      WHERE m.state = ? AND m.status IN ('active','pending')
      ORDER BY m.status DESC, m.role, m.email`,
  ).bind(state).all();
  const invites = await env.DB.prepare(
    `SELECT id, created_by, created_at, expires_at, max_uses, uses FROM team_invites
      WHERE state = ? AND revoked_at IS NULL AND expires_at > ? AND uses < max_uses ORDER BY created_at DESC`,
  ).bind(state, now).all();
  const owners = [...ownerSet(env)];
  const listed = [...(teamSet(env) ?? [])].filter((e) => !owners.includes(e));
  const rows = people?.results ?? [];
  return out(200, {
    state,
    you: { role: me.role },
    // Addresses on the Cloudflare lists go to owners only; admins see the counts.
    owners: me.role === "owner" ? owners : null,
    owner_count: owners.length,
    listed: me.role === "owner" ? listed : null,
    listed_count: listed.length,
    members: rows.filter((r) => r.status === "active" && !owners.includes(r.email) && !listed.includes(r.email)),
    requests: rows.filter((r) => r.status === "pending"),
    invites: invites?.results ?? [],
  });
}

/** POST /team/invites {max_uses?, days?} -- returns the secret ONCE; only its hash is stored. */
export async function createInvite(env, email, me, body, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  const maxUses = body?.max_uses === undefined ? 1 : Number(body.max_uses);
  const days = body?.days === undefined ? 7 : Number(body.days);
  if (!Number.isInteger(maxUses) || maxUses < 1 || maxUses > INVITE_MAX_USES) {
    return out(400, { error: `max_uses must be a whole number from 1 to ${INVITE_MAX_USES}` });
  }
  if (!Number.isInteger(days) || days < 1 || days > INVITE_MAX_DAYS) {
    return out(400, { error: `days must be a whole number from 1 to ${INVITE_MAX_DAYS}` });
  }
  const state = stateOf(env);
  const live = await env.DB.prepare(
    "SELECT COUNT(*) AS n FROM team_invites WHERE state = ? AND revoked_at IS NULL AND expires_at > ? AND uses < max_uses",
  ).bind(state, now).first();
  if ((live?.n ?? 0) >= MAX_ACTIVE_INVITES) {
    return out(429, { error: `${MAX_ACTIVE_INVITES} invite links are already live; turn one off first` });
  }
  const token = hex(crypto.getRandomValues(new Uint8Array(32)));
  const id = hex(crypto.getRandomValues(new Uint8Array(8)));
  const expires = now + days * DAY;
  await env.DB.prepare(
    `INSERT INTO team_invites (id, token_hash, state, created_by, created_at, expires_at, max_uses, uses)
     VALUES (?, ?, ?, ?, ?, ?, ?, 0)`,
  ).bind(id, await sha256hex(token), state, norm(email), now, expires, maxUses).run();
  await auditRow(env.DB, state, norm(email), "invite_create", id, `uses=${maxUses} days=${days}`, now).run();
  return out(201, { id, token, expires_at: expires, max_uses: maxUses });
}

/** DELETE /team/invites?id= -- turn a link off. */
export async function revokeInvite(env, email, me, id, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  if (!/^[0-9a-f]{16}$/.test(String(id ?? ""))) return out(400, { error: "invite id is required" });
  const state = stateOf(env);
  const r = await env.DB.prepare(
    "UPDATE team_invites SET revoked_at = ? WHERE id = ? AND state = ? AND revoked_at IS NULL",
  ).bind(now, id, state).run();
  if (!r?.meta || r.meta.changes !== 1) return out(404, { error: "no such live invite" });
  await auditRow(env.DB, state, norm(email), "invite_revoke", id, null, now).run();
  return out(200, { ok: true });
}

/** Guard shared by every action on another person. Returns an error result, or null to proceed. */
function guardTarget(env, actorEmail, target) {
  if (!EMAIL_RE.test(target)) return out(400, { error: "a valid email is required" });
  if (target === norm(actorEmail)) return out(400, { error: "you can't change your own access" });
  if (ownerSet(env).has(target)) return out(403, { error: "owners are managed in Cloudflare, not here" });
  if (teamSet(env)?.has(target)) {
    return out(403, { error: "that person is on the Cloudflare member list (TEAM_EMAILS); change them there" });
  }
  return null;
}

/** POST /team/decide {email, decision: "approve" | "decline"} */
export async function decideRequest(env, email, me, body, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  const target = norm(body?.email);
  const g = guardTarget(env, email, target); if (g) return g;
  const decision = body?.decision;
  if (decision !== "approve" && decision !== "decline") return out(400, { error: 'decision must be "approve" or "decline"' });
  const state = stateOf(env);
  const row = await getRow(env.DB, state, target);
  if (!row || row.status !== "pending") return out(404, { error: "no pending request from that address" });
  await setRow(env.DB, state, target, { role: "member", status: decision === "approve" ? "active" : "declined",
    via: "request" }, norm(email), now, [decision === "approve" ? "request_approve" : "request_decline", null]);
  return out(200, { ok: true, status: decision === "approve" ? "active" : "declined" });
}

/** POST /team/members {email} -- add someone directly (admins). */
export async function addMember(env, email, me, body, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  const target = norm(body?.email);
  const g = guardTarget(env, email, target); if (g) return g;
  const state = stateOf(env);
  const row = await getRow(env.DB, state, target);
  if (row?.status === "active") return out(200, { ok: true, already: true });
  await setRow(env.DB, state, target, { role: "member", status: "active", via: "added" }, norm(email), now,
    ["member_add", null]);
  return out(201, { ok: true });
}

/** PUT /team/members {email, role} -- owners only (admin rights are the owner's to give). */
export async function setRole(env, email, me, body, now = Date.now()) {
  if (me?.role !== "owner") return out(403, { error: "only an owner can change who is an admin" });
  const target = norm(body?.email);
  const g = guardTarget(env, email, target); if (g) return g;
  const role = body?.role;
  if (role !== "member" && role !== "admin") return out(400, { error: 'role must be "member" or "admin"' });
  const state = stateOf(env);
  const row = await getRow(env.DB, state, target);
  if (!row || row.status !== "active") return out(404, { error: "that person is not on the team" });
  await setRow(env.DB, state, target, { role, status: "active", via: "added" }, norm(email), now, ["role_set", role],
    role === "admin" ? [] : [linksOff(env.DB, state, target, now)]);
  return out(200, { ok: true, role });
}

/** DELETE /team/members?email= -- admins remove members; only owners remove admins. */
export async function removeMember(env, email, me, targetRaw, now = Date.now()) {
  if (!isAdmin(me)) return out(403, { error: "admins only" });
  const target = norm(targetRaw);
  const g = guardTarget(env, email, target); if (g) return g;
  const state = stateOf(env);
  const row = await getRow(env.DB, state, target);
  if (!row || row.status !== "active") return out(404, { error: "that person is not on the team" });
  if (row.role === "admin" && me.role !== "owner") return out(403, { error: "only an owner can remove an admin" });
  await setRow(env.DB, state, target, { role: "member", status: "removed", via: "added" }, norm(email), now,
    ["member_remove", row.role], [linksOff(env.DB, state, target, now)]);
  return out(200, { ok: true });
}
