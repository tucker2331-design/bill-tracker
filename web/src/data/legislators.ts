// The member directory, read ONLY through the signed-in Worker (/api/sheet) from the `Legislators` tab that every
// state's job writes (states/members.py). Same caching rule as the roster: an "unavailable" answer is never cached
// (the #240 lesson), and a re-read that fails keeps the last good read on screen.
import { useEffect, useSyncExternalStore } from "react";
import { sheetUrl } from "../config";
import { apiFetch } from "../state/auth";
import { useFeedOrAway } from "../state/live";
import { parseCsv } from "./gviz";
import { parseLegislatorsGrid, type LegislatorsLoad } from "./legislators_rules";

export * from "./legislators_rules";

const TAB = "Legislators";
let cached: { epoch: number; p: Promise<LegislatorsLoad> } | null = null;
let lastOk: LegislatorsLoad | null = null;

export function loadLegislators(epoch = 0): Promise<LegislatorsLoad> {
  if (cached && cached.epoch === epoch) return cached.p;
  const p: Promise<LegislatorsLoad> = apiFetch(sheetUrl(TAB), { cache: "no-store" })
    .then(async (res) => (res.ok ? parseLegislatorsGrid(parseCsv(await res.text()))
                                 : { status: "unavailable", reason: "no_tab" } as LegislatorsLoad))
    .catch((e) => {
      console.warn("Legislators: read failed", e);
      return { status: "unavailable", reason: "no_tab" } as LegislatorsLoad;
    })
    .then((r) => {
      if (r.status === "ok") { lastOk = r; return r; }
      if (cached?.p === p) cached = null;          // never cache an "unavailable" answer (the #240 lesson)
      if (lastOk) { console.warn("Legislators: re-read unavailable; keeping the last good read"); return lastOk; }
      return r;
    });
  cached = { epoch, p };
  return p;
}

// ---- one shared read for every component on screen (Gemini PR #341: one load per card) ----
// Every list card draws its patron from the directory. Each card used to run its own effect and state for the same
// cached file; now the directory lives here once and each card only subscribes. The read happens once per feed epoch.
let shown: LegislatorsLoad | undefined;
let shownEpoch = -1;
const listeners = new Set<() => void>();
function want(epoch: number) {
  if (epoch === shownEpoch) return;
  shownEpoch = epoch;
  loadLegislators(epoch).then((r) => {
    if (epoch !== shownEpoch) return;            // a newer epoch asked since; its answer wins
    shown = r;
    listeners.forEach((f) => f());
  });
}
export function useLegislators(): LegislatorsLoad | undefined {
  const feed = useFeedOrAway();
  useEffect(() => want(feed), [feed]);
  return useSyncExternalStore((f) => { listeners.add(f); return () => { listeners.delete(f); }; }, () => shown);
}
