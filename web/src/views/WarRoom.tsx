// The War Room list — your tracked bills, one card each, grouped by when they are next heard (v9, owner-approved
// 2026-10-27; built 2026-10-29). Each card answers four questions at a glance: where is it, when is it heard next,
// how is that room called to vote, what has my team done.
//
// Sources, and nothing else: status / where / next hearing / last action = LIS (the same fields as the bill page);
// the member bar = the served calls (frozen arm C, private War_Room_Calls tab — a call only at |p-.5| >= .31,
// otherwise "can't call"); position and contacts = your team's own entries (#241 / #243). A bill with no served
// calls shows "can't call", never a guess. Grey by default; accent = times / links; amber = carried over;
// red = dead / vetoed. State is small-caps text.
// A state with no vote model (STATE.features.predictions false — PA) gets the same list with the member bar, its key
// and the call-based order hidden: calls are never fetched, every group keeps bill-number order.
// SCOPE (owner 2026-11-01: "follow the switch"): Tracking = your starred bills; All = every bill, in the same
// groups, 50 per group at a time. In All a card shows the position (one bulk read) but not the contact count —
// that would be one request per card; the count is on the bill page.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { Bill } from "../data/types";
import { warRoomBillPath, linkProps } from "../state/router";
import { PositionTag } from "../components/PositionControl";
import { loadContacts, type ContactsResult } from "../state/contacts";
import { useLive, useFeedOrAway } from "../state/live";
import { formatDate, legislativeDay } from "../data/dates";
import { FILTER_LABEL, POSITION_FILTERS, type PositionFilter, type PositionsStatus } from "../state/positions";
import { useBillFilter, filterWords, filterMeetings } from "../state/filter";
import { loadCalendar, type Meeting } from "../data/calendar";
import { BillCardStart } from "../components/BillView";
import { SourcesFoot } from "../components/Sources";
import { SOURCES } from "../data/sources";
import { SOURCE } from "../config";
import { STATE, chamberLabel, billLabel } from "../states";
import {
  loadCalls, callsFor, laneBills, dayCount, daySlots, dateKeyOf, type CallsLoad,
  testWords, memberList, listsAge, type MemberList,
} from "../data/warroom";

const shortDate = (key: string) => formatDate(key, "date", STATE.timezone);

const PAGE = 50;   // All: cards per group before "Show more" (no group is ever cut silently)
// why the position choices are off (the same words as the bill page's position control)
const POS_WHY: Record<PositionsStatus, string> = {
  ready: "",
  signed_out: "Sign in to filter by your team's position.",
  not_member: "Your account isn't on this team's list.",
  not_configured: "Team positions aren't set up yet.",
  loading: "Loading your team's positions…",
  error: "Your team's positions couldn't be read; try again shortly.",
};

