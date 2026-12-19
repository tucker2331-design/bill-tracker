// The member directory, read ONLY through the signed-in Worker (/api/sheet) from the `Legislators` tab that every
// state's job writes (states/members.py). Same caching rule as the roster: an "unavailable" answer is never cached
// (the #240 lesson), and a re-read that fails keeps the last good read on screen.
import { sheetUrl } from "../config";
import { apiFetch } from "../state/auth";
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
