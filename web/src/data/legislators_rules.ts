// Legislator page rules — reading the `Legislators` tab (states/members.py writes it in every state) and the facts the
// page shows about one member, computed from this session's bill list. Pure and dependency-free so the bare-node
// golden (data/__tests__/legislators.regression.mjs) runs the real code.
//
// Every fact is a count with its denominator ("k of n"), from structural fields only: the bill's Patron ID and each
// co-patron's member_id (ids, never names), the floor events, the outcome, the crossed-over flag. No score, no rank,
// no prediction (docs/ideas/legislator_portfolio.md §3: describing what a member HAS done is Tier 1).
import type { Bill } from "./types";

export const LEGISLATORS_HEADER = ["Member ID", "Name", "Chamber", "District", "Party", "Serving", "Offices (JSON)",
  "Links (JSON)", "Other IDs (JSON)", "Source", "Data As Of (UTC)"];

// Columns written AFTER the fixed header (states/members.py, 2026-12-20), read by name: a tab written before them still
// reads (the fixed header check above is unchanged), and their absence is told apart from an empty cell (audit point 15).
export const LEGISLATORS_EXTRA = ["Email", "Chamber Since"] as const;

export interface Office { kind: string; address: string; phone: string }
export interface Legislator {
  id: string; name: string; chamber: string; district: string; party: string; serving: boolean;
  offices: Office[]; page: string; otherIds: string[];
  /** The email the state publishes; "" = the state publishes none for them; null = the tab has no Email column yet. */
  email: string | null;
  /** First day of their unbroken service in this chamber (ISO date); "" = not on record; null = no such column yet. */
  chamberSince: string | null;
}
export type LegislatorsLoad =
  | { status: "ok"; byId: Map<string, Legislator>; list: Legislator[]; source: string; asOf: string; unreadable: number }
  | { status: "unavailable"; reason: "no_tab" | "bad_header" | "empty" };

function json<T>(cell: string, fallback: T): [T, boolean] {
  if (!cell.trim()) return [fallback, true];
  try { return [JSON.parse(cell) as T, true]; } catch { return [fallback, false]; }
}

export function parseLegislatorsGrid(grid: string[][]): LegislatorsLoad {
  const rows = grid.filter((r) => r.some((c) => c.trim() !== ""));
  if (!rows.length) return { status: "unavailable", reason: "empty" };
  const head = rows[0].slice(0, LEGISLATORS_HEADER.length).map((c) => c.trim());
  if (head.join("|") !== LEGISLATORS_HEADER.join("|")) return { status: "unavailable", reason: "bad_header" };
  const byId = new Map<string, Legislator>();
  const list: Legislator[] = [];
  let unreadable = 0, source = "", asOf = "";
  const fullHead = rows[0].map((c) => c.trim());
  const [emailAt, sinceAt] = LEGISLATORS_EXTRA.map((h) => fullHead.indexOf(h));
  const extra = (r: string[], at: number) => (at < 0 ? null : (r[at] ?? "").trim());
  for (const r of rows.slice(1)) {
    const c = LEGISLATORS_HEADER.map((_, i) => (r[i] ?? "").trim());
    if (!c[0]) { unreadable++; continue; }   // counted and shown; the backend never writes one (golden-checked)
    const [offices, o1] = json<Office[]>(c[6], []);
    const [links, o2] = json<{ page?: string }>(c[7], {});
    const [other, o3] = json<string[]>(c[8], []);
    if (!o1 || !o2 || !o3) unreadable++;     // the row still shows; only the unreadable field is left blank
    const leg: Legislator = {
      id: c[0], name: c[1], chamber: c[2], district: c[3], party: c[4], serving: c[5] === "yes",
      offices: Array.isArray(offices) ? offices.filter((x) => x && (x.address || x.phone)) : [],
      page: typeof links?.page === "string" ? links.page : "",
      otherIds: Array.isArray(other) ? other.filter((x) => typeof x === "string") : [],
      email: extra(r, emailAt), chamberSince: extra(r, sinceAt),
    };
    list.push(leg);
    byId.set(leg.id, leg);
    for (const o of leg.otherIds) if (!byId.has(o)) byId.set(o, leg);   // an old id (VA H0237 -> S0122) still finds them
    source = source || c[9];
    asOf = asOf > c[10] ? asOf : c[10];
  }
  return list.length ? { status: "ok", byId, list, source, asOf, unreadable } : { status: "unavailable", reason: "empty" };
}

