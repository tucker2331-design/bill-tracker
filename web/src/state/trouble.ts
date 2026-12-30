// Tells our server about failed reads it could not see: the page never reached it, or gave up. Counts only: the name of
// the thing read and how it ended, never who or which bill. Held in the browser until a read works, since a page that
// can't reach the server can't report either. (worker/trouble.js; the guard shows the totals on Health.)
import { apiFetch } from "./auth";

export type Ending = "unreached" | "gaveup" | "unsaved";
const KEY = "bt.trouble", EVERY_MS = 60_000, MAX_KINDS = 40;

const held = (): Record<string, number> => {
  try { const v = JSON.parse(localStorage.getItem(KEY) || "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; }
};
const keep = (v: Record<string, number>) => {
  try { if (Object.keys(v).length) localStorage.setItem(KEY, JSON.stringify(v)); else localStorage.removeItem(KEY); }
  catch (e) { console.warn("trouble count not kept:", e); }
};

export function note(what: string, how: Ending): void {
  const v = held(), k = `${what}|${how}`;
  if (!(k in v) && Object.keys(v).length >= MAX_KINDS) return;
  keep({ ...v, [k]: Math.min(1000, (v[k] || 0) + 1) });
}

let sentAt = 0, busy = false;
/** Called after a read that worked: the server can be reached, so hand over what is held. At most once a minute. */
export async function tell(now = Date.now()): Promise<void> {
  if (busy || now - sentAt < EVERY_MS || !Object.keys(held()).length) return;
  busy = true; sentAt = now;
  try {
    // what is held is shared by every open tab: one sends at a time, so no failure is counted twice
    if (navigator.locks) await navigator.locks.request("bt-trouble", send); else await send();
  } catch (e) {
    console.warn("trouble count not sent; it goes with the next one:", e);
  } finally { busy = false; }
}

async function send(): Promise<void> {
  const v = held(), keys = Object.keys(v);   // read here: another tab may have sent it while this one waited its turn
  if (!keys.length) return;
  const items = keys.map((k) => { const at = k.lastIndexOf("|"); return { what: k.slice(0, at), how: k.slice(at + 1), n: v[k] }; });
  const res = await apiFetch("/api/trouble", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items }) });
  if (!res.ok && res.status !== 400) throw new Error(`HTTP ${res.status}`);   // 400: not a report this server knows; keeping it would block the next
  const left = held();
  for (const k of keys) { const n = (left[k] || 0) - v[k]; if (n > 0) left[k] = n; else delete left[k]; }
  keep(left);
}
