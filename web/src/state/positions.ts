// The team's position on each bill — ORG-ASSERTED (P20a), stored in D1 behind the Worker (F2), shared by
// everyone on the team. Five positions on one scale, and a separate star for "involved" (we wrote it or got it
// introduced), which says nothing about whether we back the bill (owner 2026-12-16; it replaced the four of 2026-07-27).
// It is never rendered as a sourced fact: it sits with the team's own entries, labelled as ours.
//
// States are kept distinct (pre-push audit #15) because each needs a different sentence on screen:
//   signed_out      -> "sign in to see and set your team's position"
//   loading         -> nothing yet
//   ready           -> the positions (an absent bill = no position set, a REAL answer once ready)
//   not_member      -> signed in, but not on this team's list
//   not_configured  -> the team list has not been set up on the server
//   error           -> the server could not be reached; NOT the same as "no positions"
import { useEffect, useSyncExternalStore } from "react";
import { APP_STATE } from "../config";
import { apiFetch, useIdentity } from "./auth";
import { useLive } from "./live";
import { trackPositioned } from "./tracking";

export const STANCES = ["support", "support_if_amended", "watching", "oppose_unless_amended", "oppose"] as const;
export type Stance = (typeof STANCES)[number];
export const STANCE_LABEL: Record<Stance, string> = {
  support: "Support",
  support_if_amended: "Support if amended",
  watching: "Watching",
  oppose_unless_amended: "Oppose unless amended",
  oppose: "Oppose",
};
/** What each word means, in the approved demo's words. */
export const STANCE_MEANS: Record<Stance, string> = {
  support: "We want it passed as written.",
  support_if_amended: "We'd back it with changes.",
  watching: "No position yet.",
  oppose_unless_amended: "We'd drop our opposition with changes.",
  oppose: "We want it stopped.",
};
export const INVOLVED_MEANS = "We wrote it or got it introduced.";

/** The War Room's filter: everything, one position, or the bills we're involved with. */
export type PositionFilter = "all" | Stance | "involved";
export const POSITION_FILTERS: readonly PositionFilter[] = ["all", ...STANCES, "involved"];
export const FILTER_LABEL: Record<PositionFilter, string> = { all: "All", ...STANCE_LABEL, involved: "★ Involved" };

/** `stance` null = no position set. `updatedAt` / `updatedBy` are the last change of the position, not of the star. */
export interface Position { stance: Stance | null; involved: boolean; updatedAt: string; updatedBy: string; }
export const matchesPosition = (p: Position | undefined, f: string): boolean =>
  f === "all" || (!!p && (f === "involved" ? p.involved : p.stance === f));

export interface PositionChange { id: number; at: string; by: string; from: Stance | null; to: Stance | null; wasInvolved: boolean; involved: boolean; }
/** One change in words: "Watching → Support", "Marked involved". One template, never a sentence per case. */
export function changeWords(c: PositionChange): string {
  const word = (s: Stance | null) => (s ? STANCE_LABEL[s] : "No position");
  return [c.from !== c.to ? `${word(c.from)} → ${word(c.to)}` : "",
    c.wasInvolved !== c.involved ? (c.involved ? "Marked involved" : "Removed involved star") : ""].filter(Boolean).join(" · ");
}
export type PositionsStatus = "signed_out" | "loading" | "ready" | "not_member" | "not_configured" | "error";
interface Snapshot { status: PositionsStatus; byBill: ReadonlyMap<string, Position>; key: string; }

const EMPTY = new Map<string, Position>();
let snap: Snapshot = { status: "signed_out", byBill: EMPTY, key: "" };
const listeners = new Set<() => void>();
const set = (s: Snapshot) => { snap = s; listeners.forEach((l) => l()); };
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

const isStance = (v: unknown): v is Stance => typeof v === "string" && (STANCES as readonly string[]).includes(v);

/** A 403 carries `reason` from the Worker's team gate; anything else unexpected is "error". */
async function statusFrom(res: Response): Promise<PositionsStatus> {
  if (res.status === 403) {
    const body = await res.json().catch(() => null);
    return body?.reason === "not_configured" ? "not_configured" : "not_member";
  }
  return "error";
}

// Bumped by every save. A background re-read that started before a save must not land after it and put the
// old position back on screen (it would correct itself only on the next re-read, minutes later).
let writes = 0;

/** `quiet`: a background re-read of positions already on screen -- keep showing them while it runs, and keep
 *  them if it fails (a blip must not blank the team's positions; the next re-read tries again). */
