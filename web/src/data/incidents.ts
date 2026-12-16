// The days-clean counter — the visible artifact of the trust promise (W1.6).
//
// Reads the append-only `Incident_Log` tab via gviz, the same read-only path every other panel uses. The
// MEANING of the number is set in docs/architecture/incident_counter.md and it is deliberately strict:
// "days we could VERIFY clean", not "days nobody complained". An unresolved unknown counts against it.
//
// Row shape: StartUTC | EndUTC | Class | Summary | DetectedBy
import { sheetUrl, headerMatches } from "../config";
import { apiFetch } from "../state/auth";
import { parseCsv } from "./gviz";

const TAB = "Incident_Log";

// Mirrors tools/incident_log/log.py. `_genesis` marks when monitoring began and `_drill` is a fire-drill
// exercising the real write path — neither is an incident, so neither may break the streak.
const GENESIS = "_genesis";
const DRILL = "_drill";

// The tab's header, exactly. THIS IS A CORRECTNESS GUARD, NOT A NICETY.
//
// gviz answers a request for a MISSING tab with HTTP 200 and the CSV of the FIRST sheet — no error, no
// flag. On 2026-07-28 that shipped to production: `Incident_Log` did not exist, gviz served 11.2 MB of the
// calendar instead, and column 2 (`SortTime`) became the incident CLASS. The Health tab announced ~3,645
// simultaneous open incidents, one per meeting time. The old guard only caught HTML error pages, so a
// wrong-sheet response — plausible CSV — sailed straight through. Textbook silent fallback.
//
// So we verify we are reading the sheet we asked for, structurally (Standard #3): if the header is not
// ours, we did not get our tab, and NOTHING may be parsed from it.
const EXPECTED_HEADER = ["StartUTC", "EndUTC", "Class"] as const;

const isOurHeader = (row: string[] | undefined): boolean => headerMatches(row, EXPECTED_HEADER);

export interface CounterState {
  /** Days since the last incident ended, or since monitoring began. null = no epoch yet (unseeded). */
  daysClean: number | null;
  /** The DENOMINATOR (Standard #7). "47 days clean" is meaningless without "monitoring for 51". */
  monitoringDays: number | null;
  incidentsEver: number;
  /** Classes with no EndUTC. Non-empty = an incident is OPEN right now, so the surface must read red. */
  openNow: string[];
  /** Days since the last fire drill. A stale drill is itself a signal — the alarm may be untested. */
  lastDrillDays: number | null;
  /** Rows carrying data we could not read. >0 means the counter may be hiding a real incident. */
  malformedRows: number;
  /** false = the tab does not exist yet. The UI must say "not yet seeded", never a fake green. */
  available: boolean;
  /** true = we received a sheet that is NOT Incident_Log. A DEFECT to surface, not an empty state. */
  wrongSheet: boolean;
  /** true = the latest read FAILED and this is the last good read, kept on screen. Not current: the ledger check
   *  must not pass on it (Codex #301). */
  stale: boolean;
  /** The last STRIP_DAYS days, oldest first: "unmeasured" before genesis, "incident" when any incident was open
   *  that day, else "clean". The Health tab's 90-day strip — same rows as the counter, so they cannot disagree. */
  strip: DayState[];
}

export type DayState = "clean" | "incident" | "unmeasured";
export const STRIP_DAYS = 90;

const UNMEASURED: DayState[] = Array(STRIP_DAYS).fill("unmeasured");

const EMPTY: CounterState = {
  daysClean: null, monitoringDays: null, incidentsEver: 0, openNow: [],
  lastDrillDays: null, malformedRows: 0, available: false, wrongSheet: false, stale: false, strip: UNMEASURED,
};

/** Distinct from EMPTY: "we read the wrong sheet" is a bug to fix, not "nothing has happened yet". */
const WRONG_SHEET: CounterState = { ...EMPTY, wrongSheet: true };

const parseIso = (s: string): number | null => {
  const t = Date.parse((s || "").trim().replace(" ", "T"));
  return Number.isFinite(t) ? t : null;
};

const wholeDays = (fromMs: number, nowMs: number) =>
  Math.max(0, Math.floor((nowMs - fromMs) / 86_400_000));

