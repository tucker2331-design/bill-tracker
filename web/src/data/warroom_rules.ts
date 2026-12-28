// War Room rules, kept free of runtime imports so a bare-node golden can run the REAL code
// (web/tools/ts2mjs.mjs; test: web/src/data/__tests__/warroom.regression.mjs).
//
// 1. The served calls (tools/calibration/serve_calls.py -> the private `War_Room_Calls` tab, one row per bill).
// 2. The four list groups and the order inside each (owner brief, 2026-10-29).
// Nothing here writes a sentence per case (P25): every string the page shows is a fixed template over these fields.

export type Call = "yes" | "no" | "cant_call";

export interface MemberCall {
  who: string;
  party: string;
  p: number;                                  // the model's chance of a yes, 0..1
  call: Call;                                 // yes / no only when |p - .5| >= .31 (pre-registered); else cant_call
  actual: "yes" | "no" | "";                  // the recorded ballot (replay); "" when the vote has not happened
  ev: Record<string, [number, number]>;       // k-of-n inputs measured BEFORE the vote (mpat, mroom, sim, msubj)
}

export interface BillCalls {
  bill: string; session: string; room: string; voteDate: string;
  ballots: number; yesNeeded: number; calledYes: number; calledNo: number; cantCall: number; actualYes: number;
  members: MemberCall[];
}

export interface CallsSummary {
  mode: string; testYear: number; testLabel: string; callEdge: number;
  ballots: number; called: number; calledRight: number; cantCall: number; bills: number; generatedUtc: string;
}

export type CallsLoad =
  | { status: "ok"; byBill: Map<string, BillCalls>; summary: CallsSummary | null }
  | { status: "unavailable"; reason: "no_tab" | "bad_header" | "empty" };

export const CALLS_HEADER = ["Bill", "Session", "Room", "VoteDate", "Ballots", "YesNeeded", "CalledYes", "CalledNo",
  "CantCall", "ActualYes", "Members (JSON)"] as const;
const SUMMARY_COL = 12;                       // M1, clear of the data columns (serve_calls.SUMMARY_CELL)

const int = (s: string | undefined) => { const v = (s || "").trim(); const n = Number(v);
  return /^\d+$/.test(v) && Number.isSafeInteger(n) ? n : -1; };
const CALLS = new Set<Call>(["yes", "no", "cant_call"]);

function members(raw: string | undefined): MemberCall[] | null {
  try {
    const v = JSON.parse(raw || "");
    if (!Array.isArray(v)) return null;
    const seen = new Set<string>();
    const out: MemberCall[] = [];
    for (const m of v) {
      if (!m || typeof m.who !== "string" || !m.who.trim() || seen.has(m.who.trim())
        || !CALLS.has(m.call) || typeof m.p !== "number" || !Number.isFinite(m.p) || m.p < 0 || m.p > 1
        || !["yes", "no", ""].includes(m.actual ?? "")) return null;
      const ev = m.ev ?? {};
      if (typeof ev !== "object" || Array.isArray(ev) || ev === null
        || !Object.values(ev).every(pair => Array.isArray(pair) && pair.length === 2
          && pair.every(n => Number.isSafeInteger(n) && n >= 0) && pair[0] <= pair[1])) return null;
      seen.add(m.who.trim());
      out.push({ who: m.who.trim(), party: String(m.party || ""), p: m.p, call: m.call as Call,
        actual: m.actual ?? "", ev });
    }
    return out;
  } catch {
    return null;                              // an unreadable row is counted by the caller, never shown as calls
  }
}

function summary(cell: string | undefined): CallsSummary | null {
  try {
    const s = JSON.parse(cell || "");
    if (!s || typeof s.called !== "number") return null;
    return { mode: String(s.mode || ""), testYear: Number(s.test_year), testLabel: String(s.test_label || s.test_year), callEdge: Number(s.call_edge),
      ballots: s.ballots, called: s.called, calledRight: s.called_right, cantCall: s.cant_call, bills: s.bills,
      generatedUtc: String(s.generated_utc || "") };
  } catch {
    return null;
  }
}

