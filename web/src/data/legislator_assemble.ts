// One member's approved legislator page, assembled at view time from shared sources (owner 2026-12-19: "legislators
// and reps come and go the info fills into automatically ... we shouldnt have to store a bunch of individual files").
//
//   Member_Stats tab (legislators/<st>_job.py) -> carry, votes, co-signing, first session, bills
//   Legislators tab                           -> name, party, district; the other chamber's members; neighbours' names
//   Committee_Roster tab                      -> committee seats and chairs
//   district file (detail/<chamber>/<ddd>)    -> neighbourhood map, places, towns, ZIPs, the district's census rows
//   chamber file (<chamber>.json)             -> statewide figures, measure labels, the state map
//   state words (states/<st>_legislator_page) -> chamber and locality words
//
// The same rules as the offline preview it replaces (tools/legislators/va_preview.py). Pure and dependency-free so the
// bare-node golden (data/__tests__/legislator_assemble.regression.mjs) runs the real code.

export const STATS_HEADER = ["Member ID", "Data As Of (UTC)", "Stats 1"];

export interface MemberStats {
  id: string; first_session: string | null; carry: unknown[]; votes: unknown[]; work: Record<string, unknown>;
  ties: Record<string, unknown>; bills: unknown[];
  /** Words the job derives from what it read (PA: span, data_start, votes_source), laid over the state's words so a
   *  new session rolls them over with no edit. Only words the state already declares are replaced. */
  words?: Record<string, unknown>;
  /** The sessions whose floor votes were read, and the fewest contested votes a member needs to be compared. An empty
   *  list = no session's votes could be read, which the page must not show as "too few votes". Absent = an older row. */
  vote_rule?: { sessions: string[]; min: number };
}
export type StatsLoad = { status: "ok"; stats: MemberStats; asOf: string } | { status: "none"; why: string } | { status: "error"; why: string };

/** The member's Member_Stats row out of a gviz grid (header first). gviz answers a missing tab with ANOTHER tab's
 *  rows (config.ts), so the header is checked before any row is read; a row whose JSON does not parse is an error. */
export function parseMemberStats(grid: string[][], id: string): StatsLoad {
  const rows = grid.filter((r) => r.some((c) => c.trim() !== ""));
  if (!rows.length) return { status: "none", why: "Member_Stats is empty" };
  const head = rows[0].slice(0, STATS_HEADER.length).map((c) => c.trim());
  if (head.join("|") !== STATS_HEADER.join("|")) return { status: "none", why: "no Member_Stats tab" };
  const row = rows.slice(1).find((r) => (r[0] ?? "").trim() === id);
  if (!row) return { status: "none", why: `no Member_Stats row for ${id}` };
  try {
    const stats = JSON.parse(row.slice(2).join("")) as MemberStats;
    if (!stats || stats.id !== id || !Array.isArray(stats.carry) || !Array.isArray(stats.bills)) {
      return { status: "error", why: `Member_Stats row for ${id} is not a member record` };
    }
    return { status: "ok", stats, asOf: (row[1] ?? "").trim() };
  } catch (e) {
    return { status: "error", why: `Member_Stats row for ${id} does not parse (${(e as Error).message})` };
  }
}

export interface PageMember {
  id: string; otherIds: string[]; name: string; chamber: string; district: string; party: string; serving: boolean;
  /** legislators_rules.Legislator: null = the tab does not carry it yet; "" = the state publishes none / not on record */
  email?: string | null; chamberSince?: string | null; offices?: { kind: string; address: string; phone: string }[];
}
export interface PageSeatCommittee { key: string; chamber?: string; seats: { memberId: string; role: string }[] }
interface Block { count: number; moe: number; of: number }
export interface PageDetail {
  keys: string[];
  neighbors: { d: string }[];
  district: Record<string, unknown> & { people: number; median_income: { value: number | null; moe: number };
    places: unknown; local: unknown; senate_overlap: unknown };
}
export interface PageChamber {
  measures: { k: string; label: string; of: string }[];
  statewide: { median_income: { value: number | null; moe: number }; m: Record<string, [number, number]> };
  map: { w: number; h: number; paths: Record<string, string> };
}

const pad3 = (d: string) => (/^\d+$/.test(d.trim()) ? d.trim().padStart(3, "0") : d.trim());
const r4 = (x: number) => Math.round(x * 1e4) / 1e4;
const r2 = (x: number) => Math.round(x * 100) / 100;

