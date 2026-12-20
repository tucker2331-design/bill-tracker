import { sourceSessionCode } from "./session_rules";
import { STATE, originChamber } from "../states";
import { sheetUrl, BILL_TRACKER_TAB } from "../config";
import { apiFetch } from "../state/auth";
import type { Bill, BillData, BillLink, Completeness, Copatron, FloorEvent, HistoryRow, LatestVote, Meeting, Outcome, Chamber } from "./types";

// --- CSV (RFC4180) parser ----------------------------------------------------------------------
// gviz `tqx=out:csv` quotes any field containing a comma/quote/newline and escapes quotes as "".
// The completeness cell (R1) is a JSON blob full of commas, so a real parser (not split-on-comma)
// is required. State machine: handles quoted fields, "" escapes, and newlines inside quotes.
/** Column V (PA's "Pipeline (JSON)"): {stage, parked}. Absent (Virginia) or unreadable -> null, never a guess. */
function pipelineCell(raw: string | undefined): { stage: string; parked: boolean } | null {
  if (!raw || !raw.trim()) return null;
  try {
    const v = JSON.parse(raw);
    return v && typeof v.stage === "string" ? { stage: v.stage, parked: v.parked === true } : null;
  } catch { return null; }   // the map counts such a bill as "skipped" (shown), never places it
}

// Column W (PA): the bill's own documents. Only https links are kept — a sheet cell is never trusted to be a safe
// href (a `javascript:` value would run on click); a bad cell reads as no links, counted in the console.
export function linksCell(raw: string | undefined): BillLink[] {
  if (!raw || !raw.trim()) return [];
  try {
    const v = JSON.parse(raw);
    if (!Array.isArray(v)) return [];
    const ok = v.filter((x) => x && typeof x.label === "string" && typeof x.url === "string" && /^https:\/\//.test(x.url));
    if (ok.length !== v.length) console.warn(`Links: ${v.length - ok.length} link(s) dropped (not https)`);
    const seen = new Set<string>();   // one row per URL (an older sheet may repeat one; keys must be unique)
    return ok.filter((x) => !seen.has(x.url) && (seen.add(x.url), true))
      .map((x) => ({ label: x.label, url: x.url, kind: typeof x.kind === "string" ? x.kind : "" }));
  } catch { console.warn("Links: unreadable cell"); return []; }
}

export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQuotes) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; }   // escaped quote
        else inQuotes = false;
      } else field += c;
    } else if (c === '"') {
      inQuotes = true;
    } else if (c === ",") {
      row.push(field); field = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;          // CRLF
      row.push(field); field = "";
      rows.push(row); row = [];
    } else field += c;
  }
  // flush the trailing field/row (no terminating newline)
  if (field.length > 0 || row.length > 0) { row.push(field); rows.push(row); }
  return rows;
}

function jsonOr<T>(raw: string | undefined, fallback: T): T {
  if (!raw) return fallback;
  try { return JSON.parse(raw) as T; } catch { return fallback; }
}

// Header column order written by bill_tracker.write_bill_tracker (A..R); completeness lives at T1.
// House/Senate Floor were APPENDED (Q,R) so cols A..P kept their indices; completeness moved to T.
const COL = {
  bill: 0, title: 1, status: 2, outcome: 3, patron: 4, patronId: 5, chamber: 6, crossed: 7,
  lastCommittee: 8, referrals: 9, lastAction: 10, latestVote: 11, upcoming: 12, history: 13,
  dataAsOf: 14, source: 15, floorHouse: 16, floorSenate: 17, outcomeOrigin: 18, legislationClass: 19, copatrons: 20, pipeline: 21, links: 22,
} as const;

/**
 * Find the completeness payload by CONTENT, not by column position.
 *
 * It has moved twice now (R -> T -> U) as columns were appended, and each move needed a coordinated
 * front-end change plus a positional fallback chain that silently reads the WRONG cell if it ever
 * misses — `header[17]` is "Senate Floor" today, which would parse as null and look like "no payload".
 *
 * Locating it structurally ends that class of bug: scan the header row for the one cell that parses as an
 * object carrying `universe_count`. A future column can be appended with no front-end change at all.
 * (Standard #3 — structural identity over a hopeful index.)
 */