/** How the calls did in the last whole session, in words, and what that test was. One template for both places that say it. */
export const testWords = (s: CallsSummary): string =>
  `Tested on ${s.testLabel}, the evening before each vote: calls were right ${s.calledRight.toLocaleString()} of ${s.called.toLocaleString()}; `
  + `${s.cantCall.toLocaleString()} of ${s.ballots.toLocaleString()} votes were can't call. Calls made further ahead are right less often.`;

/** Parse the whole tab. The header is CONFIRMED, cell for cell (gviz serves the first sheet for a missing tab). */
export function parseCallsGrid(rows: string[][]): CallsLoad {
  const head = rows[0];
  if (!head) return { status: "unavailable", reason: "empty" };
  if (!CALLS_HEADER.every((h, i) => (head[i] || "").trim() === h)) return { status: "unavailable", reason: "bad_header" };
  const byBill = new Map<string, BillCalls>();
  let unreadable = 0;
  const duplicateKeys = new Set<string>();
  const seenKeys = new Set<string>();
  for (const r of rows.slice(1)) {
    const bill = (r[0] || "").trim();
    if (!bill) continue;                      // empty Sheets padding below the data, not a row
    const key = `${(r[1] || "").trim()}|${bill}`;
    if (seenKeys.has(key)) { duplicateKeys.add(key); unreadable++; continue; }
    seenKeys.add(key);
    const m = members(r[10]);
    if (!m) { unreadable++; continue; }       // counted and reported below
    const counts = r.slice(4, 10).map(int);
    const [ballots, yesNeeded, calledYes, calledNo, cantCall, actualYes] = counts;
    if (!r[1]?.trim() || counts.length !== 6 || counts.some(n => n < 0) || ballots !== m.length
      || yesNeeded < 1 || yesNeeded > ballots || calledYes !== m.filter(x => x.call === "yes").length
      || calledNo !== m.filter(x => x.call === "no").length || cantCall !== m.filter(x => x.call === "cant_call").length
      || actualYes !== m.filter(x => x.actual === "yes").length) { unreadable++; continue; }
    byBill.set(key, {
      bill, session: (r[1] || "").trim(), room: (r[2] || "").trim(), voteDate: (r[3] || "").trim(),
      ballots: int(r[4]), yesNeeded: int(r[5]), calledYes: int(r[6]), calledNo: int(r[7]), cantCall: int(r[8]),
      actualYes: int(r[9]), members: m,
    });
  }
  for (const key of duplicateKeys) byBill.delete(key);
  if (unreadable) console.warn(`War_Room_Calls: ${unreadable} row(s) unreadable — those bills show "can't call".`);
  return { status: "ok", byBill, summary: summary(head[SUMMARY_COL]) };
}

/** The list's reading of a tab too big to load whole: columns A to J and the summary, no members. The same count checks. */
export const COUNTS_QUERY = "select A,B,C,D,E,F,G,H,I,J,M";
export const billQuery = (bill: string) => `select * where A = '${bill.replace(/[^A-Z0-9]/g, "")}'`;
export function parseCountsGrid(rows: string[][]): CallsLoad {
  const head = rows[0];
  if (!head) return { status: "unavailable", reason: "empty" };
  if (!CALLS_HEADER.slice(0, 10).every((h, i) => (head[i] || "").trim() === h)) return { status: "unavailable", reason: "bad_header" };
  const byBill = new Map<string, BillCalls>();
  let unreadable = 0;
  for (const r of rows.slice(1)) {
    const bill = (r[0] || "").trim(), session = (r[1] || "").trim();
    if (!bill) continue;                      // empty Sheets padding below the data, not a row
    const [ballots, yesNeeded, calledYes, calledNo, cantCall, actualYes] = r.slice(4, 10).map(int);
    const key = `${session}|${bill}`;
    if (!session || byBill.has(key) || [ballots, yesNeeded, calledYes, calledNo, cantCall, actualYes].some((n) => !(n >= 0))
      || yesNeeded < 1 || yesNeeded > ballots || calledYes + calledNo + cantCall !== ballots) { unreadable++; continue; }
    byBill.set(key, { bill, session, room: (r[2] || "").trim(), voteDate: (r[3] || "").trim(), ballots, yesNeeded, calledYes, calledNo, cantCall, actualYes, members: [] });
  }
  if (unreadable) console.warn(`War_Room_Calls: ${unreadable} row(s) unreadable — those bills show "can't call".`);
  return { status: "ok", byBill, summary: summary(head[10]) };
}

