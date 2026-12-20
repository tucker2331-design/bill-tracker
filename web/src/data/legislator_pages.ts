// The approved legislator page's data for one member (views/LegislatorV6.tsx).
//
// Owner, 2026-12-19: "legislators and reps come and go the info fills into automatically is how it should work we
// shouldnt have to store a bunch of individual files for each and update them each time." So NO member's data is
// stored in the repo or shipped in a build. The page asks for it at view time; until the shared builder exists (one
// builder that assembles every member's page from the shared tabs and per-state files -- [[ideas/legislator_portfolio]]),
// the answer is "none" for every member and the site shows the older legislator page. The design check
// (tools/design_match) feeds the approved page's own sample data here, so the approved page is still checked pixel
// for pixel on every change.
export type V6Load = { status: "loading" } | { status: "none" } | { status: "ok"; data: Record<string, unknown> } | { status: "error"; why: string };

/** One member's approved-page data, or "none" when nothing provides it yet. A missing answer is "none", never an error:
 *  the site's fallback answers an unknown path with its own page (HTML), so the TYPE is checked, not only the status. */
export async function loadLegislatorPage(id: string): Promise<V6Load> {
  try {
    const r = await fetch(`/legislator_pages/${encodeURIComponent(id)}.json`);
    if (!r.ok || !(r.headers.get("content-type") ?? "").includes("json")) return { status: "none" };
    return { status: "ok", data: (await r.json()) as Record<string, unknown> };
  } catch (e) {
    return { status: "error", why: (e as Error).message };
  }
}
