// The operator Health tab's "Are we right?" panel (vision §7 trust layer). The 5-layer durability guard
// (docs/architecture/verification_durability.md) verifies the LIVE output against INDEPENDENT sources —
// reconciliation vs the official MinutesBook, completeness vs LIS's own calendar — but it runs in GitHub
// Actions and only ALERTS on failure, so the owner never SEES the green. This surfaces each guard's latest
// verdict. Since 2026-11-20 the verdict comes from Guard_Status (the trust-surface guard reads GitHub with the
// Actions token and publishes it), not from the public GitHub API in the browser: the repo is going private and
// a token can never ship in a browser bundle (docs/ideas/going_private.md A2). Layer 1 (the in-cycle circuit
// breaker) is the live chip elsewhere on the tab; this covers layers 2–5.

import { STATE } from "../states";
import type { GuardLoad } from "./guards";
import { verdictOf, type GuardState } from "./guard_rules";

export type { GuardState };


export interface GuardRun {
  key: string;        // the Guard_Status `Check` id ("workflow:accuracy_sentinel.yml", "check:accuracy")
  label: string;      // human name
  proves: string;     // what it INDEPENDENTLY verifies (the trust statement)
  status: GuardState;
  lastRun: Date | null;
  stale: boolean;     // overdue against its own rhythm → the guard itself stopped (its own failure)
  url: string | null; // link to the run
}

/** Each outside check's verdict (STATE.outsideChecks), from the trust-surface guard's Guard_Status rows. Pure: no
 *  network. A missing row or an unreadable tab is "unknown" (shown red) — allowed not to know, never a fake green. */
export function guardsFromStatus(load: GuardLoad | null): GuardRun[] {
  const rows = load && load.status === "ok" ? load.rows : [];
  return STATE.outsideChecks.map((g): GuardRun => {
    const row = rows.find((r) => r.check === g.check);
    const v = verdictOf(row?.state);
    return { key: g.check, label: g.label, proves: g.proves, status: v.status, stale: v.stale,
             lastRun: row?.lastRun ?? null, url: row?.url || null };
  });
}