function findCompleteness(header: string[]): Completeness | null {
  for (const cell of header) {
    if (!cell || cell.length < 2 || !cell.includes("universe_count")) continue;
    const parsed = jsonOr<Completeness | null>(cell, null);
    if (parsed && typeof (parsed as Completeness).universe_count === "number") return parsed;
  }
  return null;
}

// Validate a floor cell against the known enum — an unrecognized value (schema drift, the pre-migration
// empty column) reads as "" (no floor event), never a guessed stage ("allowed not to know, never pretend").
// Drift is NOT silent (Qodo #191 / pre-push audit #15): a non-empty value outside the enum is a schema-drift
// signal (the worker started writing a new vocabulary) — warn once per value so it can't collapse into a
// legitimate "no floor event" unnoticed.
const _floorDriftWarned = new Set<string>();
const floorEvent = (v: string | undefined): FloorEvent => {
  const t = (v || "").trim().toLowerCase();
  if (t === "passed" || t === "defeated") return t;
  if (t && !_floorDriftWarned.has(t)) {
    _floorDriftWarned.add(t);
    console.warn(`Bill_Tracker floor column carries an unrecognized value ${JSON.stringify(t)} — treating as "no floor event"; the worker's floor vocabulary may have drifted.`);
  }
  return "";
};

// Co-patrons cell: "" (or a missing column on an older sheet) = UNKNOWN -> null; "[]" = LIS lists none.
// Anything unparseable is also null (unknown), never an empty list — "none" is a claim, so it needs the data.
function copatrons(raw: string | undefined): Copatron[] | null {
  const t = (raw || "").trim();
  if (!t) return null;
  const parsed = jsonOr<unknown>(t, null);
  if (!Array.isArray(parsed)) return null;
  return parsed
    .filter((p): p is { name: string; member_id?: string; role?: string } => !!p && typeof p.name === "string")
    .map((p) => ({ name: p.name, memberId: p.member_id || "", role: p.role || "" }));
}

const OUTCOMES = new Set<Outcome>([
  "signed", "vetoed", "dead", "carried_over", "awaiting_governor", "in_progress", "adopted",
]);

function toBill(r: string[]): Bill | null {
  const bill = (r[COL.bill] || "").trim();
  if (!bill || bill.toLowerCase() === "bill") return null;   // skip blanks / a stray header echo
  const outcomeRaw = (r[COL.outcome] || "").trim() as Outcome;
  const chamberRaw = (r[COL.chamber] || "").trim();
  // Trust the structural chamber field, but if it's ever unexpected, derive from the bill-number
  // prefix (H*/S*) rather than blind-defaulting to House and skewing the lane counts (CodeRabbit #164).
  const chamber: Chamber = chamberRaw === "Senate" || chamberRaw === "House"
    ? chamberRaw
    : (originChamber(bill) ?? "House");
  return {
    bill,
    title: (r[COL.title] || "").trim(),
    statusLis: (r[COL.status] || "").trim(),
    outcome: OUTCOMES.has(outcomeRaw) ? outcomeRaw : "in_progress",
    patron: (r[COL.patron] || "").trim(),
    patronId: (r[COL.patronId] || "").trim(),
    chamber,
    crossedOver: (r[COL.crossed] || "").trim().toLowerCase() === "yes",
    floorHouse: floorEvent(r[COL.floorHouse]),
    floorSenate: floorEvent(r[COL.floorSenate]),
    lastCommittee: (r[COL.lastCommittee] || "").trim(),
    referrals: parseInt(r[COL.referrals] || "0", 10) || 0,
    latestVote: jsonOr<LatestVote>(r[COL.latestVote], { tally: "", location: "", date: "" }),
    upcoming: jsonOr<Meeting[]>(r[COL.upcoming], []),
    lastAction: (r[COL.lastAction] || "").trim(),
    history: jsonOr<HistoryRow[]>(r[COL.history], []),
    dataAsOf: (r[COL.dataAsOf] || "").trim(),
    legislationClass: (r[COL.legislationClass] || "").trim(),
    copatrons: copatrons(r[COL.copatrons]),
    pipeline: pipelineCell(r[COL.pipeline]),
    links: linksCell(r[COL.links]),
    // Only meaningful with outcome "dead": a carried bill LIS has not failed stays "carried_over" (bill_tracker.py).
    carriedFailed: (r[COL.outcomeOrigin] || "").trim() === "structural_flag_carried" && outcomeRaw === "dead",
    source: (r[COL.source] || STATE.sourceName).trim(),
  };
}