export function WarRoom({ bills, sessionCode }: { bills: Bill[]; sessionCode: string }) {
  const [calls, setCalls] = useState<CallsLoad | undefined>(undefined);
  const [stance, setStance] = useState<PositionFilter>("all");
  const filter = useBillFilter(sessionCode, stance);
  const all = filter.scope === "full";
  const [shown, setShown] = useState<Record<string, number>>({});
  const [showDecided, setShowDecided] = useState(false);
  const [day, setDay] = useState<string | null>(null);   // a clicked day in the week strip: its timeline replaces the lanes
  const predictions = STATE.features.predictions;
  const feed = useFeedOrAway();   // a new worker cycle, or back after being away: ask again (state/live.ts)
  useEffect(() => {
    if (!predictions) return;   // no model for this state: nothing to read, the bar is not drawn
    let alive = true; loadCalls(feed).then((r) => { if (alive) setCalls(r); }); return () => { alive = false; };
  }, [predictions, feed]);
  // the week strip and a day's meetings: the same schedule the Calendar reads, through the same filter
  const [cal, setCal] = useState<{ byDay: Map<string, Meeting[]> } | { error: string } | null>(null);
  useEffect(() => {
    if (!STATE.features.calendar) return;
    let alive = true;
    loadCalendar().then((d) => { if (alive) setCal({ byDay: d.byDay }); }).catch((e) => { if (alive) setCal({ error: String(e?.message || e) }); });
    return () => { alive = false; };
  }, [feed]);

  const today = legislativeDay(new Date(), STATE.timezone);
  const ours = useMemo(() => (filter.active ? bills.filter((b) => filter.keep(b.bill)) : bills), [bills, filter]);
  const byBill = calls?.status === "ok" ? calls.byBill : null;
  const lanes = useMemo(() => laneBills(ours.map((b) => ({ bill: b.bill, chamber: b.chamber, outcome: b.outcome, next: b.upcoming[0]?.date ?? "",
    calls: byBill ? callsFor(byBill, b.bill, sessionCode) : null })), today), [ours, byBill, sessionCode, today]);
  const billOf = useMemo(() => new Map(bills.map((b) => [b.bill, b])), [bills]);
  const week = Array.from({ length: 7 }, (_, i) => { const d = new Date(`${today}T12:00:00Z`); d.setUTCDate(d.getUTCDate() + i); return d.toISOString().slice(0, 10); });
  const shownDays = useMemo(() => (cal && "byDay" in cal ? filterMeetings(cal.byDay, filter) : null), [cal, filter]);

  if (filter.scope === "tracking" && !bills.some((b) => filter.starred.has(b.bill))) {
    return <p className="center-msg">No bills tracked yet. Star a bill in Search or Today and it appears here,
      or switch to <b>All</b> at the top to see every bill.</p>;
  }

  const listOf = (b: Bill) => (predictions && calls ? memberList(calls, b, sessionCode, shortDate) : null);
  const age = predictions && calls ? listsAge(calls, sessionCode, Date.now(), shortDate) : "";
  const cards = (key: string, items: { bill: string }[]) => {
    const n = all ? (shown[key] ?? PAGE) : items.length;
    return (
      <>
        <div className="wl-cards two">
          {items.slice(0, n).map(({ bill }) =>
            <Card key={bill} b={billOf.get(bill)!} list={listOf(billOf.get(bill)!)} sessionCode={sessionCode} predictions={predictions} contacts={!all} />)}
        </div>
        {items.length > n && (
          <button type="button" className="wl-more" onClick={() => setShown((s) => ({ ...s, [key]: n + PAGE }))}>
            Show {Math.min(PAGE, items.length - n)} more of {(items.length - n).toLocaleString()}
          </button>
        )}
      </>
    );
  };
  const live = lanes.House.set.length + lanes.House.none.length + lanes.Senate.set.length + lanes.Senate.none.length + lanes.other.length;
  const sum = calls?.status === "ok" ? calls.summary : null;

  return (
    <div className="wl">
      <div className="wl-head">
        <span className="seg" role="group" aria-label="Filter by your position">
          {POSITION_FILTERS.map((k) => {
            // a position choice needs the team's positions; until they are read it can't filter, so it can't look chosen
            const off = k !== "all" && filter.positions !== "ready";
            const on = !off && filter.stance === k;
            return (
              <button key={k} type="button" className={on ? "on" : ""} aria-pressed={on} disabled={off}
                onClick={() => setStance(k)}>{FILTER_LABEL[k]}</button>
            );
          })}
        </span>
        {filter.positions !== "ready" && <span className="muted wl-pos-why">{POS_WHY[filter.positions]}</span>}
      </div>

      {age && <p className="wl-cal-err">{age}</p>}

      {STATE.features.calendar && <>
      <div className="wl-grp"><span>This week · {filterWords(filter)}</span>
        <span className="n">{shownDays ? (() => { const t = dayCount(week.flatMap((k) => shownDays.get(k) ?? []));
          return `${t.bills.length.toLocaleString()} bill${t.bills.length === 1 ? "" : "s"} in ${t.meetings} meeting${t.meetings === 1 ? "" : "s"}`; })() : ""}</span></div>
      {cal && "error" in cal ? <p className="wl-cal-err">The schedule could not be read ({cal.error}); the Calendar tab says more.</p> : (
      <div className="wl-week">
        {week.map((k) => {
          const ms = shownDays?.get(k) ?? [];
          const c = dayCount(ms);
          // All with Any: count the day and name only your tracked bills; with the filter narrowing, name what it keeps
          const named = filter.active ? c.bills : c.bills.filter((b) => filter.starred.has(b));
          const label = formatDate(k, "weekday", STATE.timezone);
          return (
            <button key={k} type="button" className={"wl-wd" + (day === k ? " picked" : "")} aria-pressed={day === k}
              disabled={!shownDays} onClick={() => setDay(day === k ? null : k)}>
              <b>{label}</b>
              {!shownDays ? <span className="cnt none">…</span> : c.meetings
                ? <span className="cnt">{c.bills.length} bill{c.bills.length === 1 ? "" : "s"} · {c.meetings} meeting{c.meetings === 1 ? "" : "s"}</span>
                : <span className="cnt none">no hearings</span>}
              {named.length > 0 && !filter.active && <span className="star">your bills</span>}
              {named.slice(0, 4).map((n) => <span key={n} className="hit">{billLabel(n)}</span>)}
              {named.length > 4 && <span className="star">+{named.length - 4} more</span>}
            </button>
          );
        })}
      </div>
      )}
      </>}
      {day && shownDays ? (
        <DayTimeline dateKey={day} meetings={shownDays.get(day) ?? []} onBack={() => setDay(null)}
          card={(bill) => { const b = billOf.get(bill);
            return b ? <Card key={bill} b={b} list={listOf(b)} sessionCode={sessionCode} predictions={predictions} contacts={!all} />
              : <div key={bill} className="wl-card"><b>{billLabel(bill)}</b> <span className="muted">is on this agenda but not in this session's bill list</span></div>; }}
          emptyWords={filter.active ? `none of ${filterWords(filter)}` : "no hearings"} />
      ) : <>
      <div className="lanes">
        {(["House", "Senate"] as const).map((ch) => (
          <section key={ch} className="lane">
            <div className="lane-h"><span>{chamberLabel(ch)}</span><span className="n">{(() => { const n = lanes[ch].set.length + lanes[ch].none.length; return `${n.toLocaleString()} bill${n === 1 ? "" : "s"}`; })()}</span></div>
            {lanes[ch].set.length > 0 && <><div className="lane-sub"><span>Hearing set</span><span className="n">{lanes[ch].set.length}</span></div>{cards(`${ch}-set`, lanes[ch].set)}</>}
            {lanes[ch].none.length > 0 && <><div className="lane-sub"><span>No hearing yet</span><span className="n">{lanes[ch].none.length}</span></div>{cards(`${ch}-none`, lanes[ch].none)}</>}
            {!lanes[ch].set.length && !lanes[ch].none.length && <p className="muted lane-empty">No live {chamberLabel(ch)} bills {filter.active ? `in ${filterWords(filter)}` : ""}.</p>}
          </section>
        ))}
      </div>
      {lanes.other.length > 0 && <section><div className="lane-sub"><span>Chamber not given</span><span className="n">{lanes.other.length}</span></div>{cards("other", lanes.other)}</section>}
      {!live && !lanes.decided.length && <p className="center-msg">No bills match the filter at the top.</p>}

      {lanes.decided.length > 0 && (
        <section>
          <button type="button" className="wl-more dead-line" aria-expanded={showDecided} onClick={() => setShowDecided(!showDecided)}>
            Decided (signed, vetoed, dead or carried over) · {lanes.decided.length.toLocaleString()} · {showDecided ? "hide" : "show"}
          </button>
          {showDecided && cards("decided", lanes.decided)}
        </section>
      )}

      {predictions ? (
      <div className="wl-why">
        <b>Showing.</b> {filterWords(filter)[0].toUpperCase() + filterWords(filter).slice(1)} (the switch and position filter at the top), {all ? "50 per list at a time" : "every one"}. Each bill sits in the lane of the chamber it is in now.
        <br /><br /><b>Order.</b> Hearing set: by hearing date, earliest first; bills heard the same day, least likely to pass
        first (most called-yes votes still needed, then most called no, then most can't call). No hearing yet and Decided:
        bill-number order.
        <br /><br /><b>Where each card's facts come from.</b> Status, where it is, next hearing and last action: {SOURCE}.
        The week: the meeting schedule, each meeting with the bills it lists. Members: the vote model's calls for the
        room's first vote — {STATE.memberCalls.rule}
        {sum ? <> {testWords(sum)}</>
          : <> How often they were right could not be read.</>}
        {" "}Position and contacts: your team's own entries.
      </div>
      ) : (
      <div className="wl-why">
        <b>Showing.</b> {filterWords(filter)[0].toUpperCase() + filterWords(filter).slice(1)} (the switch and position filter at the top). Each bill sits in the lane of the chamber it is in now.
        <br /><br /><b>Order.</b> Hearing set: by hearing date, earliest first, then bill number. No hearing yet and Decided: bill-number order.
      </div>
      )}
      </>}
      <SourcesFoot items={[SOURCES.bills, SOURCES.members, ...(STATE.features.calendar ? [SOURCES.meetings] : []), SOURCES.team]} />
    </div>
  );
}

function Card({ b, list, sessionCode, predictions, contacts }: { b: Bill; list: MemberList | null; sessionCode: string; predictions: boolean; contacts: boolean }) {
  const next = b.upcoming[0];
  return (
    <a className="wl-card" {...linkProps(warRoomBillPath(b.bill))}>
      <div className="lc"><BillCardStart bill={b} inLink /></div>
      <dl className="kv">
        {next && <><dt>Next</dt><dd className="when">{shortDate(dateKeyOf(next.date)) || next.date}{next.committee ? ` · ${next.committee}` : ""}</dd></>}
        {predictions && b.outcome !== "signed" && b.outcome !== "vetoed" && <MemberBar list={list} />}
      </dl>
      <TeamRow bill={b.bill} sessionCode={sessionCode} contacts={contacts} />
    </a>
  );
}

// The member bar, labelled in the card itself (owner 2026-12-21: the colour key at the top was "very unobvious"):
// the Members line says how many yes votes the room needs; under it the bar, and under the bar each colour's own count.
// A bill with no list says why, and red means the trouble is ours; a list says whether it is a forecast or from before a vote.
function MemberBar({ list }: { list: MemberList | null }) {
  if (!list) return <><dt>Members</dt><dd>Loading…</dd></>;
  const c = list.calls;
  if (!c) return <><dt>Members</dt><dd className={list.bad ? "bad" : undefined}>{list.say}</dd></>;
  const tick = c.ballots ? (100 * c.yesNeeded) / c.ballots : 0;
  return (
    <>
      <dt>Members</dt><dd>needs {c.yesNeeded} yes of {c.ballots}{list.kind === "open" && STATE.memberCalls.cardNote}</dd>
      <dd className={list.bad ? "full bad" : "full"}>{list.say}</dd>
      <dd className="full">
        <span className="bar" aria-hidden="true">
          {c.calledYes > 0 && <i className="yes" style={{ flex: c.calledYes }} />}
          {c.calledNo > 0 && <i className="no" style={{ flex: c.calledNo }} />}
          {c.cantCall > 0 && <i className="cant" style={{ flex: c.cantCall }} />}
          <span className="need" style={{ left: `${tick}%` }} />
        </span>
        <span className="ml">
          <span className="lg"><i className="sw yes" />{c.calledYes} yes</span>{STATE.memberCalls.callsNo && <span className="lg"><i className="sw no" />{c.calledNo} no</span>}
          <span className="lg"><i className="sw cant" />{c.cantCall} can't call</span><span className="lg"><i className="sw tick" />needed</span>
        </span>
      </dd>
    </>
  );
}

// The team's own facts for the bill. An absence is set in words, not as a zero (P27 corollary).
function TeamRow({ bill, sessionCode, contacts: withContacts }: { bill: string; sessionCode: string; contacts: boolean }) {
  const [res, setRes] = useState<ContactsResult | undefined>(undefined);
  const live = useLive("team");
  useEffect(() => {
    if (!withContacts) return;   // All: no per-card request; the count is on the bill page
    let alive = true;
    loadContacts(sessionCode, bill).then((r) => { if (alive) setRes((prev) => (r.status !== "ok" && prev?.status === "ok" ? prev : r)); });
    return () => { alive = false; };
  }, [bill, sessionCode, withContacts, live]);
  if (!withContacts) return <div className="team"><PositionTag bill={bill} sessionCode={sessionCode} /><span>contacts on the bill page</span></div>;
  const contacts = res?.status === "ok" ? res.contacts : null;
  const lastOn = contacts && contacts.length ? contacts.map((c) => c.occurredOn).sort().slice(-1)[0] : "";
  return (
    <div className="team">
      <PositionTag bill={bill} sessionCode={sessionCode} />
      <span>{contacts === null ? (res ? "contacts unavailable" : "") : contacts.length
        ? `${contacts.length} contact${contacts.length === 1 ? "" : "s"} logged · last ${shortDate(lastOn)}`
        : "no contacts logged"}</span>
    </div>
  );
}

const FIRST = 4;   // a meeting's first cards; the rest behind "Show N more" so one long agenda can't bury the day (owner 2026-12-21)
const longDay = (k: string) => { const [y, m, d] = k.split("-").map(Number);
  return new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "long", month: "short", day: "numeric" }).format(Date.UTC(y, m - 1, d)); };

// A clicked day (owner design 2026-12-21, demo approved with option B): the page below the strip becomes that day's
// timeline, a thin hour rail on the left, House meetings left and Senate right, each meeting with its full cards.
// Two meetings of one chamber at the same hour stack, the second marked "also <time>". Bills run in bill-number order:
// LIS's docket lists them that way (all 88 meetings in the cached 2026 DOCKET.CSV) and no structural source gives the
// agenda's own order, so none is shown.
function DayTimeline({ dateKey, meetings, onBack, card, emptyWords }: { dateKey: string; meetings: Meeting[]; onBack: () => void;
  card: (bill: string) => ReactNode; emptyWords: string }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const slots = daySlots(meetings);
  const one = (m: Meeting, also: string) => {
    const key = `${m.committee}|${m.time}`;
    const all = open[key] || m.bills.length <= FIRST + 1;   // never fold away a single card
    const shown = all ? m.bills : m.bills.slice(0, FIRST);
    return (
      <div key={key} className="tl-mt">
        <div className="tl-mt-h"><span>{m.committee}{also && <span className="also"> also {also}</span>}</span>
          <span className="n">{m.bills.length} bill{m.bills.length === 1 ? "" : "s"} · bill-number order</span></div>
        <div className="wl-cards two">{shown.map((b) => card(b.bill))}</div>
        {!all && <button type="button" className="wl-more" onClick={() => setOpen((o) => ({ ...o, [key]: true }))}>
          Show {m.bills.length - FIRST} more</button>}
      </div>
    );
  };
  const cell = (ms: Meeting[], time: string, cls = "") => (
    <div className={"tl-cell" + cls}>{ms.map((m, i) => one(m, i ? time : ""))}</div>
  );
  return (
    <>
      <div className="tl-head"><span className="tl-day">{longDay(dateKey)}</span>
        <button type="button" className="tl-back" onClick={onBack}>‹ All bills</button></div>
      {!slots.length ? <p className="muted tl-none">{longDay(dateKey)}: {emptyWords}.</p> : <>
        <div className="tl-row tl-lanes"><div /><div className="lane-h"><span>{chamberLabel("House")}</span></div>
          <div className="lane-h"><span>{chamberLabel("Senate")}</span></div></div>
        {slots.map((s) => (
          <div key={s.time} className="tl-row">
            <div className="tl-time"><span>{s.time}</span></div>
            {s.both.length > 0 && cell(s.both, s.time, " both")}
            {(s.House.length > 0 || s.Senate.length > 0 || !s.both.length) && <>{cell(s.House, s.time, " tl-h")}{cell(s.Senate, s.time, " tl-s")}</>}
          </div>
        ))}
      </>}
    </>
  );
}
