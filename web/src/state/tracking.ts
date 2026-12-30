import { useSyncExternalStore } from "react";
import { STATE } from "../states";
import { NO_STARS, emptyStore, placeOldStars, readIds, readStore, setStar, starPositioned, type StarStore } from "./star_rules";

// The global Tracking ↔ full-GA switch + the org's tracked (starred) set. No backend yet for the
// tracked list (clients/positions are parked in the vision §9), so it lives in localStorage and the
// star in the bill card/box is how you build it. A module store keeps every view in sync.
//
// Stars are saved WITH their session (star_rules.ts). Before 2026-12-29 only the bill number was saved, so a new
// session turned a starred HB 1 into a different HB 1. The old list is read once, and never written or deleted.

export type Scope = "tracking" | "full";

const STORE_KEY = "bt.stars.v2";
const OLD_STARS = "bt.tracked", OLD_AUTO = "bt.tracked.fromPosition";
const SCOPE_KEY = "bt.scope";

// localStorage can throw (private mode, blocked, quota) — never let storage access crash the app.
function safeGet(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
/** false = not saved (blocked or full): it lasts for this visit only */
function safeSet(key: string, val: string): boolean {
  try { localStorage.setItem(key, val); return true; } catch (e) { console.warn(`Not saved in this browser: ${key}`, e); return false; }
}

const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const subscribe = (cb: () => void) => { listeners.add(cb); return () => { listeners.delete(cb); }; };

// New users have 0 tracked bills, so default scope is "full" (otherwise the app looks empty); once
// they star bills they flip to "Tracking".
let scope: Scope = safeGet(SCOPE_KEY) === "tracking" ? "tracking" : "full";

let store: StarStore = emptyStore();
let open = "";                               // the numbering of the session on screen; "" until the bill list has loaded
let memoryAhead = false;                     // the last save failed, so memory holds changes the browser does not
let starred: Set<string> = new Set();        // the open session's stars

const getScope = () => scope;
const getStarred = () => starred;   // identity is stable until a change replaces the Set (snapshot-safe)

function show(next: StarStore) {
  store = next;
  const ids = (store.sets[open] ?? NO_STARS).ids;
  if (ids.length !== starred.size || ids.some((id) => !starred.has(id))) starred = new Set(ids);
  emit();
}

/** What is saved now. Another tab may have saved since, so every change starts from this and not from memory. */
function saved(): StarStore | null {
  const raw = safeGet(STORE_KEY);
  try { return readStore(raw); }
  catch (e) {
    // keep the unreadable text beside it: the next save would otherwise overwrite the only copy
    console.error("Stars: the saved list could not be read; a copy is kept", e);
    if (raw !== null) safeSet(`${STORE_KEY}.unreadable`, raw);
    return null;
  }
}

function oldIds(key: string): string[] {
  try { return readIds(safeGet(key)); } catch (e) { console.error(`Stars: ${key} could not be read; it is left as it is`, e); return []; }
}

/** The bill list has loaded: show the stars of ITS session. Called before the list reaches any page. */
export function openStars(sessionCode: string, bills: Iterable<{ bill: string }>) {
  open = STATE.billNumbering(sessionCode);
  let now = memoryAhead ? store : saved();
  if (!now) {
    // in-memory stars win over the old list where storage is blocked: they are this visit's
    now = Object.keys(store.sets).length ? store
      : placeOldStars({ ids: oldIds(OLD_STARS), auto: oldIds(OLD_AUTO) }, STATE.oldStarsFrom, open, new Set(Array.from(bills, (b) => b.bill)));
    memoryAhead = !safeSet(STORE_KEY, JSON.stringify(now));
  }
  show(now);
}

function change(f: (s: StarStore) => StarStore) {
  if (!open) return;   // no bill is on screen before the list has loaded, so nothing can be starred yet
  const was = (memoryAhead ? null : saved()) ?? store, next = f(was);
  if (next !== was) memoryAhead = !safeSet(STORE_KEY, JSON.stringify(next));
  show(next);
}

// another tab starred or un-starred a bill
if (typeof window !== "undefined") window.addEventListener("storage", (e) => {
  if (e.key !== STORE_KEY || !open) return;
  const now = saved();
  if (now) show(now);
});

export function setScope(s: Scope) { scope = s; safeSet(SCOPE_KEY, s); emit(); }

export function toggleTracked(id: string) {
  const on = !starred.has(id);
  change((s) => setStar(s, open, id, on));
}

/** A bill the team took a position on is one the team tracks (owner 2026-12-21: set "Watching", switched to
 *  Tracking, and the bill was not there). Each such bill is starred ONCE: the ids already added are remembered, so
 *  un-starring one later sticks instead of coming back at the next read. `force` (a position just SAVED here) stars it
 *  again even if it was un-starred before: choosing a stance is a fresh signal. */
export function trackPositioned(sessionCode: string, ids: Iterable<string>, force = false) {
  const key = STATE.billNumbering(sessionCode), list = [...ids];
  if (list.length) change((s) => starPositioned(s, key, list, force));
}

export function useScope(): [Scope, (s: Scope) => void] {
  return [useSyncExternalStore(subscribe, getScope), setScope];
}

export function useStarred(): Set<string> {
  return useSyncExternalStore(subscribe, getStarred);
}