export const PARTY_NAME: Record<string, string> = { D: "Democrat", R: "Republican", I: "Independent", NP: "Nonpartisan" };
export const partyName = (p: string) => PARTY_NAME[p] ?? p;
export const idsOf = (l: Legislator) => new Set([l.id, ...l.otherIds]);

/** Bill-number prefix -> origin chamber: the STATE's own map (states/*.ts `chambers`), passed in so this file stays
 *  dependency-free. */
export type Chambers = Record<string, "House" | "Senate">;
/** The chamber a bill started in, from the state's prefix map on its number. An unknown prefix falls back to the
 *  bill's structural fields: its current chamber, or the other one once it has crossed over. */
export function originOf(b: Bill, chambers: Chambers): "House" | "Senate" {
  const c = chambers[b.bill.charAt(0).toUpperCase()];
  if (c) return c;
  return b.crossedOver ? (b.chamber === "House" ? "Senate" : "House") : b.chamber;
}
const FLOOR_OR_LATER = new Set(["signed", "vetoed", "awaiting_governor", "adopted"]);

/** It left its first committee. Where the state publishes a pipeline stage (PA, CA), a stage past the first committee
 *  station counts: a bill reported out sits at floor1 before any vote (Codex, PR #315). Otherwise (VA) the event
 *  fields: a floor vote either way, a crossing, or an end only a floor can give. `order` is the state's stage list
 *  (STATE.stages ids); the stage ids are shared by every state's config. */
export function outOfCommittee(b: Bill, order: readonly string[] = []): boolean {
  const at = b.pipeline ? order.indexOf(b.pipeline.stage) : -1, first = order.indexOf("committee1");
  if (at >= 0 && first >= 0 && at > first) return true;
  return b.floorHouse !== "" || b.floorSenate !== "" || b.crossedOver || FLOOR_OR_LATER.has(b.outcome);
}
/** It passed the floor of the chamber it started in. */
export function passedChamber(b: Bill, chambers: Chambers): boolean {
  const f = originOf(b, chambers) === "Senate" ? b.floorSenate : b.floorHouse;
  return f === "passed" || b.outcome === "signed" || b.outcome === "vetoed" || b.outcome === "awaiting_governor";
}
/** It became law (signed) or, for a resolution, was adopted. */
export const becameLaw = (b: Bill) => b.outcome === "signed" || b.outcome === "adopted";

export type BillFilter = "carried" | "out" | "passed" | "law" | "cosigned";

export interface MemberBills {
  carried: Bill[];       // Patron ID is theirs
  cosigned: Bill[];      // a co-patron member_id is theirs (bills they carry are not counted twice)
  out: Bill[]; passed: Bill[]; law: Bill[];
}

export function billsOf(ids: Set<string>, bills: Bill[], chambers: Chambers, order: readonly string[] = []): MemberBills {
  const carried = bills.filter((b) => ids.has(b.patronId));
  const cosigned = bills.filter((b) => !ids.has(b.patronId) && (b.copatrons ?? []).some((c) => ids.has(c.memberId)));
  return { carried, cosigned, out: carried.filter((b) => outOfCommittee(b, order)), passed: carried.filter((b) => passedChamber(b, chambers)),
           law: carried.filter(becameLaw) };
}

// ── who they work with ────────────────────────────────────────────────────────────────────────────────────────────
// A pattern, not a one-off (owner 2026-11-20, v5): someone is listed only when they share at least MIN_SHARED bills
// AND do so at RATIO or more times their usual rate on other bills from the same party. Measured on PA Borowski
// 2023-26 the top raw co-signer signed 86% of all House Democrats' bills, so a raw count lists the habitual signers;
// the rate rule lists the real ties. The owner's rule used 10 shared bills over four sessions; one session is a
// quarter of that, so the floor here is 3 (said on the page).
export const MIN_SHARED = 3;
export const RATIO = 1.5;

export interface Tie {
  id: string;            // the other member's id (their canonical id when the directory knows them)
  shared: number;        // k
  of: number;            // n
  usual: number;         // their usual rate on comparable bills, 0..1
  comparable: number;    // how many comparable bills that rate is over
}

const partyOfBill = (b: Bill, dir: Map<string, Legislator>) => dir.get(b.patronId)?.party ?? "";
const canon = (id: string, dir: Map<string, Legislator>) => dir.get(id)?.id ?? id;

function qualifies(t: Tie): boolean {
  if (t.shared < MIN_SHARED || !t.of) return false;
  if (!t.usual) return t.comparable > 0;           // never signs comparable bills, yet signed these: a tie
  return t.shared / t.of >= RATIO * t.usual;
}
const byStrength = (a: Tie, b: Tie) => b.shared - a.shared || (b.shared / b.of) - (a.shared / a.of) || a.id.localeCompare(b.id);

