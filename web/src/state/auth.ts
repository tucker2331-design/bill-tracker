// Google sign-in, client half — F3.
//
// PAIRS WITH worker/auth.js. The browser obtains a signed ID token from Google; the Worker verifies it
// against Google's published keys. There is no client secret anywhere in this repo, because the flow we use
// does not have one — the client id is public by design (it ships in the page for every "Sign in with
// Google" button on the web).
//
// WHY NOT CLOUDFLARE ACCESS: rejected on its pricing MODEL, not its price -- $7/user/month past 50 seats,
// against a user base of volunteers that grows with adoption, which would make our cost scale with our own
// success at the segment least able to pay (docs/architecture/verification_durability.md).
//
// THE GOOGLE TOKEN IS HELD IN MEMORY ONLY, AND ONLY UNTIL IT IS TRADED FOR A SESSION (2026-12-16).
//   - localStorage is readable by any script on the origin, so one XSS is a stolen identity that outlives
//     the page. Nothing here persists anything a script can read.
//   - The old design kept the one-hour Google token and sent it on every call. An hour after sign-in the next
//     call (the freshness poll, fired the moment the tab regains focus) got a 401 and signed the person out,
//     and a reload signed them out too. Owner: "every time I'm away it forces me to log back in".
//   - Now: the token is sent ONCE to POST /api/session, which answers with an HttpOnly session cookie
//     (worker/session.js) that page scripts cannot read. On load we ask GET /api/session who we are, so a
//     reload or a long break keeps you signed in. If the session cannot be created (D1 down) we keep the token
//     and behave exactly as before: degraded, never locked out.

import { useCallback, useEffect, useSyncExternalStore } from "react";

import { GOOGLE_CLIENT_ID } from "../config";
import { START_WAITS_S, retryableStatus, withRetry } from "../data/retry";

const GSI_SRC = "https://accounts.google.com/gsi/client";

export { GOOGLE_CLIENT_ID };

export interface Identity {
  email: string;
  name: string;
  /** The raw Google ID token, ONLY while no session cookie exists (the fallback path). Never logged, never
   *  persisted. Absent once a session is established -- a kept token would expire in an hour and its 401
   *  would sign the person out, the very bug the session fixes. */
  token?: string;
}

/** Header the Worker requires on cookie-authenticated writes (worker/session.js CSRF_HEADER). */
const CLIENT_HEADER = "x-bt-client";

/** Whether we have finished asking the server for an existing session. Until then the gate shows a loading
 *  state, not the sign-in button -- otherwise a signed-in person sees "Sign in" flash on every load. */
let ready = false;
const readyListeners = new Set<(r: boolean) => void>();

type Listener = (id: Identity | null) => void;

let current: Identity | null = null;
const listeners = new Set<Listener>();
const emit = () => listeners.forEach((l) => l(current));
const markReady = () => { if (!ready) { ready = true; readyListeners.forEach((l) => l(true)); } };

/**
 * Ask the Worker whether this browser already has a session. A failure to ASK (offline, 503) is tried again: a tab waking
 * after days asks before the network is back, and one miss used to show "Sign in" to someone still signed in (audit
 * #211). If it still cannot ask, the button shows and the next return to the tab, or the network coming back, asks again.
 */
let restoring: Promise<void> | null = null;
export function restoreSession(): Promise<void> {
  if (restoring) return restoring;
  const askAgainLater = () => {
    const again = () => {
      window.removeEventListener("online", again); window.removeEventListener("focus", again);
      if (!current) { restoring = null; void restoreSession(); }
    };
    window.addEventListener("online", again); window.addEventListener("focus", again);
  };
  restoring = withRetry(() => fetch("/api/session", { credentials: "same-origin", cache: "no-store" }),
    (r) => retryableStatus(r.status), START_WAITS_S)
    .then(async (r) => {
      if (r.ok) {
        const d = await r.json();
        if (d?.email && !current) { current = { email: d.email, name: d.name || d.email }; emit(); }
      } else if (r.status !== 401) {
        console.warn("session check failed: HTTP " + r.status);
        askAgainLater();
      }
    })
    .catch((e) => { console.warn("session check failed:", e); askAgainLater(); })
    .finally(markReady);
  return restoring;
}

