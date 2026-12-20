// The approved legislator page's data for one member (views/LegislatorV6.tsx).
//
// Owner, 2026-12-19: "legislators and reps come and go the info fills into automatically is how it should work we
// shouldnt have to store a bunch of individual files for each and update them each time." So NO member's data is
// stored in the repo or shipped in a build. The page is ASSEMBLED at view time (data/legislator_assemble.ts) from the
// Member_Stats tab the state's daily job writes (legislators/va_job.py, pa_job.py), the Legislators and Committee_Roster tabs,
// and the state's per-district census files. A state with no Member_Stats job yet, or a member with no row, gets the
// older legislator page ("none"); a source that answers wrongly is an error the page shows, never a half page.
//
// The design check (tools/design_match) serves the approved page's own sample data as /legislator_pages/<id>.json;
// that path is asked first and exists nowhere else (a real visit gets the site's HTML fallback, read as "absent").
import { sheetUrl } from "../config";
import { apiFetch } from "../state/auth";
import { STATE } from "../states";
import { pageWords } from "../states/types";
import { loadDistricts, chamberFile, findDistrict } from "./district_facts";
import { parseCsv } from "./gviz";
import { assemblePage, parseMemberStats, type PageDetail } from "./legislator_assemble";
import { unpackDetail } from "./legislator_detail";
import { loadLegislators } from "./legislators";
import { loadRoster } from "./roster";

export type V6Load = { status: "loading" } | { status: "none" } | { status: "ok"; data: Record<string, unknown> } | { status: "error"; why: string };

const isJson = (r: Response) => r.ok && (r.headers.get("content-type") ?? "").includes("json");

/** One member's approved-page data, "none" (the older page) or an error the page shows. */
export async function loadLegislatorPage(id: string, epoch = 0): Promise<V6Load> {
  try {
    const r = await fetch(`/legislator_pages/${encodeURIComponent(id)}.json`);
    if (isJson(r)) return { status: "ok", data: (await r.json()) as Record<string, unknown> };
    return await assemble(id, epoch);
  } catch (e) {
    return { status: "error", why: (e as Error).message };
  }
}

async function assemble(id: string, epoch: number): Promise<V6Load> {
  const cfg = STATE.legislatorPage;
  if (!cfg) return { status: "none" };                                // this state has no Member_Stats job yet
  if (!/^[A-Za-z0-9]+$/.test(id)) return { status: "none" };          // ids are LIS member numbers; never into a query
  const leg = await loadLegislators(epoch);
  if (leg.status !== "ok") return { status: "none" };
  const me = leg.byId.get(id);
  if (!me) return { status: "none" };
  const ch = chamberFile(me.chamber);
  const words = ch ? pageWords(cfg, ch, me.district) : undefined;
  if (!ch || !words) return { status: "none" };
  const res = await apiFetch(sheetUrl("Member_Stats", { tq: `select * where A = '${me.id}'`, headers: "1" }), { cache: "no-store" });
  if (!res.ok) return { status: "none" };
  const st = parseMemberStats(parseCsv(await res.text()), me.id);
  if (st.status === "none") { console.warn(`Legislator page: ${st.why}; showing the older page`); return { status: "none" }; }
  if (st.status === "error") return { status: "error", why: st.why };
  const [cf, roster] = await Promise.all([loadDistricts(ch), loadRoster(epoch)]);
  if (cf.status !== "ok") return { status: "error", why: `the ${ch} census file is ${cf.reason}` };
  const hit = findDistrict(cf.file, me.district);
  if (!hit) return { status: "error", why: `the census file has no district ${me.district}` };
  const dr = await fetch(`/districts/detail/${ch}/${encodeURIComponent(hit[0])}.json`);
  if (!isJson(dr)) return { status: "error", why: `no neighbourhood file for district ${hit[0]}` };
  const detail = unpackDetail(await dr.json()) as unknown as PageDetail;
  // an unreadable roster would draw "no committees", which is false: a visible error instead (loadRoster already
  // keeps the last good read through a blip)
  // A tab written with no seat is a state's between-sessions roster only where the state says so (cfg.rosterEmpty):
  // the page then shows no seats and says why, in place of the roster's source line.
  const between = roster.status === "unavailable" && roster.reason === "no_rows" && cfg.rosterEmpty;
  if (roster.status !== "ok" && !between) return { status: "error", why: `the committee roster is unavailable (${roster.reason})` };
  const committees = roster.status === "ok" ? roster.byKey.values() : [];
  const data = assemblePage({
    me, stats: st.stats, members: leg.list, committees, detail, chamber: cf.file, prefix: STATE.chambers,
    text: cfg.text, words: between ? { ...words, seats_info: cfg.rosterEmpty as string } : words,
  });
  return { status: "ok", data };
}