/** Who co-signs THIS member's bills unusually often: each co-signer's share of these bills against their share of
 *  other bills sponsored by the same party. */
export function repeatCosigners(ids: Set<string>, me: Legislator, bills: Bill[], dir: Map<string, Legislator>): Tie[] {
  // only bills whose co-sponsor list is known: the comparison pool excludes unknown lists, so this side must too
  const mine = bills.filter((b) => ids.has(b.patronId) && b.copatrons !== null);
  if (!mine.length) return [];
  const shared = new Map<string, number>();
  for (const b of mine) for (const c of new Set((b.copatrons ?? []).map((x) => canon(x.memberId, dir)).filter(Boolean))) {
    if (!ids.has(c)) shared.set(c, (shared.get(c) ?? 0) + 1);
  }
  const comparable = bills.filter((b) => !ids.has(b.patronId) && b.copatrons !== null && partyOfBill(b, dir) === me.party);
  const out: Tie[] = [];
  for (const [id, k] of shared) {
    const pool = comparable.filter((b) => canon(b.patronId, dir) !== id);
    const signs = pool.filter((b) => (b.copatrons ?? []).some((c) => canon(c.memberId, dir) === id)).length;
    const t = { id, shared: k, of: mine.length, usual: pool.length ? signs / pool.length : 0, comparable: pool.length };
    if (qualifies(t)) out.push(t);
  }
  return out.sort(byStrength);
}

/** Whose bills THIS member signs unusually often: their share of each sponsor's bills against their share of other
 *  bills from that sponsor's party. */
export function sponsorsTheySign(ids: Set<string>, bills: Bill[], dir: Map<string, Legislator>): Tie[] {
  const signed = (b: Bill) => (b.copatrons ?? []).some((c) => ids.has(c.memberId));
  const bySponsor = new Map<string, Bill[]>();
  for (const b of bills) {
    if (!b.patronId || ids.has(b.patronId) || b.copatrons === null) continue;
    const s = canon(b.patronId, dir);
    bySponsor.set(s, [...(bySponsor.get(s) ?? []), b]);
  }
  const out: Tie[] = [];
  for (const [id, theirs] of bySponsor) {
    const k = theirs.filter(signed).length;
    if (k < MIN_SHARED) continue;
    const party = dir.get(id)?.party ?? "";
    const pool = bills.filter((b) => b.copatrons !== null && !ids.has(b.patronId) && canon(b.patronId, dir) !== id
                                     && partyOfBill(b, dir) === party);
    const t = { id, shared: k, of: theirs.length, usual: pool.length ? pool.filter(signed).length / pool.length : 0,
                comparable: pool.length };
    if (qualifies(t)) out.push(t);
  }
  return out.sort(byStrength);
}

/** k of n of their bills with at least one co-signer from another party (party known for every co-signer counted). */
export function crossPartyBills(ids: Set<string>, me: Legislator, bills: Bill[], dir: Map<string, Legislator>):
  { k: number; n: number } {
  const mine = bills.filter((b) => ids.has(b.patronId) && b.copatrons !== null);
  const k = mine.filter((b) => (b.copatrons ?? []).some((c) => {
    const p = dir.get(c.memberId)?.party;
    return !!p && !!me.party && p !== me.party;
  })).length;
  return { k, n: mine.length };
}

/** The member's committee seats from the roster tab, officers first (Chair, Vice Chair, …), then by name. */
export interface Seat { committee: string; chamber: string; role: string }
export function seatsOf(ids: Set<string>, committees: Iterable<{ chamber: string; name: string; seats: { memberId: string; role: string }[] }>): Seat[] {
  const out: Seat[] = [];
  for (const c of committees) for (const s of c.seats) if (ids.has(s.memberId)) out.push({ committee: c.name, chamber: c.chamber, role: s.role });
  const rank = (r: string) => (r === "Chair" || r === "Co-Chair" ? 0 : r === "Vice Chair" ? 1 : r ? 2 : 3);
  return out.sort((a, b) => rank(a.role) - rank(b.role) || a.committee.localeCompare(b.committee));
}

/** "k of n" as the page prints it. */
export const kOfN = (k: number, n: number) => `${k.toLocaleString()} of ${n.toLocaleString()}`;
export const pct = (x: number) => `${Math.round(x * 100)}%`;

