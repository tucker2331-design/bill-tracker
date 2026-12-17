// Team access from the browser — invite links and ask-to-join (worker/teamdb.js is the authority; this only asks it).
//
// The server decides everything: who is a member, who may approve, whether a link is still good. Nothing here
// grants access -- a page that skipped this file would still get 403 on every org read.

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
  const res = await apiFetch("/api/team/status");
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
const INVITE_RE = /(?:^#|&)invite=([0-9a-f]{64})(?:&|$)/;
export function readInviteFromHash(): string | null {
  const m = INVITE_RE.exec(window.location.hash);
  return m ? m[1] : null;
}
export function hasInviteInHash(): boolean {
  return INVITE_RE.test(window.location.hash);
}
export function clearInviteFromHash(): void {
  const url = window.location.pathname + window.location.search;
  window.history.replaceState(window.history.state, "", url);
}
export const inviteUrl = (token: string) => `${window.location.origin}/#invite=${token}`;
