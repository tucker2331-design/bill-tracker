// The per-state contract on the front end (Standard #6). Mirrors the Python `states/base.py` StateConfig for the
// fields the SPA needs; `test_states.py` fails if the two disagree on code, source, stages or the bill link.
// Dependency-free so the bare-node golden (states/__tests__/va.regression.mjs) can import the real code.

export interface StageDef {
  id: string;
  label: string;
  /** A deadline marker (VA's crossover), not a place a bill sits. */
  marker?: boolean;
}

/** The approved legislator page's state words (web/approved_designs/legislator_page/port.json `words` + markup `text`),
 *  per chamber file name. A state without it (or without the chamber) shows the older legislator page. */
export interface LegislatorPageWords {
  text: Record<string, string>;
  words: Record<"lower" | "upper", Record<string, string> | undefined>;
  /** Words that differ by the district number's parity within one chamber, laid over `words` (PA's Senate: odd-numbered
   *  districts are elected in presidential years, even-numbered in gubernatorial years). Absent = one set per chamber. */
  byParity?: Partial<Record<"lower" | "upper", { odd: Record<string, string>; even: Record<string, string> }>>;
  /** The seats note (replacing `seats_info`) when the roster tab is written but lists nobody — PA's feeds list no
   *  members between sine die and the new session's committees (audit #178). Absent = that case is an error. */
  rosterEmpty?: string;
  /** The state's election results source (data/legislator_elections.ts): `since` = the first election year it covers
   *  (the current district map). Absent = no source yet; every election year of the chamber shows `noneYet`. */
  elections?: { since: number };
  /** The hole every election year shows when the state has no results source (`elections` absent). */
  electionsNone?: string;
}

/** One member's words: the chamber's, with any district-parity words laid over them. undefined = no words. */
export function pageWords(cfg: LegislatorPageWords, ch: "lower" | "upper", district: string): Record<string, string> | undefined {
  const base = cfg.words[ch];
  const par = cfg.byParity?.[ch];
  if (!base || !par) return base;
  const n = parseInt(district, 10);
  if (!Number.isFinite(n)) return undefined;          // a parity word with no readable district: no words, never a guess
  return { ...base, ...(n % 2 ? par.odd : par.even) };
}

