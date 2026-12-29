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
import { READ_TIMEOUT_MS, readSheet } from "./sheet_read";
import { STATE } from "../states";
import { pageWords } from "../states/types";
import { loadDistricts, chamberFile, findDistrict } from "./district_facts";
import { parseCsv } from "./gviz";
import { buildElections, noElections, rowsOf, DISTRICT_HEADER, RESULTS_HEADER, type Elections } from "./legislator_elections";
import { assemblePage, parseMemberStats, seatsNote, type PageDetail } from "./legislator_assemble";
import { unpackDetail } from "./legislator_detail";
import { loadLegislators } from "./legislators";
import { loadRoster } from "./roster";

export type V6Load = { status: "loading" } | { status: "none"; why?: string } | { status: "ok"; data: Record<string, unknown> } | { status: "error"; why: string };

/** Our own JSON files, under the same time limit as a sheet read: a request that never answers must end in an error, not
 *  in "Loading…" for good. */
const file = (url: string) => fetch(url, { signal: AbortSignal.timeout(READ_TIMEOUT_MS) });
const isJson = (r: Response) => r.ok && (r.headers.get("content-type") ?? "").includes("json");

/** One member's approved-page data, "none" (the older page) or an error the page shows. */
export async function loadLegislatorPage(id: string, epoch = 0): Promise<V6Load> {
  try {
    const r = await file(`/legislator_pages/${encodeURIComponent(id)}.json`);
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
  // from here on the state HAS this page, so falling back to the basic one is a failure, and `why` puts it on the screen
  if (leg.status !== "ok") return { status: "none", why: "the member list could not be loaded" };
  const me = leg.byId.get(id);
  if (!me) return { status: "none", why: "this member is not in the member list" };
  const ch = chamberFile(me.chamber);
  const words = ch ? pageWords(cfg, ch, me.district) : undefined;
  if (!ch || !words) return { status: "none", why: `their district reads "${me.chamber} ${me.district}", which is not one we know` };
  const res = await readSheet(sheetUrl("Member_Stats", { tq: `select * where A = '${me.id}'`, headers: "1" }));
  if (!res.ok) return { status: "none", why: "their saved record could not be loaded" };
  const st = parseMemberStats(parseCsv(res.text), me.id);
  if (st.status === "none") { console.warn(`Legislator page: ${st.why}; showing the older page`); return { status: "none", why: "their record has not been saved yet, or could not be read" }; }
  if (st.status === "error") return { status: "error", why: st.why };
  const [cf, roster, el] = await Promise.all([loadDistricts(ch), loadRoster(epoch), loadElections(me.chamber, me.district, words)]);
  if (cf.status !== "ok") return { status: "error", why: `the ${ch} census file is ${cf.reason}` };
  const hit = findDistrict(cf.file, me.district);
  if (!hit) return { status: "error", why: `the census file has no district ${me.district}` };
  const dr = await file(`/districts/detail/${ch}/${encodeURIComponent(hit[0])}.json`);
  if (!isJson(dr)) return { status: "error", why: `no neighbourhood file for district ${hit[0]}` };
  const detail = unpackDetail(await dr.json()) as unknown as PageDetail;
  // an unreadable roster would draw "no committees", which is false: a visible error instead (loadRoster already
  // keeps the last good read through a blip)
  // A tab written with no seat is a state's between-sessions roster only where the state says so (cfg.rosterEmpty):
  // the page then shows no seats and says why, in place of the roster's source line.
  const between = roster.status === "unavailable" && roster.reason === "no_rows" && cfg.rosterEmpty;
  if (roster.status !== "ok" && !between) return { status: "error", why: `the committee roster is unavailable (${roster.reason})` };
  const committees = roster.status === "ok" ? [...roster.byKey.values()] : [];
  const data = assemblePage({
    me, stats: st.stats, members: leg.list, committees, detail, chamber: cf.file, prefix: STATE.chambers,
    text: cfg.text, words: { ...words, seats_info: seatsNote(me, committees, words.seats_info, between ? cfg.rosterEmpty : undefined) },
  });
  return { status: "ok", data: { ...data, EL: el } };
}

/** The member's elections (approved v9). A state with no source shows every year as not loaded; a source that does
 *  not answer, or answers with another tab, shows every year as unavailable (visible on the page, never a blank). */
async function loadElections(chamber: string, seat: string, words: Record<string, string>): Promise<Elections> {
  const cfg = STATE.legislatorPage;
  const years = (words.el_years ?? "").split(",").map((y) => y.trim()).filter(Boolean);
  if (!cfg?.elections) return noElections(years, cfg?.electionsNone ?? "Election results are not loaded yet.");
  const q = { tq: `select * where A = '${chamber.replace(/'/g, "")}'`, headers: "1" };
  const since = cfg.elections.since;
  let tabs: { results: Record<string, string>[]; district: Record<string, string>[] };
  try {   // only the outside reads are caught: a bug in our own transform below must surface, not read as an outage
    const [a, b] = await Promise.all([
      readSheet(sheetUrl("Election_Results", q)),
      readSheet(sheetUrl("District_Vote", q)),
    ]);
    if (!a.ok || !b.ok) throw new Error(`HTTP ${a.status}/${b.status}`);
    const results = rowsOf(parseCsv(a.text), RESULTS_HEADER), district = rowsOf(parseCsv(b.text), DISTRICT_HEADER);
    if (!results || !district) throw new Error("the Election_Results or District_Vote tab is missing");
    tabs = { results, district };
  } catch (e) {
    console.warn(`Legislator page: elections unavailable (${(e as Error).message})`);   // API_FAILURE, shown as holes
    return noElections(years.filter((y) => Number(y) >= since), "Election results could not be loaded right now.", true);
  }
  return buildElections({ ...tabs, chamber, seat, years, since });
}
