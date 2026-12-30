import { useEffect, useState } from "react";
import { STATE, billLabel } from "../states";
import type { Bill } from "../data/types";
import { SOURCE } from "../config";
import { useStarred } from "../state/tracking";
import { backTarget, BILL_PARENT, linkProps, warRoomBillPath } from "../state/router";
import { BillBlock, BillFacts, BillHead } from "./BillView";
import { SOURCES } from "../data/sources";
import { CopatronName } from "./PatronName";
import { nextMeetingFor, minutesUntil, type Meeting as CalMeeting } from "../data/calendar";
import { formatDate, parseLisDate, legislativeDay } from "../data/dates";
import { nextUpcoming } from "../data/bill_rules";
import { dateKeyOf } from "../data/warroom_rules";
import { useCalendar } from "../state/useCalendar";
import { useFeedOrAway } from "../state/live";
import { LoadFailed } from "./common";
import { loadSummary, typeLabel, type SummaryResult, type SummaryVersion } from "../data/summaries";

// The bill card — every fact tied to its source location so they correlate (vision §6), with the
// recovered pin (§5) and the deterministic LIS link. Used as a modal over any view.
//
// LIS FACTS ONLY (owner 2026-07-17 / 2026-10-31: the War Room is its own tab, "your bills -> drill in"). The
// member calls, your team's position and the contact log live on the War Room bill page, never here. A tracked
// bill gets one quiet link to that page; an untracked bill has no War Room page to open.
export function BillCard({ bill, sessionCode, onClose }: { bill: Bill; sessionCode: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // The pin (shadow_v2.py:420): if LIS's current status names an action not yet in the published
  // history, synthesize a provisional top row — labelled WHY, never invented.
  const statusKey = bill.statusLis.toLowerCase().trim();
  const inHistory = !!statusKey && bill.history.some((h) => h.action.toLowerCase().includes(statusKey));
  const showPin = !!statusKey && !inHistory;

  const rows = [...bill.history].reverse();   // newest first

  const tracked = useStarred().has(bill.bill);

  // The pop-up sits over the page it was opened from; its back link names that page and closes it (audit #1, #6).
  // Opening a bill gives it its own address, so the page beneath is the one the address was opened FROM.
  const under = backTarget(BILL_PARENT).label;
  return (
    <div className="cardwrap" onClick={onClose}>
      <div className="card bv bv-pop" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={billLabel(bill.bill)}>
        <BillHead bill={bill} back={<button type="button" className="wb-back linkish" onClick={onClose}>‹ {under}</button>} />
        <BillFacts bill={bill} sessionCode={sessionCode} />
        {tracked && STATE.features.warroom && <p className="bv-wr"><a {...linkProps(warRoomBillPath(bill.bill))}>Open in War Room →</a></p>}
        <div className="bv-rule" />
        <BillBlock title="History" src={SOURCES.bills} note={`${rows.length + (showPin ? 1 : 0)} action${rows.length + (showPin ? 1 : 0) === 1 ? "" : "s"}`}>
          <table className="histtable bv-hist">
            <tbody>
              {showPin && (
                <tr className="pinned" title="Status feed is ahead of the published history; shown provisionally, never invented.">
                  <td>{bill.statusLis} <span className="sc">provisional</span></td>
                  <td className="date muted">pending</td>
                </tr>
              )}
              {rows.map((h, i) => (
                <tr key={i}><td>{h.action}</td><td className="date">{formatDate(h.date, "date", STATE.timezone) || h.date}</td></tr>
              ))}
              {rows.length === 0 && !showPin && (
                <tr><td className="muted" colSpan={2}>{bill.unreadable.includes("history") ? "The history could not be read." : "No history yet (prefiled or not yet acted on)."}</td></tr>
              )}
            </tbody>
          </table>
        </BillBlock>
      </div>
    </div>
  );
}

// The Next-meeting row, shared by the bill card and the War Room bill page (one join, one rendering).
export function NextMeeting({ bill }: { bill: Bill }) {
  // Option 2 (owner 2026-07-13): the Next-meeting row carries the full answer — when, which committee,
  // the agenda/livestream links — joined from the calendar data (shared cached load), so nobody detours
  // to the Calendar tab to find their bill. Until that read answers, the bill's own next meeting stands in.
  const today = legislativeDay(new Date(), STATE.timezone);
  const { cal, error, retry } = useCalendar(useFeedOrAway());
  const nextMtg = cal ? nextMeetingFor(cal, bill.bill, today) : null;
  const next = nextUpcoming(bill.upcoming, today, dateKeyOf);

  // <48h to a CONCRETE clock → the amber "pending/caution" row (the design system's one urgency tint).
  // TBA / unresolved / relative phrases never go amber — no urgency claimed for a time we can't place.
  const minsAway = nextMtg ? minutesUntil(nextMtg, new Date()) : null;
  const soon = minsAway !== null && minsAway >= 0 && minsAway <= 48 * 60;
  // A meeting that has already started reads "started", never "in -15 min" (Gemini #251).
  const countdown = minsAway === null ? "" :
    minsAway < 0 ? "started" :
    minsAway < 60 ? `in ${minsAway} min` :
    minsAway < 48 * 60 ? `in ${Math.round(minsAway / 60)} hours` :
    `in ${Math.round(minsAway / (24 * 60))} days`;
  const mtgDate = (m: CalMeeting) => {
    const d = parseLisDate(m.dateKey);   // local-safe + rollover-rejecting (Gemini #219: reuse, don't re-split)
    return d ? formatDate(m.dateKey, "weekday", STATE.timezone) : m.dateKey;
  };

  return (
          <div className={`metarow${soon ? " next-soon" : ""}`}><span className="k">Next meeting</span>
            <span>
              {nextMtg ? (
                <>
                  <b className={soon ? "soon-ink" : undefined}>{mtgDate(nextMtg)} · {nextMtg.time}</b>
                  {countdown && <span className="muted"> · {countdown}</span>}
                  <br />
                  <span className="muted">{nextMtg.committee}</span>
                  {nextMtg.agendaUrl && <> · <a href={nextMtg.agendaUrl} target="_blank" rel="noopener noreferrer">📄 Agenda</a></>}
                  {!nextMtg.agendaUrl && nextMtg.meetingUrl && <> · <span className="muted" style={{ fontStyle: "italic" }}>agenda not posted yet</span></>}
                  {nextMtg.meetingUrl && <> · <a href={nextMtg.meetingUrl} target="_blank" rel="noopener noreferrer">▶ Watch live</a></>}
                </>
              ) : next ? (
                // thin Bill_Tracker fallback (calendar still loading, or its rows had no agenda hit)
                <>{next.committee || "Committee"} <span className="muted">— {formatDate(next.date, "date", STATE.timezone) || next.date}</span></>
              ) : bill.unreadable.includes("upcoming") ? (
                <span className="muted">Could not be read</span>
              ) : error && !cal ? (
                <LoadFailed onRetry={retry} />   // "None scheduled" would be a claim we can't make
              ) : STATE.features.calendar && !cal ? (
                <span className="muted">Loading…</span>
              ) : (
                <span className="muted">None scheduled</span>
              )}
            </span></div>
  );
}

// Co-patrons, grouped by LIS's own role label (verbatim, in the order LIS lists them — chief co-patrons
// come first there). Long lists (a commending resolution can carry 140+) show the first few and fold the
// rest behind a plain disclosure. null = the source was unavailable: say so, never "none".
const COPATRON_PREVIEW = 6;
export function Copatrons({ list }: { list: Bill["copatrons"] }) {
  const [open, setOpen] = useState(false);
  if (list === null) return <span className="muted">not available right now</span>;
  if (list.length === 0) return <span className="muted">No co-patrons</span>;
  const groups: { role: string; names: { name: string; id: string }[] }[] = [];
  for (const c of list) {
    const g = groups.find((x) => x.role === c.role);
    const who = { name: c.name, id: c.memberId ?? "" };
    if (g) g.names.push(who); else groups.push({ role: c.role, names: [who] });
  }
  let budget = open ? Infinity : COPATRON_PREVIEW;
  return (
    <span className="copatrons">
      {groups.map((g) => {
        if (budget <= 0) return null;
        const shown = g.names.slice(0, budget);
        budget -= shown.length;
        // "2 of 4" while truncated, so the count never claims names that are not on screen (Gemini #239)
        const count = shown.length < g.names.length ? `${shown.length} of ${g.names.length}` : `${g.names.length}`;
        return (
          <span key={g.role} className="cp-group">
            <span className="muted">{(g.role || "Patron").replace(/_/g, " ")} ({count}): </span>{shown.map((w, i) => <span key={`${w.id}-${i}`}>{i > 0 && ", "}<CopatronName id={w.id} name={w.name} /></span>)}
          </span>
        );
      })}
      {list.length > COPATRON_PREVIEW && (
        <button type="button" className="gtoggle" onClick={() => setOpen(!open)}>
          {open ? "show fewer" : `show all ${list.length}`}
        </button>
      )}
    </span>
  );
}

// LIS's own summary (staff-written, not ours). CLOSED by default (owner 2026-09-28): the catchline under the bill
// number is already the short summary, so the full text is one tap away rather than on the card. It is fetched
// only when first opened, so a card that is never expanded costs no request. Three states, never merged:
// loading, "no summary from LIS", "not available right now".
export function Summary({ bill, sessionCode, lisUrl }: { bill: string; sessionCode: string; lisUrl: string }) {
  const [res, setRes] = useState<SummaryResult | undefined>(undefined);
  const feed = useFeedOrAway();
  const [opened, setOpened] = useState(false);
  const [showOthers, setShowOthers] = useState(false);
  useEffect(() => {
    if (!opened) return;
    // Keyed by bill at the call site, so a new bill remounts with fresh state (no reset-in-effect).
    let alive = true;
    loadSummary(sessionCode, bill, feed).then((r) => { if (alive) setRes(r); });
    return () => { alive = false; };
  }, [bill, sessionCode, opened, feed]);

  let body;
  if (res === undefined) body = <p className="muted sum-text">Loading summary…</p>;
  else if (res.status === "unavailable") body = <p className="muted sum-text">Summary not available right now.</p>;
  else if (res.status === "none") body = <p className="muted sum-text">{SOURCE} has no summary for this bill.</p>;
  else {
    body = (
      <>
        <div className="muted sum-label">{typeLabel(res.latest.type)}</div>
        <p className="sum-text">{res.latest.text}</p>
        {res.others.length > 0 && (
          <button type="button" className="gtoggle" onClick={() => setShowOthers(!showOthers)}>
            {showOthers ? "hide earlier versions" : `earlier versions (${res.others.length})`}
          </button>
        )}
        {showOthers && res.others.map((o: SummaryVersion, i: number) => (
          <div key={i} className="sum-other">
            <div className="muted sum-label">{typeLabel(o.type)}</div>
            <p className="sum-text">{o.text}</p>
          </div>
        ))}
      </>
    );
  }
  return (
    <details className="sum" onToggle={(e) => { if ((e.currentTarget as HTMLDetailsElement).open) setOpened(true); }}>
      <summary>Full summary</summary>
      <div className="sum-body">
        {body}
        <a href={lisUrl} target="_blank" rel="noopener noreferrer">Full bill text on {SOURCE} ↗</a>
      </div>
    </details>
  );
}
