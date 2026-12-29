import { formatDate } from "../data/dates";
import { STATE, billLabel, chamberLabel } from "../states";
import { useEffect, useRef, useState } from "react";
import type { Bill, Outcome } from "../data/types";
import { OUTCOME_LABEL, progressLabel, type LabelledBill } from "../data/outcome_label";
import { useScope, useStarred, toggleTracked, type Scope } from "../state/tracking";
import { STALE_AFTER_HOURS, SOURCE } from "../config";
import type { Completeness } from "../data/types";
import { speedLimitHours, speedOf } from "../data/speed";
import { SPEED_DETAIL, speedWords, staleAfterHours } from "../data/speed_rules";
import { backTarget, navigate, type Route } from "../state/router";

/**
 * `bill` refines the label with floor progress. Without it the chip falls back to the plain outcome word —
 * which is what the Landing legend wants, since there it labels the OUTCOME CATEGORY itself, not one bill.
 */
export function OutcomeChip({ outcome, bill }: {
  outcome: Outcome; bill?: LabelledBill;
}) {
  return <span className={`chip ${outcome}`}>{bill ? progressLabel(bill, chamberLabel) : OUTCOME_LABEL[outcome]}</span>;
}

export function ChamberChip({ chamber }: { chamber: Bill["chamber"] }) {
  return <span className={`chip ${chamber.toLowerCase()}`}>{chamber}</span>;
}

export function Star({ id }: { id: string }) {
  const starred = useStarred();
  const on = starred.has(id);
  // Two-step UNtrack (owner 2026-07-13): a lit star no longer untracks on a single click — a misclick
  // silently dropping a tracked bill is state destruction. Starring stays one click. The confirm's
  // default (autofocused) button is "Keep tracking", so Enter/space can't destroy state either.
  const [confirming, setConfirming] = useState(false);
  const wrapRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!confirming) return;
    // CAPTURE-phase + containment check (Gemini #219): the wrapper's bubbling stopPropagation (needed so a
    // star click doesn't open the bill card) would otherwise let a click on ANOTHER bill's star leave this
    // confirm stuck open — capture runs before any stopPropagation can swallow the event.
    const onDoc = (e: MouseEvent) => { if (!wrapRef.current?.contains(e.target as Node)) setConfirming(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setConfirming(false); };
    window.addEventListener("click", onDoc, { capture: true });
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("click", onDoc, { capture: true }); window.removeEventListener("keydown", onKey); };
  }, [confirming]);
  return (
    <span className="starwrap" ref={wrapRef} onClick={(e) => e.stopPropagation()}>
      <button
        className={`star ${on ? "on" : ""}`}
        aria-pressed={on}
        aria-label={on ? "Tracking — click to untrack" : "Track this bill"}
        title={on ? "Tracking — click to untrack" : "Track this bill"}
        onClick={() => { if (!on) { toggleTracked(id); return; } setConfirming((c) => !c); }}
      >
        {on ? "★" : "☆"}
      </button>
      {confirming && (
        <span className="star-confirm" role="alertdialog" aria-label={`Stop tracking ${id}?`}>
          <b>Stop tracking {id}?</b>
          <span className="btns">
            <button className="keep" autoFocus onClick={() => setConfirming(false)}>Keep tracking</button>
            <button className="untrack" onClick={() => { toggleTracked(id); setConfirming(false); }}>Untrack</button>
          </span>
        </span>
      )}
    </span>
  );
}

export function ScopeSwitch() {
  const [scope, setScope] = useScope();
  const opt = (val: Scope, label: string) => (
    <button className={scope === val ? "on" : ""} onClick={() => setScope(val)}>{label}</button>
  );
  return (
    <div className="scope" role="group" aria-label="Scope">
      {opt("tracking", "Tracking")}
      {opt("full", "All")}
    </div>
  );
}

/**
 * Re-render once a minute, and as soon as the tab is shown again. The clocks below were worked out only when new
 * data arrived, so a quiet hour left "Bills 3 hr ago" frozen on screen and a stale feed never turned red until
 * something else re-rendered -- it read as "the site never updates" (owner 2026-12-16).
 */
function useMinuteTick(): void {
  const [, setTick] = useState(0);
  useEffect(() => {
    const bump = () => setTick((n) => n + 1);
    const id = setInterval(bump, 60_000);
    const onShow = () => { if (document.visibilityState === "visible") bump(); };
    document.addEventListener("visibilitychange", onShow);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", onShow); };
  }, []);
}

function relativeTime(d: Date | null, staleAfter: number = STALE_AFTER_HOURS): { text: string; stale: boolean } {
  if (!d) return { text: "unknown", stale: true };
  const ms = Date.now() - d.getTime();
  const hrs = ms / 3.6e6;
  const stale = hrs >= staleAfter;
  return { text: formatDate(d, "relative", STATE.timezone), stale };
}

