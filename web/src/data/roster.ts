// The committee roster, read ONLY through the signed-in Worker (/api/sheet) from the `Committee_Roster` tab (PA).
// Same caching rule as the War Room calls: an "unavailable" answer is never cached (the #240 lesson), so a missing
// tab or a transient error does not stick for the session; the page then says the roster is unavailable.
import { sheetUrl } from "../config";
import { apiFetch } from "../state/auth";
import { parseCsv } from "./gviz";
import { parseRosterGrid, type RosterLoad } from "./roster_rules";

export * from "./roster_rules";

const TAB = "Committee_Roster";
// Cached per EPOCH (state/live.ts: a new worker cycle, or back after being away), so an open page re-reads
// this tab when it may have moved instead of keeping the first read for the page's life (owner 2026-12-16).
// A re-read that fails keeps the last good read on screen -- a blip must not turn every call into "can't call".
let cached: { epoch: number; p: Promise<RosterLoad> } | null = null;
let lastOk: RosterLoad | null = null;

export function loadRoster(epoch = 0): Promise<RosterLoad> {
  if (cached && cached.epoch === epoch) return cached.p;
  const p: Promise<RosterLoad> = apiFetch(sheetUrl(TAB), { cache: "no-store" })
    .then(async (res) => (res.ok ? parseRosterGrid(parseCsv(await res.text())) : { status: "unavailable", reason: "no_tab" } as RosterLoad))
    .catch((e) => {
      console.warn("Committee roster: read failed", e);
      return { status: "unavailable", reason: "no_tab" } as RosterLoad;
    })
    .then((r) => {
      if (r.status === "ok") { lastOk = r; return r; }
      if (cached?.p === p) cached = null;          // never cache an "unavailable" answer (the #240 lesson)
      if (lastOk) { console.warn("Committee roster: re-read unavailable; keeping the last good read"); return lastOk; }
      return r;
    });
  cached = { epoch, p };
  return p;
}
