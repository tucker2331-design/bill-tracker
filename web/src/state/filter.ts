// The site-wide view filter as a hook: the Tracking/All switch, the position sub-filter and the team's positions,
// combined by data/derive.inView. Today, its meetings strip, Calendar, Search and the War Room all read this one
// filter, so no page can apply half of it (owner 2026-12-21: the switch "doesnt actually change the info shown but
// in a few cases").
import { useMemo } from "react";
import type { Meeting } from "../data/agenda";
import { filterActive, inView, type ViewFilter } from "../data/derive";
import { FILTER_LABEL, matchesPosition, usePositions, type PositionFilter, type PositionsStatus } from "./positions";
import { useScope, useStarred } from "./tracking";

export interface BillFilter extends ViewFilter {
  stance: PositionFilter;
  active: boolean;
  keep: (bill: string) => boolean;
  /** with a sub-filter set, the positions must be READY; anything else is shown as a state, never as "no bills" */
  positions: PositionsStatus;
}

/** `chosen`: a page's own position filter (the War Room's); every other page passes none. */
export function useBillFilter(sessionCode: string, chosen: PositionFilter = "all"): BillFilter {
  const [scope] = useScope();
  const starred = useStarred();
  const pos = usePositions(sessionCode);
  // a position filter needs the positions: until they can be read it reads as Any (the switch says why), never as
  // "your team has no such bills"
  const stance = pos.status === "ready" ? chosen : "all";
  return useMemo(() => {
    const f = { scope, starred, stance, inStance: (b: string, s: string) => matchesPosition(pos.byBill.get(b), s) };
    return { ...f, active: filterActive(f), keep: (b: string) => inView(b, f), positions: pos.status };
  }, [scope, stance, starred, pos.byBill, pos.status]);
}

/** The words for what the filter shows, for headings ("all bills", "your bills", "watching"). */
export function filterWords(f: Pick<BillFilter, "scope" | "stance">): string {
  const who = f.scope === "full" ? "all bills" : "your bills";
  return f.stance === "all" ? who : `${who} · ${FILTER_LABEL[f.stance].toLowerCase()}`;
}

/** Meetings by day as the filter shows them (shared with Today's strip and the War Room week). */
export function filterMeetings(byDay: Map<string, Meeting[]>, f: { active: boolean; keep: (bill: string) => boolean }): Map<string, Meeting[]> {
  if (!f.active) return byDay;
  const out = new Map<string, Meeting[]>();
  for (const [dk, ms] of byDay) {
    const kept = ms.filter((m) => m.bills.some((b) => f.keep(b.bill))).map((m) => ({ ...m, bills: m.bills.filter((b) => f.keep(b.bill)) }));
    if (kept.length) out.set(dk, kept);
  }
  return out;
}

