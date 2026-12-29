// The census file for one chamber of this state (/districts/<lower|upper>.json, copied into this state's build only
// by web/vite.config.ts). A static public asset, so no sign-in is involved. Same caching rule as the roster: an
// "unavailable" answer is never cached (the #240 lesson), so the next visit to a page tries again.
import { parseDistrictFile, type DistrictLoad } from "./district_rules";

export * from "./district_rules";

const cache = new Map<string, Promise<DistrictLoad>>();

export function loadDistricts(chamber: "lower" | "upper"): Promise<DistrictLoad> {
  const hit = cache.get(chamber);
  if (hit) return hit;
  const p: Promise<DistrictLoad> = fetch(`/districts/${chamber}.json`, { signal: AbortSignal.timeout(20_000) })
    .then(async (res) => {
      // The site's fallback answers a missing file with the app's own page (HTML), so check the type, not only 200.
      if (!res.ok || !(res.headers.get("content-type") ?? "").includes("json")) return { status: "unavailable", reason: "no_file" } as DistrictLoad;
      return parseDistrictFile(await res.json(), chamber);
    })
    .catch((e) => {
      console.warn("Districts: read failed", e);
      return { status: "unavailable", reason: "no_file" } as DistrictLoad;
    })
    .then((r) => {
      if (r.status !== "ok") cache.delete(chamber);
      return r;
    });
  cache.set(chamber, p);
  return p;
}
