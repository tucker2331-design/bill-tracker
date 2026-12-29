import type { Bill, Chamber } from "./types";
import { originChamber } from "../states";
import type { Scope } from "../state/tracking";
import { dateSort } from "./dates";
import { happenedOnItsDate } from "./bill_rules";

// Structural derivations for the views — all from the fields bill_tracker already emits, no guessing.

/** The site-wide view filter: the Tracking/All switch, then a page's own position filter (the War Room's). Every page that
 *  lists bills or meetings asks this one rule (owner 2026-12-21: "our sliders should apply like everywhere else"). `inStance`
 *  says whether a bill's team position is the one asked for; with a sub-filter set, a bill with no position is not in view. */
export interface ViewFilter { scope: Scope; starred: ReadonlySet<string>; stance: string; inStance: (bill: string, stance: string) => boolean }
export function inView(bill: string, f: ViewFilter): boolean {
  return (f.scope === "full" || f.starred.has(bill)) && (f.stance === "all" || f.inStance(bill, f.stance));
}
/** True when the filter narrows anything (All with no sub-filter shows everything). */
export const filterActive = (f: Pick<ViewFilter, "scope" | "stance">) => f.scope !== "full" || f.stance !== "all";

// Is the outcome terminal? (governor acted / died) → "decided"; else the org can still act.
export function isDecided(b: Bill): boolean {
  return b.outcome === "signed" || b.outcome === "vetoed" || b.outcome === "dead" || b.outcome === "carried_over"
    || b.outcome === "adopted";
}

// The crossover-lane pipeline stage. Position = progress; the divider is crossover. The two FLOOR stages
// (origin-chamber floor before crossover, second-chamber floor after) are now first-class — the bill
// backend emits floorHouse/floorSenate structurally (LIS's controlled "passed/defeated by House/Senate"
// vocabulary), so a bill that reached a chamber's FLOOR is distinct from one still in that chamber's
// committee, and a floor DEFEAT strands its ✕ at Floor rather than Committee.
export type Stage = "prefiled" | "committee1" | "floor1" | "committee2" | "floor2" | "governor" | "died";

export interface StageCell { stage: Stage; side: Chamber; crossed: boolean; decided: boolean; }

// The FURTHEST pipeline stage a bill structurally reached (shared by deriveStage for live bills and
// lastReached for died bills — same progression, so a died bill's ✕ lands at the right spot). Origin is
// the bill's own chamber (HB→House, SB→Senate); the per-chamber floor events map onto origin-vs-second.
// A floor event of EITHER kind (passed OR defeated) means the bill reached that floor — a defeat is a
// floor death, so its ✕ belongs at Floor, not Committee. Checked furthest→nearest.
export function furthestStage(b: Bill): Stage {
  const origin: Chamber = originChamber(b.bill) ?? "House";
  const floorOrigin = origin === "House" ? b.floorHouse : b.floorSenate;
  const floorSecond = origin === "House" ? b.floorSenate : b.floorHouse;
  if (floorSecond) return "floor2";                // reached the SECOND chamber's floor (passed or defeated there)
  if (b.crossedOver) return "committee2";          // reached a committee in the opposite chamber
  if (floorOrigin) return "floor1";                // reached the ORIGIN chamber's floor (passed or defeated there)
  if (b.lastCommittee) return "committee1";        // still in the origin chamber's committee
  return "prefiled";
}

// The LANE a stage's cell lives in — derived from the stage + the bill's ORIGIN, never from the
// ever-moving b.chamber (Qodo #191): a bill that crossed and then came BACK (conference) has
// chamber=origin but stage=committee2, which would key an impossible cell like `committee2|House`
// for an HB (committee2 IS the second chamber's committee). Lane semantics: where the stage lives.
export function stageSide(b: Bill, stage: Stage): Chamber {
  const origin: Chamber = originChamber(b.bill) ?? "House";
  return stage === "committee2" || stage === "floor2"
    ? (origin === "House" ? "Senate" : "House")
    : origin;
}

export function deriveStage(b: Bill): StageCell {
  const crossed = b.crossedOver;
  const decided = isDecided(b);
  let stage: Stage;
  if (b.outcome === "dead" || b.outcome === "carried_over") {
    stage = "died";
  } else if (b.outcome === "signed" || b.outcome === "vetoed" || b.outcome === "awaiting_governor") {
    stage = "governor";
  } else {
    stage = furthestStage(b);
  }
  // Pipeline stages take the lane the STAGE lives in (coherent cells, Qodo #191); terminal stages
  // keep the bill's current chamber (they have no lane cell to collide with).
  const side = stage === "governor" || stage === "died" ? b.chamber : stageSide(b, stage);
  return { stage, side, crossed, decided };
}

export const STAGE_LABEL: Record<Stage, string> = {
  prefiled: "Prefiled",
  committee1: "In Committee",
  floor1: "Floor",
  committee2: "In Committee (2nd)",
  floor2: "Floor (2nd)",
  governor: "To Governor",
  died: "Died",
};

// Left→right pipeline order, with the crossover divider sitting between floor1 and committee2.
export const STAGE_ORDER: Stage[] = ["prefiled", "committee1", "floor1", "committee2", "floor2", "governor"];

export interface OutcomeTally { signed: number; vetoed: number; awaiting_governor: number; dead: number; carried_over: number; in_progress: number; adopted: number; }

export function tallyOutcomes(bills: Bill[]): OutcomeTally {
  const t: OutcomeTally = { signed: 0, vetoed: 0, awaiting_governor: 0, dead: 0, carried_over: 0, in_progress: 0, adopted: 0 };
  for (const b of bills) t[b.outcome]++;
  return t;
}

// Flatten every bill's history into a dated feed (newest first) for the "what's new" lens.
export interface FeedItem { bill: string; title: string; action: string; date: string; sortKey: number; idx: number; n: number; }

export function buildFeed(bills: Bill[]): FeedItem[] {
  const items: FeedItem[] = [];
  for (const b of bills) {
    b.history.forEach((h, idx) => {
      if (!happenedOnItsDate(h)) return;   // idx and n still count every row: Action_Where lines up with the full history
      items.push({ bill: b.bill, title: b.title, action: h.action, date: h.date, sortKey: dateSort(h.date), idx, n: b.history.length });
    });
  }
  items.sort((a, b) => b.sortKey - a.sortKey);
  return items;
}