/** The calls for one of the app's bills. The tab keys sessions by their first year ("2026"); the app uses the source's
 *  code: LIS's "20261", Pennsylvania's "2027_0". Only the REGULAR session maps; a special one never borrows its calls. */
export function callsFor(byBill: Map<string, BillCalls>, bill: string, sessionCode: string): BillCalls | null {
  const m = /^(\d{4})(?:1|_0)$/.exec(sessionCode);
  return m ? byBill.get(`${m[1]}|${bill}`) ?? null : null;
}

// ── the list ─────────────────────────────────────────────────────────────────────────────────────────────────────
export type WrGroup = "next7" | "later" | "none" | "decided";
export const WR_GROUPS: { id: WrGroup; label: string }[] = [
  { id: "next7", label: "Heard in the next 7 days" },
  { id: "later", label: "Scheduled later" },
  { id: "none", label: "Nothing scheduled" },
  { id: "decided", label: "Decided" },
];

const DECIDED = new Set(["signed", "vetoed", "dead", "carried_over", "adopted"]);   // adopted = a resolution's end (PA; Codex #258)

/** "YYYY-MM-DD" from an ISO or M/D/YYYY date; "" when unreadable (then the bill counts as nothing scheduled). */
export function dateKeyOf(raw: string | undefined): string {
  const s = (raw || "").trim();
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s);
  if (m) return `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}`;
  m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(s);
  return m ? `${m[3]}-${m[1].padStart(2, "0")}-${m[2].padStart(2, "0")}` : "";
}

const plusDays = (key: string, n: number) => {
  const [y, mo, d] = key.split("-").map(Number);
  const t = new Date(Date.UTC(y, mo - 1, d + n));
  return `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, "0")}-${String(t.getUTCDate()).padStart(2, "0")}`;
};

/** Decided bills are decided whatever the calendar says; otherwise the next hearing date sorts the bill. */
export function groupOf(outcome: string, nextDate: string, today: string): WrGroup {
  if (DECIDED.has(outcome)) return "decided";
  const k = dateKeyOf(nextDate);
  if (!k || k < today) return "none";
  return k <= plusDays(today, 7) ? "next7" : "later";
}

export interface WrItem { bill: string; calls: BillCalls | null }

const byNumber = (a: WrItem, b: WrItem) => a.bill.localeCompare(b.bill, undefined, { numeric: true });

/** Inside a group with a next room: least likely to pass first — most called-yes still NEEDED, then most called
 *  no, then most can't call. A bill that already has enough called yes needs 0 and so falls to the bottom. Bills
 *  with no member data cannot be ranked and follow, in bill-number order. Groups with no next room keep bill-number
 *  order. A structural ordering of counts, never a judgement (P27). */
export function sortGroup(items: WrItem[], group: WrGroup): WrItem[] {
  if (group === "none" || group === "decided") return [...items].sort(byNumber);
  const need = (c: BillCalls) => Math.max(0, c.yesNeeded - c.calledYes);
  return [...items].sort((a, b) => {
    if (!a.calls || !b.calls) return a.calls ? -1 : b.calls ? 1 : byNumber(a, b);
    return need(b.calls) - need(a.calls) || b.calls.calledNo - a.calls.calledNo
      || b.calls.cantCall - a.calls.cantCall || byNumber(a, b);
  });
}