// ── Finding a member by what a person types (the directory box and the site search) ──
// A name (every word must appear, any order) or a district ("72", "district 72", "HD 72", "House 72", "SD 5",
// "Senate 5", "AD 17", "Assembly 17"). The chamber words come from the member's own chamber and the state's label for
// it (`labels`, e.g. House → Assembly in California), never a per-state list here. Serving members only. This matches
// what a PERSON typed; it never joins records by name (those joins go by member id).
const DISTRICT_WORDS = new Set(["district", "dist", "dist.", "d", "#"]);
const digits = (d: string) => (/^\d+$/.test(d.trim()) ? String(Number(d.trim())) : d.trim().toLowerCase());

export function districtQuery(query: string): { chamber: string; district: string } | null {
  const t = query.trim().toLowerCase().replace(/#/g, " # ").split(/\s+/).filter(Boolean);
  if (!t.length) return null;
  const i = t.length - 1;
  let tail = t[i];
  let head = "";
  const glued = /^([a-z]+)(\d+)$/.exec(tail);            // "hd72"
  if (glued) { head = glued[1]; tail = glued[2]; }
  if (!/^\d+$/.test(tail)) return null;
  const words = [...t.slice(0, i), ...(head ? [head] : [])].filter((w) => !DISTRICT_WORDS.has(w));
  if (words.length > 1) return null;
  return { chamber: words[0] ?? "", district: String(Number(tail)) };
}

function chamberMatches(word: string, chamber: string, labels: Record<string, string>): boolean {
  if (!word) return true;
  const names = [chamber, labels[chamber] ?? chamber].map((s) => s.toLowerCase()).filter(Boolean);
  return names.some((n) => n === word || n.startsWith(word) || `${n[0]}d` === word);
}

/**
 * Text as a search compares it: lower case, accents dropped, and the curly apostrophe a phone types made straight. So
 * "perez" finds Sasha Pérez and "O’Mara" finds O'Mara. Only for comparing; names are always shown as the source has them.
 */
export const searchText = (s: string): string =>
  s.normalize("NFD").replace(/\p{M}/gu, "").replace(/[\u2018\u2019\u02BC]/g, "'").toLowerCase();

export function findMembers(list: Legislator[], query: string, labels: Record<string, string> = {}): Legislator[] {
  const q = searchText(query.trim());
  if (!q) return [];
  const serving = list.filter((l) => l.serving);
  const dq = districtQuery(q);
  if (dq) {
    return serving
      .filter((l) => digits(l.district) === dq.district && chamberMatches(dq.chamber, l.chamber, labels))
      .sort((a, b) => a.chamber.localeCompare(b.chamber));
  }
  const words = q.split(/\s+/);
  return serving
    .filter((l) => { const n = searchText(l.name); return words.every((w) => n.includes(w)); })
    .sort((a, b) => a.name.localeCompare(b.name));
}

// The patron's name as a list box shows it, beside the bill number. Display only: the link under it goes by Patron ID.
const ID_SUFFIX = /\s*\([^)]*\)\s*$/;                       // "Stuart (S0078)"
const GENERATION = /,?\s+(jr|sr|ii|iii|iv|v)\.?$/i;            // "Henson, Jr.", "Cifers, III"
export function patronShort(patron: string, fullNames: boolean): string {
  const p = patron.replace(ID_SUFFIX, "").trim();
  if (!fullNames) return p;
  return p.replace(GENERATION, "").trim().split(/\s+/).at(-1) || p;
}

/** The sign-up form's district picker (owner 2026-12-21: "drop down with the delegate name and the district number").
 *  One option per district, in district order: "57 — Katrina Callsen (D)". A district with two serving members
 *  (multi-member seats) is ONE option naming both: a <select> matches by value, so two options with the same
 *  district would make the second unselectable (Gemini PR 343). */
export interface SeatOption { district: string; label: string }
export function seatOptions(list: Legislator[], chamber: "House" | "Senate"): SeatOption[] {
  const num = (d: string) => { const n = parseInt(d, 10); return Number.isFinite(n) ? n : Number.MAX_SAFE_INTEGER; };
  const by = new Map<string, Legislator[]>();
  for (const l of list) {
    const d = l.district.trim();
    if (!l.serving || l.chamber !== chamber || !d) continue;
    by.set(d, [...(by.get(d) ?? []), l]);
  }
  return [...by.entries()]
    .sort(([a], [b]) => num(a) - num(b) || a.localeCompare(b))
    .map(([d, ms]) => ({ district: d, label: `${d} — ${ms.sort((a, b) => a.name.localeCompare(b.name))
      .map((l) => `${l.name}${l.party ? ` (${l.party})` : ""}`).join(", ")}` }));
}