/** The session being created right now, if any. Sign-out waits for it (see signOut). */
let pendingSession: Promise<void> | null = null;

/** Trade a fresh Google token for a session cookie. On success the token is dropped from memory. */
function startSession(token: string, name: string): Promise<void> {
  const p = createSessionNow(token, name).finally(() => { if (pendingSession === p) pendingSession = null; });
  pendingSession = p;
  return p;
}
async function createSessionNow(token: string, name: string): Promise<void> {
  try {
    const r = await fetch("/api/session", {
      method: "POST", credentials: "same-origin",
      headers: { "Authorization": `Bearer ${token}`, "content-type": "application/json", [CLIENT_HEADER]: "1" },
      body: JSON.stringify({ name }),
    });
    if (!r.ok) throw new Error("HTTP " + r.status);
    if (current?.token === token) { current = { email: current.email, name: current.name }; emit(); }
  } catch (e) {
    // Visible, not silent: the person stays signed in on the one-hour token, as before this change.
    console.warn("session not started; staying on the one-hour sign-in:", e);
  }
}

/** Decode the payload for DISPLAY ONLY. The Worker is the only thing that VERIFIES. */
function readClaims(jwt: string): { email?: string; name?: string; given_name?: string } | null {
  try {
    const p = jwt.split(".")[1];
    const pad = p.length % 4 === 0 ? "" : "=".repeat(4 - (p.length % 4));
    return JSON.parse(atob(p.replace(/-/g, "+").replace(/_/g, "/") + pad));
  } catch {
    return null;
  }
}

let scriptPromise: Promise<void> | null = null;
const SCRIPT_WAITS_S = [1, 2];   // short: where an extension blocks Google the person is told after 3 seconds
// Google's library warns that repeated initialize() calls mean "only the last instance will be used", which
// is the kind of last-writer-wins behaviour that produces an unreproducible sign-in bug. React StrictMode
// re-runs effects in dev, so this WILL happen without a guard. Initialise once per page.
let initialised = false;

/** Load Google's script once. Rejects on failure so the caller can say "sign-in unavailable" out loud. */
function loadGsi(): Promise<void> {
  if (scriptPromise) return scriptPromise;
  // A tab that opens before the network is up misses the first read: try again before saying anything. A failure is not
  // kept, so the next ask (the network back, or a return to the tab) starts over instead of needing a reload.
  scriptPromise = withRetry(loadScriptOnce, () => false, SCRIPT_WAITS_S).catch((e) => { scriptPromise = null; throw e; });
  return scriptPromise;
}
function loadScriptOnce(): Promise<void> {
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = GSI_SRC;
    s.async = true;
    s.defer = true;
    s.onload = () => resolve();
    s.onerror = () => { s.remove(); reject(new Error("Google sign-in script failed to load")); };
    document.head.appendChild(s);
  });
}

/**
 * Prepare sign-in and render Google's button into `target`.
 *
 * Google's own button is used deliberately rather than a styled div: their branding rules require it, and a
 * home-made button is the classic place a phishing lookalike hides. Users should see the control they
 * already recognise.
 */
export async function initSignIn(target: HTMLElement): Promise<void> {
  if (!GOOGLE_CLIENT_ID) throw new Error("GOOGLE_CLIENT_ID is not set in web/src/config.ts");
  await loadGsi();
  const g = gsi();
  if (!g?.accounts?.id) throw new Error("Google sign-in did not initialise");

  if (!initialised) {
    initialised = true;
    g.accounts.id.initialize({
    client_id: GOOGLE_CLIENT_ID,
    callback: (res: { credential?: string }) => {
      const token = res?.credential;
      if (!token) return;                       // no token => not signed in. Never a partial identity.
      const c = readClaims(token);
      if (!c?.email) return;                    // an identity without an email cannot attribute anything
      current = { email: c.email, name: c.given_name || c.name || c.email, token };
      emit();
      void startSession(token, current.name);
    },
      auto_select: false,
      cancel_on_tap_outside: true,
    });
  }
  // renderButton is idempotent per element and must run even when initialize() was skipped, otherwise a
  // remount (StrictMode, or a sign-out) leaves an empty slot where the button should be.
  g.accounts.id.renderButton(target, { theme: "outline", size: "large", text: "signin_with" });
}