// ── the lanes (owner-approved 2026-12-21: House and Senate lanes, "Hearing set" then "No hearing yet") ─────────────
export type Lane = "House" | "Senate";
export interface LaneBill { bill: string; chamber: string; outcome: string; next: string; calls: BillCalls | null }
export interface Lanes { House: { set: WrItem[]; none: WrItem[] }; Senate: { set: WrItem[]; none: WrItem[] }; decided: WrItem[]; other: WrItem[] }

/** Each live bill in the lane of the chamber it is in NOW (where its next hearing is). Hearing set = a next hearing on
 *  or after today, earliest first; the same day keeps the room order (least likely to pass first, sortGroup). No
 *  hearing yet and Decided keep bill-number order. A bill whose chamber is neither is listed under `other`, never
 *  dropped (the view shows it). */
export function laneBills(bills: LaneBill[], today: string): Lanes {
  const out: Lanes = { House: { set: [], none: [] }, Senate: { set: [], none: [] }, decided: [], other: [] };
  const dayOf = new Map<string, string>();
  for (const b of bills) {
    const it: WrItem = { bill: b.bill, calls: b.calls };
    if (DECIDED.has(b.outcome)) { out.decided.push(it); continue; }
    const lane = b.chamber === "House" || b.chamber === "Senate" ? out[b.chamber] : null;
    if (!lane) { out.other.push(it); continue; }
    const k = dateKeyOf(b.next);
    if (k && k >= today) { lane.set.push(it); dayOf.set(b.bill, k); } else lane.none.push(it);
  }
  for (const l of [out.House, out.Senate]) {
    const days = [...new Set(l.set.map((x) => dayOf.get(x.bill)!))].sort();
    l.set = days.flatMap((d) => sortGroup(l.set.filter((x) => dayOf.get(x.bill) === d), "next7"));
    l.none.sort(byNumber);
  }
  out.decided.sort(byNumber); out.other.sort(byNumber);
  return out;
}

/** One day of the week strip from the (already filtered) meetings: bills heard (each once), meetings that list a bill. */
export function dayCount(meetings: { bills: { bill: string }[] }[]): { bills: string[]; meetings: number } {
  const seen = new Set<string>();
  let n = 0;
  for (const m of meetings) { if (m.bills.length) n++; for (const b of m.bills) seen.add(b.bill); }
  return { bills: [...seen], meetings: n };
}

// A clicked day as a timeline (owner 2026-12-21, demo approved with option B): the meetings that list bills, morning
// first, grouped by their hour. A meeting whose relative time could not be resolved sits at the TOP (its slot is
// unknown, never a guessed one: agenda.ts §7.2); same-hour meetings of one chamber stack in the same slot. A meeting
// with no chamber (a joint one) is kept, across both columns. Meetings with no bills are left out, as dayCount does,
// so the strip's "M meetings" is the number of meetings the timeline shows.
export interface SlotMeeting { committee: string; chamber: string | null; time: string; minutes: number; unresolved: boolean; bills: { bill: string }[] }
export interface DaySlot<M extends SlotMeeting> { time: string; House: M[]; Senate: M[]; both: M[] }
export function daySlots<M extends SlotMeeting>(meetings: M[]): DaySlot<M>[] {
  const withBills = meetings.filter((m) => m.bills.length);
  const order = [...withBills].sort((a, b) => (a.unresolved === b.unresolved ? 0 : a.unresolved ? -1 : 1)
    || a.minutes - b.minutes || a.committee.localeCompare(b.committee));
  const out: DaySlot<M>[] = [];
  for (const m of order) {
    let s = out[out.length - 1];
    if (!s || s.time !== m.time) { s = { time: m.time, House: [], Senate: [], both: [] }; out.push(s); }
    (m.chamber === "House" ? s.House : m.chamber === "Senate" ? s.Senate : s.both).push(m);
  }
  return out;
}