export interface StateConfig {
  legislatorPage?: LegislatorPageWords;   // optional: states whose Member_Stats job exists (VA, PA: 2026-12-20)
  code: string;               // USPS code — also the `state` dimension on every team write (migrations/0001)
  name: string;               // "Virginia"
  appName: string;            // product name in the title, header brand and sign-in gate
  sourceName: string;         // the authoritative publisher, as users see it ("LIS")
  sourceLongName: string;     // "Virginia LIS"
  legislatureName: string;    // "the General Assembly"
  chambers: Record<string, "House" | "Senate">;   // bill-number prefix -> chamber name
  /** How each contract chamber is SHOWN (CA: the lower chamber is the Assembly). Display only; logic keeps
   *  "House"/"Senate". Omitted = the contract name. */
  chamberLabels?: Partial<Record<"House" | "Senate", string>>;
  /** The bill source names the patron in full ("Joseph P. McNamara, Jr."), so a list box shows the surname. Absent =
   *  the source already gives the short form it uses to tell members apart (PA "M. BROWN", CA "Weber Pierson"),
   *  shown as given — cutting those to one word would merge two members (measured 2026-12-19). */
  patronFullNames?: boolean;
  /** The source's own publishing floor in hours (CA pubinfo: daily = 24). The speed switch can never beat it. */
  sourceMinIntervalHours?: number;
  // Who publishes the committee member lists when it is not the bill source (California: Open States). Absent = the
  // bill source itself (Pennsylvania's committee-assignments feed).
  rosterSourceName?: string;
  /** A real bill id in this state's numbering (the calendar's skeleton rows hold addresses, not bills). */
  billIdPattern: RegExp;
  /** How a bill number is SHOWN (design audit #8, approved 2026-12-20: one form everywhere). "spaced" = "HB 1485", the
   *  approved legislator page's form; "joined" = "AB123", as the id is stored. Display only: ids, links, keys and
   *  search keep the stored id. */
  billNumberForm: "spaced" | "joined";
  stages: StageDef[];
  timezone: string;           // legislative clock (IANA); independent of viewer locale
  sessionYears: number;       // 1 = annual (VA), 2 = two-year (PA)
  /** Session code -> crossover day (YYYY-MM-DD). Empty for a state with no crossover deadline. */
  crossoverBySession: Record<string, string>;
  /** "" = the source has no stable per-bill page we link to; the link is hidden rather than guessed. */
  billUrl: (sessionCode: string, bill: string) => string;
  /** Which screens this state's site has (owner 2026-11-01: PA = Search, bill card, What's new, Tracking, Health).
   *  Config only — a hidden screen is simply not offered; no screen branches on the state's name. */
  features: {
    calendar: boolean;     // Calendar tab, Today's calendar strip, next-meeting join, calendar freshness clock
    timeline: boolean;     // the pipeline drawing on Today
    warroom: boolean;      // War Room tab + bill page
    predictions: boolean;  // the vote model's served calls (War Room member bar, order, bill-page member calls)
    committeeRoster: boolean;   // a Committee_Roster tab exists: legislator seats; the bill page lists the room (no vote model)
    summaries: boolean;    // the source's summary text on the bill card
    health: "full" | "intake";   // the same Health screen; full = watched jobs + outside checks + incident ledger (every
                                 // state since 2026-12-15); intake = only the state's own job checks
    /** Virginia's calendar subsystem (calendar_worker.py): its Sheet1 counters, circuit breaker, Section 9 and row
     *  classes. A state whose calendar comes from its bill export has none of these, so they are not read or drawn. */
    calendarWorker: boolean;
  };
  /** How this state's member calls read (used only when features.predictions is on; data/warroom.ts). */
  memberCalls: {
    /** The counts beside each member, in the words this state uses: the tab's key and its label. */
    evidence: [string, string][];
    /** One line under the heading, "" for none. */
    note: string;
    /** The same warning in a few words, after "needs N yes of M" on a War Room card, "" for none. */
    cardNote: string;
    /** When the model makes a call, in one plain sentence (the War Room list's footnote). */
    rule: string;
    /** False where the model never calls a member "no": the "no" count is then left out instead of always reading 0. */
    callsNo: boolean;
    /** True where the tab is too big to read whole: the list reads the counts, a bill page reads its own row. */
    readPerBill: boolean;
    /** True where the job leaves a count out when the member has no such votes. False: a missing count is unknown. */
    leavesOutNone: boolean;
  };
  /** Health's outside checks: the Guard_Status row that independently checks each category, and what it proves.
   *  Virginia: its guard workflows; PA/CA: tools/verification/state_checks.py ("check:accuracy" …). */
  outsideChecks: { cat: "Accuracy" | "Completeness" | "Stability" | "Freshness"; check: string; label: string; proves: string }[];
  /** A fixed-position code field at the start of the source's action text, removed for display only (VA: LIS's
   *  "H "/"S " chamber column). null = none. Where an action happened is never read from it. */
  actionCodePrefix: RegExp | null;
  /** The data job's run days (UTC weekday numbers, 0 = Sunday); [] = every day (rhythm learned from heartbeats). */
  jobDaysUTC: number[];
  /** The chamber subway's settings (data/pipeline_rules.ts). null = this state still draws its own map (VA, for now). */
  pipelineMap: import("../data/pipeline_rules").PipelineSettings | null;
  /** A sentence under the Calendar about what it can and cannot show for this state ("" = none). */
  calendarNote: string;
  /** Health "intake" rows: a completeness-payload key, its label, and the most that is still clean (grey). */
  intakeChecks: { key: string; label: string; limit: number; cat: "Accuracy" | "Completeness" }[];
}