// VA session code for the LIS bill link. PREFER the authoritative value the backend can stamp into
// the completeness payload (`session_code`); fall back to inferring the regular session `${year}1`
// (2026 → "20261") from the data's freshness year. (Standard #5: derive, don't hardcode — the
// inference is the documented fallback only, used until bill_tracker stamps it.)
function inferSessionCode(dataAsOf: Date | null): string {
  const year = (dataAsOf ?? new Date()).getUTCFullYear();
  return `${year}1`;
}

const FETCH_TIMEOUT_MS = 20000;

export async function loadBillData(): Promise<BillData> {
  // Bound the fetch so a stalled request can't leave the app loading forever.
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), FETCH_TIMEOUT_MS);
  let text: string;
  try {
    const res = await apiFetch(sheetUrl(BILL_TRACKER_TAB), { cache: "no-store", signal: ctrl.signal });
    if (!res.ok) throw new Error(`gviz fetch failed: HTTP ${res.status}`);
    text = await res.text();
  } catch (e) {
    throw new Error(ctrl.signal.aborted ? `data request timed out after ${FETCH_TIMEOUT_MS / 1000}s` : String((e as Error)?.message || e), { cause: e });
  } finally {
    clearTimeout(timer);
  }

  const rows = parseCsv(text);
  // Shape sanity-check: a 200 that isn't our CSV (an HTML error/login page, a renamed tab) must NOT
  // be parsed into a silent empty/mislabelled dataset. Require the known header.
  const header = rows[0] ?? [];
  if ((header[0] || "").trim().toLowerCase() !== "bill" || header.length < 16) {
    throw new Error("unexpected Bill_Tracker shape — header row didn't match (sheet renamed, not shared, or an error page?)");
  }
  // Read completeness at its new column (T), falling back to the OLD position (R) during the schema-
  // migration window — after this front-end deploys but BEFORE the bill worker first rewrites the sheet
  // with the appended Passed House/Senate cols, completeness is still at R. `||` picks whichever cell holds
  // the JSON; jsonOr returns null for a non-JSON cell (a stray "yes"/"no"), so it can't misparse.
  const completeness = findCompleteness(header);

  const bills: Bill[] = [];
  const unrecognisedOutcomes = { count: 0, examples: [] as string[] };
  for (let i = 1; i < rows.length; i++) {
    const b = toBill(rows[i]);
    if (!b) continue;
    bills.push(b);
    const raw = (rows[i][COL.outcome] || "").trim();
    if (!OUTCOMES.has(raw as Outcome)) {   // counted, never silently "in progress" (census, case law #155)
      unrecognisedOutcomes.count++;
      const shown = raw || "(blank)";
      if (unrecognisedOutcomes.examples.length < 5 && !unrecognisedOutcomes.examples.includes(shown)) unrecognisedOutcomes.examples.push(shown);
    }
  }

  // "Data as of" = the completeness stamp if present, else the FRESHEST per-bill timestamp (not row 0,
  // which could be stale if row order ever changes).
  let dataAsOf: Date | null = null;
  const fromStamp = completeness?.checked_at_utc ? new Date(completeness.checked_at_utc) : null;
  if (fromStamp && !isNaN(fromStamp.getTime())) {
    dataAsOf = fromStamp;
  } else {
    let max = 0;
    for (const b of bills) { const t = Date.parse(b.dataAsOf); if (!isNaN(t) && t > max) max = t; }
    if (max > 0) dataAsOf = new Date(max);
  }

  const stamped = (completeness?.session_code || "").trim();
  const sessionCode = sourceSessionCode(stamped, STATE.sessionYears === 1 ? inferSessionCode(dataAsOf) : null);

  const firstRowStamp = (rows[1]?.[COL.dataAsOf] ?? "").trim();
  return { bills, completeness, dataAsOf, sessionCode, unrecognisedOutcomes, firstRowStamp };
}