/** After sign-in could not load: ask again when the network comes back or the person returns to the tab, and call
 *  `ready` once it loads. Until then what is on screen stays. Returns the way to stop. */
export function whenSignInLoads(ready: () => void): () => void {
  let on = true;
  const stop = () => { on = false; window.removeEventListener("online", ask); window.removeEventListener("focus", ask); };
  const ask = () => { loadGsi().then(() => { if (on) { stop(); ready(); } }, (e) => console.warn("sign-in still unavailable:", e)); };
  window.addEventListener("online", ask); window.addEventListener("focus", ask);
  return stop;
}

/** The slice of Google Identity Services this file uses — typed, so a renamed call fails the build, not the user. */
interface GsiId {
  initialize: (o: Record<string, unknown>) => void;
  renderButton: (el: HTMLElement, o: Record<string, unknown>) => void;
  disableAutoSelect?: () => void;
}
function gsi(): { accounts?: { id?: GsiId } } | undefined {
  return (window as unknown as { google?: { accounts?: { id?: GsiId } } }).google;
}

export function signOut(): void {
  const g = gsi();
  try { g?.accounts?.id?.disableAutoSelect?.(); } catch { /* best effort; local state is what matters */ }
  // End the server session too, or the cookie would sign the person straight back in on the next load. Wait for a
  // session still being created first: a DELETE sent before that POST lands cannot revoke it, and the POST's
  // Set-Cookie would arrive afterwards and sign them back in on reload (PR #298 review).
  const inFlight = pendingSession ?? Promise.resolve();
  void inFlight.then(() => fetch("/api/session", { method: "DELETE", credentials: "same-origin", keepalive: true, headers: { [CLIENT_HEADER]: "1" } }))
    .catch((e) => console.warn("sign-out did not reach the server; the session will lapse on its own:", e));
  current = null;
  emit();
}

/** Whether the existing-session check has finished. */
export function useAuthReady(): boolean {
  useEffect(() => { void restoreSession(); }, []);
  return useSyncExternalStore(onReady, () => ready);
}
const onReady = (l: () => void) => { readyListeners.add(l); return () => { readyListeners.delete(l); }; };

/** Current identity, re-rendering on sign-in/out. */
export function useIdentity(): Identity | null {
  return useSyncExternalStore(onIdentity, () => current);
}
const onIdentity = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/**
 * `fetch` with the bearer token attached.
 *
 * Throws when unauthenticated rather than sending an anonymous request: the Worker would 401 anyway, and a
 * silent anonymous call is how a UI ends up showing "no data" for what is really "not signed in".
 */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  if (!current) throw new Error("not signed in");
  const headers = new Headers(init.headers);
  if (current.token) headers.set("Authorization", `Bearer ${current.token}`);   // fallback path only
  headers.set(CLIENT_HEADER, "1");
  const res = await fetch(path, { ...init, headers, credentials: "same-origin" });
  // A 401 means the session ended (signed out elsewhere, idle 30 days, or the 90-day cap) or, on the fallback
  // path, the Google ID token expired (about an hour). Treat it as a closed session so the
  // sign-in gate reopens, instead of every background read failing behind a screen that still looks signed in
  // (Codex #242). 403 (signed in, not on the team) is a different answer and is left to the caller.
  if (res.status === 401) signOut();
  return res;
}

/** For tests and for the sign-out path. Not exported through the barrel. */
export const __setIdentityForTest = (id: Identity | null) => { current = id; emit(); };
export const useSignOut = () => useCallback(() => signOut(), []);