export function counterFromRows(rows: string[][], now: Date = new Date()): CounterState {
  // Refuse to interpret a sheet that is not ours. Returning WRONG_SHEET rather than parsing is the whole
  // lesson of the 2026-07-28 defect: garbage that parses is more dangerous than garbage that throws.
  //
  // NO rows at all and rows with the WRONG header are different conditions and must not collapse:
  //   - empty  => the tab exists but nothing has been written. "Not yet seeded" — benign, nothing to fix.
  //   - wrong  => we were handed some other sheet. A DEFECT — the days-clean figure is unknown, not clean.
  // Merging them would either cry wolf on a fresh install or hide a real misread behind a calm message.
  const firstNonBlank = rows.find((r) => r.some((c) => (c || "").trim()));
  if (firstNonBlank === undefined) return EMPTY;
  if (!isOurHeader(firstNonBlank)) return WRONG_SHEET;

  const nowMs = now.getTime();
  let latestEnd: number | null = null;   // last time we were known-clean (an incident's end, or genesis)
  let genesis: number | null = null;
  let lastDrill: number | null = null;
  let incidentsEver = 0;
  let malformedRows = 0;
  const openNow: string[] = [];
  const spans: [number, number][] = [];   // [start, end] of every real incident (end = now while still open)

  for (const r of rows) {
    // Sheets pads the grid with blank rows; those are not data and warrant no alarm.
    if (!r.some((c) => (c || "").trim())) continue;
    // Fewer than 3 columns means Start/End/Class cannot all be read. Sheets TRIMS trailing empty cells, so
    // requiring the full 5-column header width would skip real incidents whose optional tail was trimmed —
    // the under-report bug from #225/#226. A short row with data is a DATA ANOMALY, surfaced not dropped.
    if (r.length < 3) { malformedRows++; continue; }

    const cls = (r[2] || "").trim();
    if (cls === "StartUTC" || cls === "Class") continue;      // the header, identified structurally
    const start = parseIso(r[0]);
    const end = parseIso(r[1]);

    if (cls === GENESIS) { if (start !== null) genesis = start; continue; }
    if (cls === DRILL) {
      // A drill proves the write path works. It must NOT touch the clock — same exclusion as genesis.
      const at = end ?? start;
      if (at !== null && (lastDrill === null || at > lastDrill)) lastDrill = at;
      continue;
    }
    if (!cls) { malformedRows++; continue; }                  // data present, but unclassifiable

    incidentsEver++;
    if (start !== null) spans.push([start, end ?? nowMs]);
    if (end === null) {
      openNow.push(cls);            // still open — the clock reads from its START, and the surface is red
      if (start !== null && (latestEnd === null || start > latestEnd)) latestEnd = start;
    } else if (latestEnd === null || end > latestEnd) {
      latestEnd = end;
    }
  }

  // No incidents yet → the streak runs from genesis. No genesis either → we have no honest epoch, so the
  // answer is null ("not yet seeded"), never 0 and never a reassuring number we cannot support.
  const clockFrom = latestEnd ?? genesis;
  return {
    daysClean: clockFrom === null ? null : wholeDays(clockFrom, nowMs),
    monitoringDays: genesis === null ? null : wholeDays(genesis, nowMs),
    incidentsEver,
    openNow,
    lastDrillDays: lastDrill === null ? null : wholeDays(lastDrill, nowMs),
    malformedRows,
    available: genesis !== null || incidentsEver > 0,
    wrongSheet: false,
    stale: false,
    strip: dayStrip(spans, genesis, nowMs),
  };
}

/** One state per UTC day for the last STRIP_DAYS days (oldest first). Pure. */
export function dayStrip(spans: [number, number][], genesis: number | null, nowMs: number): DayState[] {
  const DAY = 86_400_000;
  const today0 = Math.floor(nowMs / DAY) * DAY;
  return Array.from({ length: STRIP_DAYS }, (_, i) => {
    const d0 = today0 - (STRIP_DAYS - 1 - i) * DAY, d1 = d0 + DAY;
    if (genesis === null || d1 <= genesis) return "unmeasured";
    return spans.some(([a, b]) => a < d1 && b >= d0) ? "incident" : "clean";
  });
}

export async function loadCounter(): Promise<CounterState> {
  const url = sheetUrl(TAB);
  try {
    const res = await apiFetch(url, { cache: "no-store" });
    if (!res.ok) return keepOr(`HTTP ${res.status}`);
    const txt = await res.text();
    // A missing tab comes back as an HTML error page, not CSV — that is "not seeded yet", not a failure.
    // After a good read the tab exists, so the same page is a failed read (keepOr keeps the last good one).
    if (txt.trimStart().startsWith("<") || /"status":"error"/.test(txt)) return _counterOk ? keepOr("error page") : EMPTY;
    const c = counterFromRows(parseCsv(txt));
    _counterOk = c;
    return c;
  } catch (e) {
    return keepOr(String((e as Error)?.message || e));   // optional chrome: the trust line must never blank the Health tab
  }
}
// The Health tab re-reads in the background now: a failed re-read keeps the last good counter rather than
// resetting it to EMPTY (Gemini #299). EMPTY only when there never was a good read.
let _counterOk: CounterState | null = null;
function keepOr(why: string): CounterState {
  console.warn(`Incident counter: read failed (${why}); ${_counterOk ? "keeping the last good read" : "showing none"}`);
  return _counterOk ? { ..._counterOk, stale: true } : EMPTY;
}
