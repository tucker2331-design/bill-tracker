// The served War Room member calls, read ONLY through the signed-in Worker (/api/sheet) from the private
// `War_Room_Calls` tab. Rules (parsing, groups, order) live in warroom_rules.ts so they are golden-tested.
// An "unavailable" answer is never cached (a missing tab or a transient error must not stick for the session,
// the #240 lesson); every bill then says its forecast could not be loaded, in red (memberList).
import { sheetUrl } from "../config";
import { readSheet } from "./sheet_read";
import { parseCsv } from "./gviz";
import { STATE } from "../states";
import { parseCallsGrid, parseCountsGrid, billQuery, COUNTS_QUERY, type CallsLoad } from "./warroom_rules";

export * from "./warroom_rules";

const TAB = "War_Room_Calls";
const PER_BILL = STATE.memberCalls.readPerBill;
// Cached per EPOCH (state/live.ts: a new worker cycle, or back after being away), so an open page re-reads
// this tab when it may have moved instead of keeping the first read for the page's life (owner 2026-12-16).
// A re-read that fails keeps the last good read on screen -- and the page says it is an earlier read (listsAge).
let cached: { epoch: number; p: Promise<CallsLoad> } | null = null;
let lastOk: (CallsLoad & { status: "ok" }) | null = null;

export function loadCalls(epoch = 0): Promise<CallsLoad> {
  if (cached && cached.epoch === epoch) return cached.p;
  const p: Promise<CallsLoad> = readSheet(sheetUrl(TAB, { headers: "1", ...(PER_BILL ? { tq: COUNTS_QUERY } : {}) }))   // headers said, not guessed: Google may fold rows into the header
    .then((res) => (res.ok ? (PER_BILL ? parseCountsGrid : parseCallsGrid)(parseCsv(res.text)) : { status: "unavailable", reason: "no_tab" } as CallsLoad))
    .catch((e) => {
      console.warn("War Room calls: read failed", e);
      return { status: "unavailable", reason: "no_tab" } as CallsLoad;
    })
    .then((r) => {
      if (r.status === "ok") { lastOk = r; return r; }
      if (cached?.p === p) cached = null;          // never cache an "unavailable" answer (the #240 lesson)
      if (lastOk) { console.warn("War Room calls: re-read unavailable; keeping the last good read"); return { ...lastOk, kept: true }; }
      return r;
    });
  cached = { epoch, p };
  return p;
}

// One bill's own row, for a state whose tab is too big to read whole. Cached per epoch like the list; a failed read is
// never cached.
const rows = new Map<string, { epoch: number; p: Promise<CallsLoad> }>();
const lastRow = new Map<string, CallsLoad & { status: "ok" }>();
export function loadBillCalls(bill: string, epoch = 0): Promise<CallsLoad> {
  if (!PER_BILL) return loadCalls(epoch);
  const had = rows.get(bill);
  if (had && had.epoch === epoch) return had.p;
  const p: Promise<CallsLoad> = readSheet(sheetUrl(TAB, { headers: "1", tq: billQuery(bill) }))
    .then((res) => (res.ok ? parseCallsGrid(parseCsv(res.text)) : { status: "unavailable", reason: "no_tab" } as CallsLoad))
    .catch((e) => { console.warn("War Room calls: read failed", e); return { status: "unavailable", reason: "no_tab" } as CallsLoad; })
    .then((r) => {
      if (r.status === "ok") { lastRow.set(bill, r); return r; }
      if (rows.get(bill)?.p === p) rows.delete(bill);
      const had = lastRow.get(bill);
      return had ? { ...had, kept: true } : r; // a blip keeps the last good read on screen, and the page says so
    });
  rows.set(bill, { epoch, p });
  return p;
}
