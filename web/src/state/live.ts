// "The data may have moved — ask again." One signal for every screen that keeps its own copy of something.
//
// Owner 2026-12-16: "I have to force refresh to see up to date info, I want the site to do it automatically."
// The bill and calendar feeds already had a freshness gate (App.tsx polls their stamp cells), but every OTHER copy
// on the page was read once and kept for the page's life: the team's positions and contact log (typed by
// teammates in D1), the War Room calls and the House roster (sheet tabs written by the workers), the Health tab.
// A teammate's change, or a new worker cycle, never reached an open tab. This module is the missing signal.
//
// Three kinds, because the sources move differently:
//   "feed" -- the bill or calendar stamp cell ACTUALLY advanced (App's freshness gate): a worker cycle landed.
//   "away" -- the tab came back after being hidden for AWAY_MS or more. Worker tabs with no stamp of their own
//             (War Room calls, the roster, the Health tab's reads) are re-asked then: the tab may have slept
//             through their cycle. Their caches decide whether that costs a read.
//   "team" -- teammates' own entries in D1 (positions, contact log). Small reads with no stamp to watch, so:
//             every TEAM_MS while the tab is visible, and on coming back after being away.
// A hidden tab asks nothing: the browser already throttles it, and its people are not looking.
import { useSyncExternalStore } from "react";

export type LiveKind = "feed" | "away" | "team";

/** How long a tab must be hidden before coming back counts as "away" (a quick alt-tab is not). */
export const AWAY_MS = 30_000;
/** Team data re-read cadence while the tab is visible. Positions are one small JSON read. */
export const TEAM_MS = 120_000;

const ticks: Record<LiveKind, number> = { feed: 0, away: 0, team: 0 };
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export function bumpLive(kind: LiveKind): void { ticks[kind] += 1; emit(); }

/** A counter that changes when that kind of data may have moved: put it in an effect's deps to re-read. */
export function useLive(kind: LiveKind): number {
  return useSyncExternalStore(subscribe, () => ticks[kind]);
}

/** feed + away as one number: for worker-written copies that have no stamp of their own. */
export function useFeedOrAway(): number {
  return useSyncExternalStore(subscribe, () => ticks.feed * 1_000_003 + ticks.away);
}

// The timers are installed once, by the first screen that asks (App mounts after sign-in).
let started = false;
export function startLive(now: () => number = Date.now): () => void {
  if (started || typeof document === "undefined") return () => {};
  started = true;
  // "Left" = the tab was hidden OR the window lost focus (switching to another app often leaves a tab "visible").
  let leftAt: number | null = document.visibilityState === "hidden" ? now() : null;
  const leave = () => { if (leftAt === null) leftAt = now(); };
  const back = () => {
    if (document.visibilityState === "hidden") return;
    const away = leftAt !== null && now() - leftAt >= AWAY_MS;
    leftAt = null;
    if (away) { bumpLive("away"); bumpLive("team"); }
  };
  const onVis = () => (document.visibilityState === "hidden" ? leave() : back());
  const id = setInterval(() => { if (document.visibilityState === "visible") bumpLive("team"); }, TEAM_MS);
  document.addEventListener("visibilitychange", onVis);
  window.addEventListener("blur", leave);
  window.addEventListener("focus", back);
  return () => { started = false; clearInterval(id); document.removeEventListener("visibilitychange", onVis);
    window.removeEventListener("blur", leave); window.removeEventListener("focus", back); };
}
