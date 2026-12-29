// The legislator page's elections block (approved v9, owner 2026-12-21): EL = { races, seat, president, missing }.
//
//   Election_Results tab (pa_elections.py, OpenElections county returns) -> each year's general and primary
//   District_Vote tab    (pa_elections.py)                               -> the presidential vote inside the district
//
// The same rules as the demo's generator (it built the approved page's own EL from the job's grids):
//   - a race's line is its winner (Rank 1); a race the job could not split into people (Reconciled = N) is a HOLE with
//     its reason, never a number; a race short a county carries "<County> County missing";
//   - the primary shown is the winner's own party's primary;
//   - Seat = the last two COMPLETE general margins: close under 5 points, leans 5-10, safe over 10; fewer than two
//     complete generals says so;
//   - a year with no row in the tab is "no race in the source" (the page's own words), never a made-up result.
// A state with no results source (Virginia, 2026-12-21: the owner keeps the section and asks for a source) gets every
// year of its chamber as a hole that says the results are not loaded yet. Pure: the bare-node golden runs it.

export const RESULTS_HEADER = ["Chamber", "District", "Date", "Stage", "Special", "Contest Party", "Candidate", "Party",
  "Votes", "Share", "Rank", "Candidates", "Margin", "Reconciled", "Complete", "Missing Counties", "Source"];
export const DISTRICT_HEADER = ["Chamber", "District", "Year", "Office", "D", "R", "Other", "Complete", "Missing Counties", "Source"];

export type Won = { share: number; margin: number; unopposed: boolean; partial?: string };
export type Race = Won | { hole: string } | null;
// a counted race (not a hole, not absent): an own-property check, so nothing inherited can read as a result
const isWon = (g: Race): g is Won => !!g && Object.prototype.hasOwnProperty.call(g, "share");
export interface Elections {
  races: Record<string, { general: Race; primary: Race }>;
  seat: string;
  president: { d: number; r: number; complete: boolean; missing: string } | null;
  missing: Record<string, string>;
  none?: string;   // no results at all: the page says this once, in place of every empty year
  failed?: boolean;   // `none` because the source did not answer, not because there is nothing: drawn as a problem
}

type Row = Record<string, string>;
const title = (s: string) => s.toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
// "0168" and "168" are one district; "16A" and "16B" are two (a lettered seat is compared exactly, never by its number)
const sameDistrict = (a: string, b: string) => {
  const x = a.trim(), y = b.trim();
  return /^\d+$/.test(x) && /^\d+$/.test(y) ? Number(x) === Number(y) : x === y;
};

/** The grid's rows as objects, or null when the header is not the expected one (gviz answers a missing tab with
 *  another tab's rows, so a header that does not match is "no such tab", never data). */
export function rowsOf(grid: string[][], header: string[]): Row[] | null {
  const rows = grid.filter((r) => r.some((c) => (c ?? "").trim() !== ""));
  if (!rows.length) return null;
  const head = rows[0].slice(0, header.length).map((c) => c.trim());
  if (head.join("|") !== header.join("|")) return null;
  return rows.slice(1).map((r) => Object.fromEntries(header.map((h, i) => [h, (r[i] ?? "").trim()])));
}

function line(rs: Row[]): { race: Race; party: string | null } {
  if (!rs.length) return { race: null, party: null };
  const w = rs.reduce((a, b) => (Number(b.Rank) < Number(a.Rank) ? b : a));
  if (w.Reconciled === "N") return { race: { hole: "not verified in the source" }, party: w.Party };
  const share = Number(w.Share), margin = Number(w.Margin || 0);
  if (!Number.isFinite(share) || !Number.isFinite(margin)) return { race: { hole: "the source's numbers do not read" }, party: w.Party };
  const out: Race = { share, margin, unopposed: Number(w.Candidates) === 1 };
  if (w.Complete === "N") out.partial = (w["Missing Counties"] ? title(w["Missing Counties"]) : "a") + " County missing";
  return { race: out, party: w.Party };
}

/** EL for one member from the two tabs. `years`: the member's chamber's election years (state words, el_years);
 *  `since`: the first year the source covers (the current map). */
export function buildElections(x: {
  results: Row[]; district: Row[]; chamber: string; seat: string; years: string[]; since: number;
}): Elections {
  const mine = x.results.filter((r) => r.Chamber === x.chamber && sameDistrict(r.District, x.seat) && r.Special !== "Y");
  const races: Elections["races"] = {};
  for (const y of x.years.filter((y) => Number(y) >= x.since)) {
    const g = line(mine.filter((r) => r.Date.startsWith(y) && r.Stage === "general"));
    const p = line(mine.filter((r) => r.Date.startsWith(y) && r.Stage === "primary" && g.party != null && r["Contest Party"] === g.party));
    races[y] = { general: g.race, primary: p.race };
  }
  const done = Object.keys(races).sort().reverse().map((y) => races[y].general)
    .filter(isWon).filter((g) => !g.partial)
    .slice(0, 2);
  let seat = '<span class="ph">not enough complete generals</span>';
  if (done.length === 2) {
    // classified on the raw margins; rounded only for the words (a 4.6-point seat is close, not "leans 5")
    const lo = Math.min(...done.map((c) => c.margin)), m = done.map((c) => Math.round(c.margin * 100));
    seat = `${lo < 0.05 ? "close" : lo <= 0.10 ? "leans" : "safe"} — won by ${m[0]} and ${m[1]} pts`;
  }
  const pv = x.district.find((r) => r.Chamber === x.chamber && sameDistrict(r.District, x.seat) && r.Year === "2024");
  let president: Elections["president"] = null;
  if (pv) {
    const d = Number(pv.D), r = Number(pv.R), t = d + r + Number(pv.Other);
    if (t > 0 && Number.isFinite(t)) president = { d: d / t, r: r / t, complete: pv.Complete === "Y", missing: title(pv["Missing Counties"]) };
  }
  return { races, seat, president, missing: {} };
}

/** EL for a member whose state has no results source yet, or whose source did not answer: every year a hole. */
export function noElections(years: string[], why: string, failed = false): Elections {
  const hole = { hole: why };
  return {
    races: Object.fromEntries(years.map((y) => [y, { general: hole, primary: hole }])),
    seat: `<span class="ph">${why.replace(/[&<>"]/g, "")}</span>`, president: null, missing: {}, none: why, failed,
  };
}