export function TrustHeader({ dataAsOf, calendarAsOf, completeness, tracked }: {
  dataAsOf: Date | null; calendarAsOf?: Date | null; completeness: Completeness | null;
  /** Bills in THIS session your browser has starred. Separate from completeness: the old masthead labelled the
   *  completeness count "Tracking", so it read "Tracking 3,645 / 3,645" as if every bill were tracked. */
  tracked?: number;
}) {
  useMinuteTick();
  // The red line follows this state's speed switch (cadence_profiles.json), the same limit the Health page uses: a
  // daily site's 18-hour-old data is on time, and the flat 12-hour rule painted it red (owner 2026-12-17).
  const speed = speedOf();
  const staleAfter = staleAfterHours(speedLimitHours(), STALE_AFTER_HOURS);
  const fresh = relativeTime(dataAsOf, staleAfter);
  const cal = calendarAsOf !== undefined ? relativeTime(calendarAsOf, staleAfter) : null;
  const universe = completeness?.universe_count;
  const written = completeness?.records_written;
  const anomalies = completeness?.in_history_not_in_universe?.length ?? 0;
  // Completeness is the top trust signal: do we have every bill LIS has?
  const complete = universe != null && written != null && universe === written && anomalies === 0;
  // Which session are these numbers about? ONLY from what the backend STAMPED — LIS's own DisplayName,
  // else the authoritative code. Never the front end's inferred `${year}1`: measured 2026-07-31, that
  // inference reads "20261" while the sheet holds session 20262, so printing it would label special-session
  // data with the regular session's name. A missing label renders nothing, which is honest; a confidently
  // wrong one is the failure this masthead exists to prevent.
  const sessionLabel = (completeness?.session_display || "").trim()
    || (completeness?.session_code ? `Session ${completeness.session_code}` : "");
  // Masthead of numbers (owner 2026-07-08): the two freshness clocks (bill backend 6h · calendar subsystem 3h
  // are separate workers, shown side by side) + the tracking count, organized with thin dividers — no dots,
  // no verdict text. Each value is dark ink; a STALE clock (or an incomplete count) turns its VALUE red — a
  // colour signal, not interpretive language, so a lobbyist is reassured by default and only concerned when a
  // number goes red (docs/design: a signal must vary to exist; reserve colour for the exception).
  return (
    <div className="trust">
      <span className="tr-item" title={`Bill data · ${dataAsOf?.toISOString() ?? "unknown"}`}>
        Bills <b className={fresh.stale ? "stale" : ""}>{fresh.text}</b>
      </span>
      {cal && (<>
        <span className="tr-div" aria-hidden="true" />
        <span className="tr-item" title={`Calendar subsystem · ${calendarAsOf?.toISOString() ?? "unknown"}`}>
          Calendar <b className={cal.stale ? "stale" : ""}>{cal.text}</b>
        </span>
      </>)}
      <span className="tr-div" aria-hidden="true" />
      <span className="tr-speed" title={`${SPEED_DETAIL[speed] ?? ""} A clock turns red after ${staleAfter} hours.`}>
        {speedWords(speed)}
      </span>
      {universe != null && (<>
        <span className="tr-div" aria-hidden="true" />
        <span className="tr-item" title={`Bills we hold vs bills ${SOURCE} lists this session: ${written}/${universe}; ${anomalies} in-history-not-in-universe`}>
          {SOURCE} bills <b className={complete ? "" : "stale"}>{written?.toLocaleString()} / {universe.toLocaleString()}</b>
        </span>
      </>)}
      {tracked !== undefined && (<>
        <span className="tr-div" aria-hidden="true" />
        <span className="tr-item" title="Bills you have starred this session">
          Tracking <b>{tracked.toLocaleString()}</b>
        </span>
      </>)}
      {sessionLabel && (
        <span className="tr-showing" title={`Session ${completeness?.session_code ?? ""}`}>{sessionLabel}</span>
      )}
    </div>
  );
}

/** "‹ <page you came from>" (design audit #6). `parent` is where it goes when the page was opened cold. */
export function BackLink({ parent }: { parent: Route }) {
  const t = backTarget(parent);
  return (
    <a className="wb-back" href={t.href} onClick={(e) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      if (t.history) window.history.back(); else navigate(t.href);
    }}>‹ {STATE.billIdPattern.test(t.label) ? billLabel(t.label) : t.label}</a>
  );
}

/** A newer schedule could not be read: the last good one stays on screen, and this says so while the site keeps trying. */
export function CalendarStale({ why }: { why: string }) {
  return <p className="wl-cal-err">The newest schedule could not be read ({why}). This is the last one that was; trying again.</p>;
}

/** A load that failed, said one way everywhere (design audit #9): grey, in the slot the content would fill, with a
 *  retry. "Nothing there" and "not loaded yet" are said in their own words by the caller, never with this. */
export function LoadFailed({ onRetry }: { onRetry: () => void }) {
  return <span className="muted">Couldn't load. <button type="button" className="linkish" onClick={onRetry}>Try again</button></span>;
}