async function load(key: string, session: string, quiet = false) {
  const startedAt = writes;
  if (!quiet) set({ status: "loading", byBill: EMPTY, key });
  try {
    const res = await apiFetch(`/api/bill-positions?state=${encodeURIComponent(APP_STATE)}&session=${encodeURIComponent(session)}`, { cache: "no-store" });
    if (snap.key !== key) return;                                   // identity/session changed mid-flight
    if (quiet && writes !== startedAt) return;                      // a save landed meanwhile: it is newer
    if (!res.ok) {
      if (quiet) { console.warn(`Positions: background re-read failed (HTTP ${res.status}); keeping what is on screen`); return; }
      set({ status: await statusFrom(res), byBill: EMPTY, key }); return;
    }
    const body = await res.json();
    // Again after the body: a save can complete while the body is still streaming (Codex #299). Every await
    // before the write needs its own check.
    if (snap.key !== key) return;
    if (quiet && writes !== startedAt) return;
    const m = new Map<string, Position>();
    let dropped = 0;
    for (const p of body?.positions ?? []) {
      if ((p?.stance === null || isStance(p?.stance)) && typeof p?.bill_number === "string") {
        m.set(p.bill_number, { stance: p.stance, involved: p.involved === 1, updatedAt: p.updated_at ?? "", updatedBy: typeof p.updated_by_name === "string" ? p.updated_by_name : "" });
      } else dropped++;
    }
    // The D1 CHECK constraint makes this impossible today; if it ever happens the enum drifted -- say so.
    if (dropped) console.warn(`Positions: ${dropped} row(s) with a stance outside ${STANCES.join("/")} were not shown.`);
    set({ status: "ready", byBill: m, key });
    trackPositioned(session, m.keys());   // a bill with a team position shows under Tracking (state/tracking.ts)
  } catch (e) {
    console.warn(quiet ? "Positions: background re-read failed; keeping what is on screen" : "Positions: load failed", e);
    if (!quiet && snap.key === key) set({ status: "error", byBill: EMPTY, key });
  }
}

/** "Try again" after a failed load (design audit #9): re-reads for the person and session that failed. */
export function retryPositions(session: string): void {
  if (snap.key && snap.status === "error") void load(snap.key, session);
}

/** The team's positions for this session, reloaded when the signed-in person changes, and re-read in the
 *  background while the page is open (state/live.ts "team") so a teammate's change shows without a reload. */
let lastTick = -1;
export function usePositions(session: string) {
  const identity = useIdentity();
  const key = identity && session ? `${identity.email}|${session}` : "";
  const tick = useLive("team");
  useEffect(() => {
    if (!key) { if (snap.key !== "" || snap.status !== "signed_out") set({ status: "signed_out", byBill: EMPTY, key: "" }); return; }
    // reload on a new person/session, and RETRY after a failed load -- otherwise a transient error sticks
    // until a page reload or sign-out (Codex #241)
    if (snap.key !== key || snap.status === "error") { lastTick = tick; void load(key, session); return; }
    // Many components call this hook; one re-read per tick, not one per component.
    if (snap.status === "ready" && tick !== lastTick) { lastTick = tick; void load(key, session, true); }
  }, [key, session, tick]);
  return useSyncExternalStore(subscribe, () => snap);
}

/**
 * Change the team's position, the involved star, or both (`stance: null` clears the position). Resolves only after the
 * server confirms; the store then shows what the server saved. Rejects with a sentence the UI can show -- nothing is
 * changed locally on failure, so the screen never shows a position the server does not have.
 */
export async function savePosition(session: string, bill: string, change: { stance?: Stance | null; involved?: boolean }, by: string): Promise<void> {
  const res = await apiFetch("/api/bill-positions", {
    method: "PUT", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ state: APP_STATE, session_code: session, bill_number: bill, ...change }),
  });
  if (res.status === 409) {
    if (snap.key) void load(snap.key, session, true);   // show what the teammate saved
    throw new Error("A teammate changed this bill at the same moment. Your change was not saved; look again and retry.");
  }
  if (!res.ok) {
    const s = await statusFrom(res);
    throw new Error(s === "not_member" ? "Your account isn't on this team's list."
      : s === "not_configured" ? "The team list isn't set up yet."
      : `Couldn't save (HTTP ${res.status}). Nothing was changed.`);
  }
  const saved = await res.json();
  writes++;
  const m = new Map(snap.byBill), old = m.get(bill);
  const stance: Stance | null = isStance(saved?.stance) ? saved.stance : null, involved = saved?.involved === 1;
  if (stance || involved) {
    const moved = !old || old.stance !== stance;
    m.set(bill, { stance, involved, updatedAt: moved ? new Date().toISOString() : old.updatedAt, updatedBy: moved ? by : old.updatedBy });
    trackPositioned(session, [bill], true);
  } else m.delete(bill);
  set({ ...snap, byBill: m });
}

export interface HistoryResult { changes: PositionChange[]; more: boolean; }
/** One bill's changes, newest first. Throws when it can't be read: that is not the same as "no changes". */
export async function loadHistory(session: string, bill: string): Promise<HistoryResult> {
  const res = await apiFetch(`/api/bill-positions/history?state=${encodeURIComponent(APP_STATE)}&session=${encodeURIComponent(session)}&bill_number=${encodeURIComponent(bill)}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  if (!Array.isArray(body?.history)) throw new Error("no history in the answer");
  const changes: PositionChange[] = [];
  for (const h of body.history) {
    changes.push({ id: h.id, at: h.at ?? "", by: typeof h.actor_name === "string" ? h.actor_name : "",
      from: isStance(h.from_stance) ? h.from_stance : null, to: isStance(h.to_stance) ? h.to_stance : null,
      wasInvolved: h.from_involved === 1, involved: h.to_involved === 1 });
  }
  return { changes, more: body.more === true };
}
