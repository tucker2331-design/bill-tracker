import { useEffect, useMemo, useRef, useState } from "react";
import type { Bill, BillData } from "./data/types";
import { loadBillData } from "./data/gviz";
import { loadCalendarFreshness, invalidateCalendar } from "./data/calendar";
import { fetchBillStamp, fetchCalendarStamp } from "./data/refresh";
import { RECOVER_WAITS_S } from "./data/retry";
import { startLive, bumpLive } from "./state/live";
import { startReleaseWatch } from "./state/release";
import { afterFullRead, stampMoved } from "./data/refresh_rules";
import { openStars, useStarred } from "./state/tracking";
import { useBillFilter } from "./state/filter";
import { ScopeSwitch, TrustHeader } from "./components/common";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { RefreshNotice } from "./components/RefreshNotice";
import { SignIn } from "./components/SignIn";
import { SignInGate } from "./components/SignInGate";
import { TeamGate } from "./components/TeamGate";
import { useTeamRole } from "./state/teamRole";
import { FirstRun } from "./components/FirstRun";
import { showFirstRun } from "./state/profile";
import { apiFetch, useIdentity } from "./state/auth";
import { BillCard } from "./components/BillCard";
import { Landing } from "./views/Landing";
import { Calendar } from "./views/Calendar";
import { Search } from "./views/Search";
import { Health } from "./views/Health";
import { WarRoom } from "./views/WarRoom";
import { WarRoomBill } from "./views/WarRoomBill";
import { LegislatorList } from "./views/Legislator";
import { LegislatorV6 } from "./views/LegislatorV6";
import { Team } from "./views/Team";
import { APP_NAME } from "./config";
import { STATE } from "./states";
import { useRoute, navigate, backTarget, BILL_PARENT, tabPath, linkProps, detailPath, tabOf, type TabId } from "./state/router";

// Freshness-gate cadence: poll the two ~22-byte stamp cells this often (and on window-focus). Well under any
// worker cadence, and cheap enough that an idle off-season tab costs a few bytes a minute. (auto_refresh doc)
const POLL_MS = 90_000;
// A full read that comes back OLDER than the stamp that triggered it is asked again on the next poll, this many
// times, before the gate gives up and accepts it (so a stamp that can never match cannot re-download forever).
const STALE_READ_RETRIES = 3;

// No standalone Timeline tab — the timeline lives on the landing (owner, 2026-06-23: redundant).
// Tab identity now comes from the URL (state/router.ts) rather than useState — every tab is linkable.
// A state's site offers only the screens its config turns on (web/src/states/) — a hidden tab is not linked, and its
// URL falls back to Today.
const TABS: { id: TabId; label: string }[] = ([
  { id: "today", label: "Today" },
  { id: "calendar", label: "Calendar" },
  { id: "search", label: "Search" },
  { id: "warroom", label: "War Room" },
  { id: "health", label: "Health" },
  { id: "team", label: "Team" },
] as { id: TabId; label: string }[]).filter((t) =>
  (t.id !== "calendar" || STATE.features.calendar) && (t.id !== "warroom" || STATE.features.warroom));

// The gate sits OUTSIDE everything that loads data (owner 2026-09-28: the whole app is private). AppMain — and so
// every sheet read — mounts only once someone is signed in; signing out unmounts it. Every read now goes through
// the Worker (/api/sheet), which checks the sign-in AND the team list, so this is the front door AND the lock.
export default function App() {
  return <SignInGate><TeamGate><AppMain /></TeamGate></SignInGate>;
}

/** A typed or shared address may say "hb 1"; bill ids are written HB1. */
const asBillId = (raw: string) => raw.replace(/\s+/g, "").toUpperCase();

