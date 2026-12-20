// How a pipeline list is ordered when a count on the pipeline is clicked (owner 2026-12-19, mockup v2 approved 12-20:
// https://claude.ai/artifact/RakeVCUNXC1JoJc8WmTUaf). Dependency-free so the bare-node golden runs the real code.
//
//   * Every list: bills already on a meeting agenda sit at the top, one group per meeting day, soonest first
//     ("On an agenda · meets Jan 14, 2027"). A bill there is listed once, not again below.
//   * Committee stops (committee1, committee2, and the carried-over list, whose bills sit in committee): then the
//     usual chamber → committee grouping, in the caller's order.
//   * Every other stop (introduced/prefiled, floors, concurrence, governor, law, vetoed, ...): newest first, one group
//     per day of the bill's latest action ("Latest action · Dec 18, 2026"); a bill with no date comes last.
//
// The station ids are the shared pipeline schema (states/types.ts), the same in every state, so no state is special.

/** The stops whose list keeps the committee grouping. */
export const COMMITTEE_STOPS: ReadonlySet<string> = new Set(["committee1", "committee2"]);

/** A drill key is "at|<station>|<chamber>", "sub|<station>|<chamber>|<sub>", "tot|<sub>" or "out|<outcome>". */
export function byCommitteeFor(drillKey: string): boolean {
  const p = drillKey.split("|");
  if (p[0] === "tot") return p[1] === "parked";
  return (p[0] === "at" || p[0] === "sub") && COMMITTEE_STOPS.has(p[1] ?? "");
}

/** One bill, reduced to what ordering needs. Days are local "YYYY-MM-DD" (data/dates.ts dayKey), so they sort as text. */
export interface DrillRow<T> {
  item: T;
  id: string;                 // bill number, for the in-group order
  committee: string;          // the grouping name (chamber-qualified)
  latest: string | null;      // day of the latest action, or null when the source gives none
  meets: string | null;       // the next meeting day on or after today with this bill on its agenda, or null
}

export type DrillGroup<T> =
  | { kind: "agenda"; day: string; items: T[] }
  | { kind: "date"; day: string | null; items: T[] }
  | { kind: "committee"; committee: string; items: T[] };

const byId = <T,>(a: DrillRow<T>, b: DrillRow<T>) => a.id.localeCompare(b.id, undefined, { numeric: true });

export function groupDrill<T>(rows: DrillRow<T>[], byCommittee: boolean): DrillGroup<T>[] {
  const out: DrillGroup<T>[] = [];
  const agenda = new Map<string, DrillRow<T>[]>();
  const rest: DrillRow<T>[] = [];
  // add to a group in place: copying the group per row is quadratic (gemini_review_patterns #65)
  const add = (m: Map<string, DrillRow<T>[]>, k: string, r: DrillRow<T>) => { const g = m.get(k); if (g) g.push(r); else m.set(k, [r]); };
  for (const r of rows) {
    if (r.meets) add(agenda, r.meets, r);
    else rest.push(r);
  }
  for (const day of [...agenda.keys()].sort()) out.push({ kind: "agenda", day, items: agenda.get(day)!.sort(byId).map((r) => r.item) });
  if (byCommittee) {
    for (const r of rest) {     // the caller's order (chamber → committee → bill): break on a committee change
      const last = out[out.length - 1];
      if (last && last.kind === "committee" && last.committee === r.committee) last.items.push(r.item);
      else out.push({ kind: "committee", committee: r.committee, items: [r.item] });
    }
    return out;
  }
  const days = new Map<string, DrillRow<T>[]>();
  for (const r of rest) add(days, r.latest ?? "", r);
  // newest first, no date last; equal keys compare 0 so the comparator is consistent
  const order = [...days.keys()].sort((a, b) => (a === b ? 0 : a === "" ? 1 : b === "" ? -1 : b.localeCompare(a)));
  for (const k of order) out.push({ kind: "date", day: k || null, items: days.get(k)!.sort(byId).map((r) => r.item) });
  return out;
}
