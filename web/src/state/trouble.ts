// Tells our server about failed reads it could not see: the page never reached it, or gave up. Counts only: the name of
// the thing read and how it ended, never who or which bill. Held in the browser until a read works, since a page that
// can't reach the server can't report either. (worker/trouble.js; the guard shows the totals on Health.)
import { apiFetch } from "./auth";

export type Ending = "unreached" | "gaveup" | "unsaved";
// EACH FAILURE IS ITS OWN RECORD, under its own id, never changed after it is written. Every open tab shares this storage,
// so a running total here was miscounted three different ways (docs/failures/lessons/2026-12-29-two-tabs-sent-the-same-count.md).
// With nothing shared to change, any tab may send any record, twice if need be: the server keeps each id once.
const PREFIX = "bt.trouble.", EVERY_MS = 60_000, MAX_HELD = 1000, PER_REPORT = 200;

const held = (): string[] => Object.keys(localStorage).filter((k) => k.startsWith(PREFIX));

export function note(what: string, how: Ending): void {
  try {
    if (held().length >= MAX_HELD) { console.warn("trouble not kept, too much is waiting:", what, how); return; }
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(PREFIX + id, `${Date.now()}|${what}|${how}`);
  } catch (e) { console.warn("trouble not kept:", what, how, e); }
}

let sentAt = 0, busy = false;
/** Called after a read that worked: the server can be reached, so hand over what is held. At most once a minute. */
export async function tell(now = Date.now()): Promise<void> {
  if (busy || now - sentAt < EVERY_MS) return;
  busy = true;
  try {
    const keys = held().slice(0, PER_REPORT);
    if (!keys.length) return;
    sentAt = now;
    const items = keys.map((k) => { const [at, what, how] = (localStorage.getItem(k) ?? "").split("|"); return { id: k.slice(PREFIX.length), what, how, age: Math.max(0, now - Number(at)) }; })
      .filter((i) => i.how);   // gone since the line above: another tab has just sent it
    if (!items.length) return;
    const res = await apiFetch("/api/trouble", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items }) });
    if (!res.ok && res.status !== 400) throw new Error(`HTTP ${res.status}`);   // 400: refused and logged there; keeping it would block the rest
    for (const i of items) localStorage.removeItem(PREFIX + i.id);
  } catch (e) {
    console.warn("trouble count not sent; it goes with the next one:", e);
  } finally { busy = false; }
}