function AppMain() {
  const [data, setData] = useState<BillData | null>(null);
  const [error, setError] = useState<string | null>(null);
  // true while the approved legislator page is on screen (it brings its own layout; views/LegislatorV6.tsx)
  const [bare, setBare] = useState(false);
  const [route] = useRoute();
  // The tab is derived from the route. A detail/list route keeps the surrounding chrome on its parent tab so
  // the nav never blanks out while a bill card is open; a War Room bill page lights the War Room tab.
  const routeTab: TabId = tabOf(route);
  // The Team tab is for admins and owners only (the server enforces it; this keeps it out of everyone else's nav).
  const role = useTeamRole();
  const tabs = TABS.filter((t) => t.id !== "team" || role === "owner" || role === "admin");
  const tab: TabId = tabs.some((t) => t.id === routeTab) ? routeTab : "today";
  const warRoomBill = route.kind === "warroom_bill" && STATE.features.warroom ? asBillId(route.id) : null;
  // A legislator page (/legislators/X) or the member directory (/legislators). Both light the War Room tab (tabOf) but
  // replace its list, the way a War Room bill page does.
  const member = route.kind === "detail" && route.entity === "legislators" ? route.id : null;
  const memberList = route.kind === "list" && route.entity === "legislators";
  const billId = route.kind === "detail" && route.entity === "bills" ? asBillId(route.id) : null;
  // `selected` is DERIVED from the route, not stored. Two sources of truth for "which bill is open" would
  // drift the moment someone used Back, and the card would outlive its URL.
  const selected: Bill | null =
    billId && data ? data.bills.find((b) => b.bill === billId) ?? null : null;
  // Closing the bill does what its back link says: back to the page it was opened from, or Search for a shared link.
  const closeBill = () => { const t = backTarget(BILL_PARENT); if (t.history) window.history.back(); else navigate(t.href); };
  // The calendar subsystem's own freshness (Sheet1!AA1) — undefined until loaded, null when unreadable.
  // Surfaced in the top trust header next to the bill clock so the two feeds' cadences read cohesively.
  const [calendarAsOf, setCalendarAsOf] = useState<Date | null | undefined>(undefined);
  // Calendar refresh signal: the calendar payload is cached module-side and consumed by three components
  // (Landing, its CalendarSliver, and the Calendar tab). Bumping this after invalidateCalendar() makes each
  // re-run its loadCalendar() effect and pick up the new data — without threading the payload through App.
  const [calRefresh, setCalRefresh] = useState(0);
  // Transient "why did this just change" notice (owner 2026-07-10). token bumps per refresh so the notice
  // re-mounts and re-times; label says which feed moved. NOT a persistent freshness readout — that's the header.
  const [refresh, setRefresh] = useState<{ token: number; label: string }>({ token: 0, label: "" });
  const starred = useStarred();
  const identity = useIdentity();
  // undefined = not asked yet · null = signed in with NO profile (show first-run) · object = has one.
  // Three states, not two: "we have not checked" must never look like "they have no profile", or the form
  // flashes on every load for people who already filled it in.
  // Keyed by WHO it was read for, and derived: a sign-out (or a different person) reads as "not asked" without a
  // setState inside the effect (react-hooks/set-state-in-effect).
  const [profileFor, setProfileFor] = useState<{ email: string; profile: Record<string, unknown> | null } | null>(null);
  const profile = identity && profileFor?.email === identity.email ? profileFor.profile : undefined;
  const setProfile = (p: Record<string, unknown> | null | undefined) =>
    setProfileFor(identity && p !== undefined ? { email: identity.email, profile: p } : null);

  useEffect(() => {
    if (!identity) return;                               // signed out => profile derives to "not asked"
    const email = identity.email;
    let alive = true;
    apiFetch("/api/me")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d) => { if (alive) setProfileFor({ email, profile: d?.profile ?? null }); })
      // Surfaced, never swallowed. On failure we leave it `undefined` so the form does NOT appear -- showing
      // it after a failed read would ask a user to re-enter a profile they may already have.
      .catch((e) => { console.error("profile load failed:", e); if (alive) setProfileFor(null); });
    return () => { alive = false; };
  }, [identity]);

  // The last-seen freshness STAMPS. These hold the RAW cell strings ONLY (never a Date round-trip): the poll
  // compares them against the raw cells it re-reads, so any formatting difference (e.g. "…54Z" vs a Date's
  // "…54.000Z") would read as a phantom change. Refs, not state — the poll reads them without re-subscribing.
  const billStamp = useRef<string>("");
  const calStamp = useRef<string>("");
  const staleReads = useRef(0);

  // Every other copy on the page (team positions, contact log, War Room calls, roster, Health) re-reads on the
  // signals in state/live.ts; the timers start once someone is signed in and this component is mounted.
  useEffect(() => startLive(), []);
  useEffect(() => startReleaseWatch(), []);

  useEffect(() => {
    let alive = true;
    // The bill stamp is seeded from the data actually ON SCREEN (its first row's stamp), not from a separate read
    // of the stamp cell: if this first full read is an older copy than the cell, the first poll then sees the
    // difference and reads again, instead of the tab sitting on the older copy until the next worker cycle.
    // A failed first read keeps trying while the tab is open, and at once on coming back to it (audit #211): the
    // freshness poll below only ever refreshes data that is already on screen, so nothing else would recover it.
    let tries = 0, busy = false, done = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const first = async () => {
      if (!alive || busy || done) return;
      busy = true;
      clearTimeout(timer);
      try {
        const d = await loadBillData();
        if (!alive) return;
        done = true;
        openStars(d.sessionCode, d.bills);   // before the list shows, so no page flashes another session's stars
        setData(d); setError(null);
        if (d.firstRowStamp) billStamp.current = d.firstRowStamp;
      } catch (e) {
        if (!alive) return;
        setError(String((e as Error)?.message || e));
        timer = setTimeout(() => { void first(); }, 1000 * RECOVER_WAITS_S[Math.min(tries++, RECOVER_WAITS_S.length - 1)]);
      } finally {
        busy = false;
      }
    };
    const now = () => { if (document.visibilityState === "visible" && tries > 0) void first(); };
    window.addEventListener("online", now); window.addEventListener("focus", now);
    void first();
    // Non-blocking: a lightweight AA1 read; failure just leaves the calendar clock "unknown" (never blocks).
    // loadCalendarFreshness() already resolves to null on error, but keep a defensive, OBSERVABLE catch —
    // never a silent swallow (Standard #4 / Qodo): log before falling back to "unknown".
    // No calendar on this state's site → no calendar clock (and no read of a Sheet1 tab that does not exist there).
    if (STATE.features.calendar) loadCalendarFreshness()
      .then((d) => { if (alive) setCalendarAsOf(d); })
      .catch((e) => { console.warn("calendar freshness load failed; header clock shows 'unknown'", e); if (alive) setCalendarAsOf(null); });
    // Seed the stamp refs from the SAME raw cells the poll reads, so the first comparison is like-for-like.
    fetchBillStamp().then((s) => { if (alive && s && !billStamp.current) billStamp.current = s; }).catch(() => {});
    if (STATE.features.calendar) fetchCalendarStamp().then((s) => { if (alive && s) calStamp.current = s; }).catch(() => {});
    return () => { alive = false; clearTimeout(timer); window.removeEventListener("online", now); window.removeEventListener("focus", now); };
  }, []);

  // ── Freshness-gated background refresh (docs/ideas/auto_refresh_on_new_data) ──
  // Poll the two cheap stamp cells on an interval AND whenever the tab regains focus. Only when a stamp has
  // ACTUALLY advanced do we pay for the full re-fetch. A blank read ("") is "unknown" and never triggers a
  // refresh — a transient blip can miss an update but can never invent one.
  useEffect(() => {
    let alive = true;
    let running = false;
    const check = async () => {
      if (!alive || running || document.visibilityState === "hidden") return;
      running = true;
      try {
        const [bs, cs] = await Promise.all([fetchBillStamp(),
          STATE.features.calendar ? fetchCalendarStamp() : Promise.resolve("")]);   // "" = unknown, never a change
        if (!alive) return;
        const billMoved = stampMoved(bs, billStamp.current);
        const prevBill = billStamp.current;
        const calMoved = stampMoved(cs, calStamp.current);
        // Adopt the new RAW stamps immediately (before the slow re-fetch) so a second poll mid-refetch doesn't
        // re-trigger. The refs stay raw-only — never overwritten with a Date round-trip.
        if (bs) billStamp.current = bs;
        if (cs) calStamp.current = cs;
        // The calendar first: it is a cheap invalidate, and a failed bill read below must not skip it.
        if (calMoved) {
          invalidateCalendar();
          setCalRefresh((n) => n + 1);
          loadCalendarFreshness().then((d) => { if (alive) setCalendarAsOf(d); }).catch(() => {});
        }
        let billFresh = billMoved;
        if (billMoved) {
          let d: BillData;
          try { d = await loadBillData(); }
          catch (e) {
            // A failed full read must not leave the new stamp held: that would skip this cycle until the NEXT one
            // (hours). Put the old stamp back so the next poll asks again.
            billStamp.current = prevBill;
            throw e;
          }
          if (!alive) return;
          openStars(d.sessionCode, d.bills);
          setData(d);
          // Confirm before advancing (reasoning doctrine): is this full read the cycle the stamp announced?
          // An older copy keeps the old stamp and is asked again next poll (data/refresh_rules.ts).
          const r = afterFullRead(prevBill, bs, d.firstRowStamp, staleReads.current, STALE_READ_RETRIES);
          billStamp.current = r.stamp;
          staleReads.current = r.staleReads;
          billFresh = r.fresh;
          if (r.note) console.warn(r.note);
        }
        if (billFresh || calMoved) {
          bumpLive("feed");   // the War Room calls, roster and Health re-read too (state/live.ts)
          const label = billFresh && calMoved ? "Updated with the latest bill & calendar data"
            : billFresh ? "Updated with the latest bill data"
            : "Updated with the latest calendar data";
          setRefresh((r) => ({ token: r.token + 1, label }));
        }
      } catch (e) {
        console.warn("freshness poll failed; will retry next tick", e);
      } finally {
        running = false;
      }
    };
    const id = setInterval(check, POLL_MS);
    const onFocus = () => { void check(); };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => { alive = false; clearInterval(id); window.removeEventListener("focus", onFocus); document.removeEventListener("visibilitychange", onFocus); };
  }, []);

  // the site-wide filter (the Tracking/All switch, state/filter.ts): Today and Search get the bills it keeps
  const filter = useBillFilter(data?.sessionCode ?? "");
  const visible = useMemo(
    () => (data ? (filter.active ? data.bills.filter((b) => filter.keep(b.bill)) : data.bills) : []),
    [data, filter]
  );

  // Opening a bill pushes /bills/:number so the card is linkable and Back closes it. The card itself stays
  // a modal — this changes the URL, not the interaction.
  const open = (b: Bill) => navigate(detailPath("bills", b.bill));

  return (
    <div className="app">
      {/* one sticky container so the nav never overlaps a wrapped topbar (no hard-coded offset) */}
      <div className="appheader">
        <header className="topbar">
          <div className="brand">{APP_NAME}</div>
          <ScopeSwitch />
          <div className="spacer" />
          {data && <TrustHeader dataAsOf={data.dataAsOf} calendarAsOf={calendarAsOf} completeness={data.completeness}
            tracked={data.bills.reduce((n, b) => n + (starred.has(b.bill) ? 1 : 0), 0)} />}
          <SignIn />
        </header>

        <nav className="nav">
          {tabs.map((t) => (
            <a key={t.id} className={tab === t.id ? "active" : ""} {...linkProps(tabPath(t.id))}>
              {t.label}
            </a>
          ))}
        </nav>
      </div>

      {/* Calendar needs the wider container (7 day columns + month picker); see `.main-wide` in index.css. */}
      {/* The approved legislator page brings its own <main> layout (LegislatorV6), so the site's main adds none. */}
      <main className={tab === "calendar" ? "main main-wide" : member && bare ? "main main-bare" : "main"}>
        {/* Team does not need the bill data: an admin can manage access even when the sheet read is failing. */}
        {tab === "team" && <ErrorBoundary resetKey="team"><Team /></ErrorBoundary>}
        {tab !== "team" && error && <p className="center-msg" style={{ color: "var(--stale)" }}>
          Couldn't load data: {error}<br /><span className="muted">{STATE.name}'s data sheet must be readable by the site.</span>
        </p>}
        {tab !== "team" && !data && !error && <p className="center-msg">Loading {STATE.legislatureName}…</p>}
        {tab !== "team" && data && (
          <ErrorBoundary resetKey={warRoomBill ? `warroom/${warRoomBill}` : member ? `legislators/${member}` : memberList ? "legislators" : tab}>
            {tab === "today" && <Landing bills={visible} onOpen={open} calRefresh={calRefresh} sessionCode={data.sessionCode} />}
            {/* Calendar reads the calendar subsystem (Sheet1) and scopes itself via the global switch,
                so it gets the FULL bill set for the agenda→card lookup, not the pre-scoped `visible`. */}
            {tab === "calendar" && <Calendar bills={data.bills} sessionCode={data.sessionCode} onOpen={open} calRefresh={calRefresh} />}
            {billId && !selected && <p className="center-msg">{billId} is not in this session's bill list.</p>}
            {tab === "search" && <Search bills={visible} onOpen={open} />}
            {tab === "warroom" && !warRoomBill && !member && !memberList && <WarRoom bills={data.bills} sessionCode={data.sessionCode} />}
            {warRoomBill && <WarRoomBill id={warRoomBill} bills={data.bills} sessionCode={data.sessionCode} />}
            {member && <LegislatorV6 key={member} id={member} bills={data.bills} onBare={setBare} />}
            {memberList && <LegislatorList bills={data.bills} />}
            {tab === "health" && <Health completeness={data.completeness} dataAsOf={data.dataAsOf} unrecognisedOutcomes={data.unrecognisedOutcomes} />}
          </ErrorBoundary>
        )}
      </main>

      {identity && showFirstRun(true, profile) && (
        <FirstRun profile={profile ?? null} onDone={(p) => setProfile(p)} />
      )}

      {selected && data && (
        <BillCard bill={selected} sessionCode={data.sessionCode} onClose={closeBill} />
      )}

      {/* Transient "why did this just change" cue after a background refresh — self-dismisses.
          key={token} remounts it per refresh so each notice restarts its fade cleanly. */}
      <RefreshNotice key={refresh.token} token={refresh.token} label={refresh.label} />
    </div>
  );
}
