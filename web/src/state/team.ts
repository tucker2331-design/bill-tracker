// Team access from the browser — invite links and ask-to-join (worker/teamdb.js is the authority; this only asks it).
//
// The server decides everything: who is a member, who may approve, whether a link is still good. Nothing here
// grants access -- a page that skipped this file would still get 403 on every org read.

import { START_WAITS_S, retryableStatus, withRetry } from "../data/retry";
import { apiFetch } from "./auth";

export type TeamRole = "owner" | "admin" | "member";
export type TeamStatus =
  | { membership: "member"; role: TeamRole }
  | { membership: "not_member"; request: null | "pending" | "declined" | "removed" }
  | { membership: "not_configured" | "unavailable" };

export interface TeamPerson {
  email: string;
  role: "member" | "admin";
  status: "active" | "pending";
  name: string | null;
  note: string | null;
  via: "invite" | "request" | "added";
  requested_at: number | null;
  updated_at: number;
  display_name?: string | null;
  district_house?: string | null;
  district_senate?: string | null;
  district_congress?: string | null;
}
export interface TeamInvite { id: string; created_by: string; created_at: number; expires_at: number; max_uses: number; uses: number }
export interface TeamList {
  state: string;
  you: { role: TeamRole };
  owners: string[] | null;          // addresses only for owners; admins see the count
  owner_count: number;
  listed: string[] | null;          // TEAM_EMAILS (break-glass members): addresses only for owners
  listed_count: number;
  members: TeamPerson[];
  requests: TeamPerson[];
  invites: TeamInvite[];
}

/** The server's own words when it refuses, else the HTTP status -- never a silent failure. */
async function errorOf(res: Response): Promise<string> {
  const b = await res.json().catch(() => null);
  return (b && typeof b.error === "string" && b.error) || `HTTP ${res.status}`;
}

async function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await apiFetch(path, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await errorOf(res));
  return (await res.json()) as T;
}

export async function loadTeamStatus(): Promise<TeamStatus> {
  const res = await withRetry(() => apiFetch("/api/team/status"), (r) => retryableStatus(r.status), START_WAITS_S);
  if (!res.ok) throw new Error(await errorOf(res));
  const b = await res.json();
  const m = b?.membership;
  if (m === "member") return { membership: "member", role: b.role === "owner" || b.role === "admin" ? b.role : "member" };
  if (m === "not_member") return { membership: "not_member", request: b.request ?? null };
  // Anything unrecognised is NOT access. "not_configured" and "unavailable" both keep the app closed.
  return { membership: m === "not_configured" ? "not_configured" : "unavailable" };
}

/** Accept an invite. Resolves with null on success, or the server's reason in words. */
export async function joinWithInvite(token: string): Promise<string | null> {
  const res = await apiFetch("/api/team/join", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ token }),
  });
  // Only an answer about the link itself ends it. A dropped connection or a busy server keeps it for the next visit.
  if (res.ok || res.status === 400 || res.status === 410) forgetInvite();
  return res.ok ? null : errorOf(res);
}

export const askToJoin = (note: string, name: string) => send<{ ok: true }>("/api/team/request", "POST", { note, name });
export const loadTeam = () => send<TeamList>("/api/team", "GET");
export const createInvite = (max_uses: number, days: number) =>
  send<{ id: string; token: string; expires_at: number; max_uses: number }>("/api/team/invites", "POST", { max_uses, days });
export const revokeInvite = (id: string) => send<{ ok: true }>(`/api/team/invites?id=${encodeURIComponent(id)}`, "DELETE");
export const decideRequest = (email: string, decision: "approve" | "decline") =>
  send<{ ok: true }>("/api/team/decide", "POST", { email, decision });
export const addMember = (email: string) => send<{ ok: true }>("/api/team/members", "POST", { email });
export const setRole = (email: string, role: "member" | "admin") => send<{ ok: true }>("/api/team/members", "PUT", { email, role });
export const removeMember = (email: string) =>
  send<{ ok: true }>(`/api/team/members?email=${encodeURIComponent(email)}`, "DELETE");

// The invite secret rides in the URL FRAGMENT (#invite=...). Browsers never send a fragment to a server, so the
// secret is in no request log; it is removed from the address bar as soon as it is read.
//
// It is ALSO kept in this browser until redeemed (owner 2026-12-21: a teammate opened the link, then was told he
// needed an invite). Google refuses sign-in inside some in-app browsers, and any reload or re-typed address drops the
// fragment, so a link opened once must keep working through sign-in in the same browser. Kept 14 days at most (an
// invite's own life is shorter); removed the moment it is redeemed or rejected.
const INVITE_RE = /(?:^#|&)invite=([0-9a-f]{64})(?:&|$)/;
const STASH = "bt.invite";
const STASH_DAYS = 14;
function stashGet(): string | null {
  try {
    const v = JSON.parse(window.localStorage.getItem(STASH) || "null");
    if (v && /^[0-9a-f]{64}$/.test(v.t) && Date.now() - Number(v.at) < STASH_DAYS * 864e5) return v.t;
  } catch { /* storage blocked: the fragment still works on its own */ }
  return null;
}
function stashFromHash(): void {
  const m = INVITE_RE.exec(window.location.hash);
  if (!m) return;
  try { window.localStorage.setItem(STASH, JSON.stringify({ t: m[1], at: Date.now() })); }
  catch { /* storage blocked: the fragment still works on its own */ }
}
stashFromHash();   // at load, before sign-in can drop the fragment
export function readInviteFromHash(): string | null {
  const m = INVITE_RE.exec(window.location.hash);
  return m ? m[1] : stashGet();
}
export function hasInviteInHash(): boolean {
  return INVITE_RE.test(window.location.hash) || stashGet() !== null;
}
/** Out of the address bar at once; the browser's own copy stays until the server has answered (joinWithInvite). */
export function clearInviteFromHash(): void {
  const url = window.location.pathname + window.location.search;
  window.history.replaceState(window.history.state, "", url);
}
function forgetInvite(): void {
  try { window.localStorage.removeItem(STASH); } catch { /* nothing kept */ }
}
/** The token inside a pasted invite link (or the bare token). Null when it is not one. */
export function inviteTokenFrom(text: string): string | null {
  const m = /invite=([0-9a-f]{64})/.exec(text) ?? /^\s*([0-9a-f]{64})\s*$/.exec(text);
  return m ? m[1] : null;
}
export const inviteUrl = (token: string) => `${window.location.origin}/#invite=${token}`;
