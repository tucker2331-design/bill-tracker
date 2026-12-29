// The outcome chip's words, kept free of React so the CI goldens can run the real code (web/tools/ts2mjs.mjs).
import type { Bill, Outcome } from "./types";

export const OUTCOME_LABEL: Record<Outcome, string> = {
  signed: "Signed", vetoed: "Vetoed", awaiting_governor: "To Governor",
  dead: "Dead", carried_over: "Carried over", in_progress: "In progress", adopted: "Adopted",
};

/** The state's own name for a chamber (California: "Assembly"); the caller passes `chamberLabel`. */
export type ChamberName = (c: "House" | "Senate") => string;

export type LabelledBill = Pick<Bill, "outcome" | "floorHouse" | "floorSenate"> & { carriedFailed?: boolean };

/**
 * How far has a bill actually got? "In progress" covers everything from "filed yesterday" to "passed both
 * chambers and waiting on enrollment", which is the complaint: a volunteer reads it as "nothing has
 * happened" and misses that the bill is one step from law.
 *
 * STRUCTURAL, not text (Standard #3): `floorHouse`/`floorSenate` are validated enums the worker writes from
 * LIS's own floor columns — this is set logic on two fields, never a scan of the status prose. Only
 * `in_progress` is refined; a bill that is Signed or Dead has a terminal answer already, and appending
 * "passed the House" to it would be noise.
 */
export function progressLabel(bill: LabelledBill, chamber: ChamberName = (c) => c): string {
  // Option D (owner 2026-12-19): LIS flags the bill carried over AND failed. It counts as dead; the chip says why,
  // so a volunteer doesn't read last session's number as a live bill.
  if (bill.outcome === "dead" && bill.carriedFailed) return "Dead · carried over from last session";
  if (bill.outcome !== "in_progress") return OUTCOME_LABEL[bill.outcome];
  const h = bill.floorHouse === "passed";
  const s = bill.floorSenate === "passed";
  if (h && s) return "Passed both chambers";
  if (h) return `Passed the ${chamber("House")}`;
  if (s) return `Passed the ${chamber("Senate")}`;
  return OUTCOME_LABEL.in_progress;
}


/**
 * A list card's first line has room for a short state only (owner 2026-12-21: "Dead · carried over from last session"
 * squeezed "HB 9 ·" and the patron onto separate lines). The card shows the outcome word on the right and moves the
 * reason to the front of its grey status line, so no words are lost. Decided on the two fields, not on the label text.
 */
export function cardState(bill: LabelledBill, chamber?: ChamberName): { chip: string; note: string } {
  if (bill.outcome === "dead" && bill.carriedFailed) return { chip: OUTCOME_LABEL.dead, note: "Carried over from last session" };
  return { chip: progressLabel(bill, chamber), note: "" };
}
