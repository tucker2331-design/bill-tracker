// The freshness gate's decisions, kept pure so they are golden-tested (refresh.regression.mjs). App.tsx does the
// reading; these say what a read MEANS. Background: docs/ideas/auto_refresh_on_new_data.md.

/** Two reads of the same stamp cell are the same stamp when they name the same instant, whatever their text
 *  (a different rendering must never read as a phantom change); a stamp that is not a time compares as text. */
export function sameStamp(a: string, b: string): boolean {
  const x = Date.parse(a), y = Date.parse(b);
  return !isNaN(x) && !isNaN(y) ? x === y : a === b;
}

/** Did the polled stamp move past the one we hold? A blank read ("") is unknown: never a change. */
export function stampMoved(polled: string, held: string): boolean {
  return polled !== "" && held !== "" && !sameStamp(polled, held);
}

export interface AfterRead {
  stamp: string;        // the stamp to hold from now on
  fresh: boolean;       // the full read is the announced cycle (or newer): tell the person, signal the other views
  staleReads: number;   // the running count of full reads that came back older than their stamp
  note: string;         // "" or a sentence for the console (never silent)
}

/**
 * After a full read that the stamp `polled` triggered: hold which stamp?
 *
 * The one-cell read and the full read are separate upstream reads, and the full one can come back as the OLDER
 * cycle. Holding the new stamp then would leave the tab on old data until the NEXT worker cycle (hours): "it never
 * updates unless I force refresh" (owner 2026-12-16). So an older full read keeps the OLD stamp and is asked again
 * on the next poll -- at most `maxRetries` times in a row, then it is accepted, so a stamp that can never match
 * cannot re-download the payload forever. A NEWER full read (another cycle landed between the two reads) is held as
 * the stamp, so the next poll does not fetch it a second time. Stamps that are not times are accepted as read.
 */
export function afterFullRead(prev: string, polled: string, got: string, staleReads: number, maxRetries: number): AfterRead {
  const g = Date.parse(got), w = Date.parse(polled);
  const comparable = !isNaN(g) && !isNaN(w);
  if (comparable && g < w) {
    if (staleReads < maxRetries) {
      return { stamp: prev, fresh: false, staleReads: staleReads + 1,
               note: `freshness gate: the full read is older than its stamp (${got} < ${polled}); asking again next poll (${staleReads + 1}/${maxRetries})` };
    }
    return { stamp: polled, fresh: true, staleReads: 0,
             note: `freshness gate: the full read stayed older than its stamp after ${maxRetries} tries; showing it` };
  }
  if (comparable && g > w) return { stamp: got, fresh: true, staleReads: 0, note: "" };
  return { stamp: polled, fresh: true, staleReads: 0, note: "" };
}