/** The approved page's data: DATA, BILLS, DETAIL, LINKS, PA_MEDIAN_INCOME (the state's median), text, words. */
export function assemblePage(x: {
  me: PageMember; stats: MemberStats; members: PageMember[]; committees: Iterable<PageSeatCommittee>;
  detail: PageDetail; chamber: PageChamber; prefix: Record<string, string>;
  text: Record<string, string>; words: Record<string, string>;
}): Record<string, unknown> {
  const { me, stats, detail, chamber } = x;
  const body = Object.keys(x.prefix).find((k) => x.prefix[k] === me.chamber);
  if (!body) throw new Error(`no bill prefix for chamber ${me.chamber}`);
  const dnum = pad3(me.district);
  const measures = new Map(chamber.measures.map((m) => [m.k, m]));
  const facts = detail.keys.map((k) => {
    const blk = detail.district[k] as Block | undefined;
    const m = measures.get(k), sw = chamber.statewide.m[k];
    if (!blk || !m || !sw) throw new Error(`measure ${k}: missing from the district or chamber file`);
    const share = blk.of ? blk.count / blk.of : null;
    const st = sw[1] ? sw[0] / sw[1] : null;
    return { k, label: m.label, of: m.of, count: blk.count, share: share == null ? null : r4(share), moe: blk.moe,
             state: st ? r4(st) : null, ratio: st && share ? r2(share / st) : null };
  });
  // biggest differences from the state first (stable: equal gaps keep the file's order)
  facts.sort((a, b) => (b.ratio ? Math.abs(Math.log(b.ratio)) : 0) - (a.ratio ? Math.abs(Math.log(a.ratio)) : 0));
  const mine = new Set([me.id, ...me.otherIds]);
  const seats = new Set<string>(), chairs = new Set<string>();
  for (const c of x.committees) for (const s of c.seats) if (mine.has(s.memberId)) {
    seats.add(c.key);
    if (s.role === "Chair") chairs.add(c.key);
  }
  const serving = x.members.filter((m) => m.serving);
  const other = Object.fromEntries(serving.filter((m) => m.chamber !== me.chamber)
    .map((m) => [pad3(m.district), { name: m.name, party: m.party, id: m.id }]));
  const same = new Map(serving.filter((m) => m.chamber === me.chamber).map((m) => [pad3(m.district), m.name]));
  const names = Object.fromEntries(detail.neighbors.map((n) => n.d).filter((d) => same.has(d)).map((d) => [d, same.get(d)]));
  const first = stats.first_session;
  const data = {
    member: { name: me.name, party: me.party, ...contact(me) }, body, district: dnum, first_session_in_data: first,
    seats: [...seats].sort(), chairs: [...chairs].sort(), facts,
    places: detail.district.places, local: detail.district.local, senate_overlap: detail.district.senate_overlap,
    senators: other, people: detail.district.people, median_income: detail.district.median_income,
    map: { state: chamber.map.paths, dims: { w: chamber.map.w, h: chamber.map.h } },
    carry: stats.carry, focus: [], work: stats.work, memos: [], votes: stats.votes, vote_rule: stats.vote_rule ?? null, names,
    v5: { legislator: stats.ties, first_session: { [dnum]: first ? first.slice(0, 4) : null } },
  };
  return { DATA: data, BILLS: stats.bills, DETAIL: detail, LINKS: {}, PA_MEDIAN_INCOME: chamber.statewide.median_income,
           text: x.text, words: jobWords(x.words, stats.words) };
}

/** The committees note. It is also the sentence shown in place of the list when the member holds no seat, so then it says
 *  which kind of "none" it is: the state has named nobody, the member's chamber is not in the lists yet, or they hold none. */
export function seatsNote(me: PageMember, committees: PageSeatCommittee[], note: string, between?: string): string {
  if (between) return between;
  const mine = new Set([me.id, ...me.otherIds]);
  if (committees.some((c) => c.seats.some((s) => mine.has(s.memberId)))) return note;
  return committees.some((c) => c.chamber === me.chamber) ? "The current committee lists name no committee for this member."
    : `The current committee lists have no ${me.chamber} committees yet.`;
}

/** The member's capitol office and contact lines (owner 2026-12-20: "drop the district office info but make sure to
 *  really fill out the capital office info phone number email and actual office number ... if you cant find a email
 *  ... just say that"). Read as published (the address carries the room; never split out of the text). `email` and
 *  `since` keep null apart from "" (not published / not on record) so the page never says "none" for a column that
 *  was simply not written yet. */
export function contact(me: PageMember): { since: string | null; email: string | null; capitol: { address: string; phone: string } | null } {
  const cap = (me.offices ?? []).find((o) => o.kind === "capitol");
  return {
    since: me.chamberSince === undefined ? null : me.chamberSince,
    email: me.email === undefined ? null : me.email,
    capitol: cap ? { address: cap.address, phone: cap.phone } : null,
  };
}

/** The state's words with the job's derived words laid over them: only a key the state declares, only a string. */
export function jobWords(words: Record<string, string>, over: Record<string, unknown> | undefined): Record<string, string> {
  if (!over || typeof over !== "object") return words;
  const out = { ...words };
  for (const [k, v] of Object.entries(over)) {
    if (typeof v === "string" && Object.prototype.hasOwnProperty.call(words, k)) out[k] = v;
  }
  return out;
}
