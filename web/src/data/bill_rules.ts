// Rules about a bill's row, kept free of runtime imports so a bare-node test runs the real code
// (web/tools/ts2mjs.mjs; test: data/__tests__/bill_rules.regression.mjs).
import type { HistoryRow, Meeting } from "./types";

/** The bill's next meeting on or after today. The list is written once a day or so, so its first entry can be a meeting
 *  that is already over; `keyOf` turns a source date into YYYY-MM-DD ("" when unreadable, which is never "next"). */
export function nextUpcoming(upcoming: readonly Meeting[], today: string, keyOf: (raw: string) => string): Meeting | null {
  let best: Meeting | null = null, bestKey = "";
  for (const m of upcoming) {
    const k = keyOf(m.date);
    if (k && k >= today && (!best || k < bestKey)) { best = m; bestKey = k; }
  }
  return best;
}

/** Did this happen on its date? A row the state filed later (Pennsylvania's journal page notes, marked by its job) carries
 *  its filing date: it stays in the bill's own history and is not that day's news. */
export const happenedOnItsDate = (h: HistoryRow): boolean => h.filed_later !== true;

/** A stored list or record: read it, or say it was there and could not be read, so a page never calls that "none". */
export function readCell<T>(raw: string | undefined, empty: T, ok: (v: unknown) => boolean): { value: T; bad: boolean } {
  if (!(raw || "").trim()) return { value: empty, bad: false };
  try {
    const v: unknown = JSON.parse(raw!);
    return ok(v) ? { value: v as T, bad: false } : { value: empty, bad: true };
  } catch { return { value: empty, bad: true }; }
}
export const isObject = (v: unknown): boolean => typeof v === "object" && v !== null && !Array.isArray(v);
