// The legislator page — one member as a whole (owner 2026-11-16/17; v6 design 2026-12-17, artifact PZDNqxWPTBVFgJjD7z6aB4;
// built 2026-12-19: "implement the legislators page"). Reached by tapping a sponsor, co-sponsor or committee member.
//
// Built from what the product already publishes, and a design section with no source yet is OMITTED, not faked
// (the War Room bill page's rule):
//   Header        the Legislators tab (states/members.py): name, chamber, district, party, offices
//   Key numbers   this session's bills by Patron ID: carried, out of committee, passed their chamber, became law
//   Bills         carried and co-signed, each opening the bill's own page
//   Committees    the Committee_Roster tab, by member id (PA, CA, VA)
//   Who they work with   repeat co-signers both ways, by member id, with the usual-rate rule (legislators_rules.ts)
//   District      the census file for this state's chamber (LegislatorDistrict.tsx): map, facts, biggest differences
// Not yet: elections (PA results source is an owner call), our history (the contact log is kept per bill, not per
// member). docs/ideas/legislator_portfolio.md.
import { useEffect, useMemo, useState } from "react";
import type { Bill } from "../data/types";
import {
  billsOf, crossPartyBills, findMembers, idsOf, kOfN, loadLegislators, MIN_SHARED, originOf, partyName, pct, RATIO,
  repeatCosigners, seatsOf, sponsorsTheySign, type BillFilter, type Legislator as Member, type LegislatorsLoad, type Tie,
} from "../data/legislators";
import { loadRoster, type RosterLoad } from "../data/roster";
import { useFeedOrAway } from "../state/live";
import { detailPath, linkProps, listPath, tabPath, warRoomBillPath } from "../state/router";
import { STATE, chamberLabel } from "../states";
import { SOURCE } from "../config";
import { MemberName } from "../components/MemberName";
import { DistrictSection } from "./LegislatorDistrict";

const PREVIEW = 25;
const STAGE_ORDER = STATE.stages.filter((s) => !s.marker).map((s) => s.id);
export const CHAMBER_LABELS: Record<string, string> = { House: chamberLabel("House"), Senate: chamberLabel("Senate") };
const chamberName = (c: string) => (c === "House" || c === "Senate" ? chamberLabel(c) : c);
const billHref = (b: Bill) => (STATE.features.warroom ? warRoomBillPath(b.bill) : detailPath("bills", b.bill));

/** The member directory (Legislators tab), re-read when the feed ticks. Shared by the directory and the site search. */
export function useDirectory(): LegislatorsLoad | undefined {
  const [dir, setDir] = useState<LegislatorsLoad | undefined>(undefined);
  const feed = useFeedOrAway();
  useEffect(() => { let alive = true; loadLegislators(feed).then((r) => { if (alive) setDir(r); }); return () => { alive = false; }; }, [feed]);
  return dir;
}

function useRoster(): RosterLoad | undefined {
  const [res, setRes] = useState<RosterLoad | undefined>(undefined);
  const feed = useFeedOrAway();
  useEffect(() => {
    if (!STATE.features.committeeRoster) return;
    let alive = true; loadRoster(feed).then((r) => { if (alive) setRes(r); }); return () => { alive = false; };
  }, [feed]);
  return res;
}

/** A member the directory does not list, pieced together from the bills that name them (name only). */
function fromBills(id: string, bills: Bill[]): Member | null {
  for (const b of bills) {
    if (b.patronId === id) return blank(id, b.patron, b.chamber);
    const c = (b.copatrons ?? []).find((x) => x.memberId === id);
    if (c) return blank(id, c.name, "");
  }
  return null;
}
const blank = (id: string, name: string, chamber: string): Member =>
  ({ id, name, chamber, district: "", party: "", serving: false, offices: [], page: "", otherIds: [], email: null, chamberSince: null });

export function Legislator({ id, bills }: { id: string; bills: Bill[] }) {
  const dir = useDirectory();
  const roster = useRoster();
  const [filter, setFilter] = useState<BillFilter>("carried");
  const [all, setAll] = useState(false);
  const byId = useMemo(() => (dir?.status === "ok" ? dir.byId : new Map<string, Member>()), [dir]);
  const listed = byId.get(id) ?? null;
  const me = listed ?? fromBills(id, bills);
  const ids = useMemo(() => (me ? idsOf(me) : new Set<string>([id])), [me, id]);
  const mb = useMemo(() => billsOf(ids, bills, STATE.chambers, STAGE_ORDER), [ids, bills]);
  const ties = useMemo(() => (me && listed ? {
    signers: repeatCosigners(ids, me, bills, byId), sponsors: sponsorsTheySign(ids, bills, byId),
    cross: crossPartyBills(ids, me, bills, byId),
  } : null), [ids, me, listed, bills, byId]);
  const seats = useMemo(() => (roster?.status === "ok" ? seatsOf(ids, roster.byKey.values()) : []), [roster, ids]);

  const back = (
    <a className="wb-back" href={tabPath("warroom")}
       onClick={(e) => { if (window.history.length > 1) { e.preventDefault(); window.history.back(); } }}>‹ Back</a>
  );
  if (!dir) return <div className="lg"><nav className="wb-nav">{back}</nav><p className="center-msg">Loading…</p></div>;
  if (!me) {
    return (
      <div className="lg">
        <nav className="wb-nav">{back}<a className="lg-all" {...linkProps(listPath("legislators"))}>All legislators</a></nav>
        <p className="center-msg">No member with id {id} in this session's bills or member list.</p>
      </div>
    );
  }

  const lists: Record<BillFilter, Bill[]> = { carried: mb.carried, out: mb.out, passed: mb.passed, law: mb.law, cosigned: mb.cosigned };
  const shown = lists[filter];
  const n = mb.carried.length;
  const keys: { f: BillFilter; big: string; label: string }[] = [
    { f: "carried", big: n.toLocaleString(), label: n === 1 ? "bill carried this session" : "bills carried this session" },
    { f: "out", big: kOfN(mb.out.length, n), label: "out of committee" },
    { f: "passed", big: kOfN(mb.passed.length, n), label: `passed the chamber they started in` },
    { f: "law", big: kOfN(mb.law.length, n), label: "became law or were adopted" },
  ];
  const headline = [me.party && partyName(me.party), me.chamber && me.district && `${chamberName(me.chamber)} district ${me.district}`,
                    listed && !me.serving && "not serving now"].filter(Boolean).join(" · ");

  return (
    <div className="lg">
      <nav className="wb-nav">{back}<a className="lg-all" {...linkProps(listPath("legislators"))}>All legislators</a></nav>

      <div className="lg-hero">
        <header className="wb-title">
          <h1>{me.name || id}</h1>
          {headline && <p>{headline}</p>}
          {seats.length > 0 && (
            <p className="lg-sub">{seats.map((s) => `${s.role ? `${s.role}, ` : ""}${s.committee}`).join(" · ")}</p>
          )}
          {me.offices.length > 0 && (
            <p className="lg-sub lg-offices">
              {me.offices.map((o, i) => (
                <span key={i}><span className="lg-ok">{officeLabel(o.kind)}</span> {[o.address, o.phone].filter(Boolean).join(" · ")}</span>
              ))}
            </p>
          )}
          {me.page && <p className="lg-sub"><a href={me.page} target="_blank" rel="noopener noreferrer">Official page ↗</a></p>}
          {!listed && <p className="lg-sub muted">Not in the member list{dir.status === "ok" ? " yet" : " (unavailable right now)"}: name from the bills only.</p>}
        </header>
        <div className="lg-keys" aria-label="Key numbers">
          {keys.map((k) => (
            <button key={k.f} type="button" className={`lg-key${filter === k.f ? " on" : ""}`}
                    aria-pressed={filter === k.f} onClick={() => { setFilter(k.f); setAll(false); }}>
              <b>{k.big}</b><span>{k.label}</span>
            </button>
          ))}
        </div>
      </div>

      <DistrictSection me={me} directory={dir.status === "ok" ? dir.list : []} />

      <section className="lg-sec" aria-labelledby="lg-h-bills">
        <h2 id="lg-h-bills">Bills{seats.length > 0 ? " and committees" : ""}</h2>
        <div className={seats.length > 0 ? "lg-cols" : ""}>
          <div>
            <div className="lg-seg" role="group" aria-label="Which bills">
              {([["carried", "Carried"], ["out", "Out of committee"], ["passed", "Passed chamber"], ["law", "Law / adopted"],
                 ["cosigned", "Co-signed"]] as [BillFilter, string][]).map(([f, label]) => (
                <button key={f} type="button" className={filter === f ? "on" : ""} aria-pressed={filter === f}
                        onClick={() => { setFilter(f); setAll(false); }}>{label} <span className="muted">{lists[f].length}</span></button>
              ))}
            </div>
            {shown.length === 0 && <p className="muted lg-empty">None this session.</p>}
            <div className="lg-blist">
              {(all ? shown : shown.slice(0, PREVIEW)).map((b) => (
                <a key={b.bill} className="lg-bill" {...linkProps(billHref(b))}>
                  <span className="lg-bid">{b.bill}</span>
                  <span className="lg-bname"><span className="lg-btitle">{b.title || "—"}</span>
                    <span className="lg-blast">{b.statusLis || b.lastAction}
                      {filter === "cosigned" && b.patron ? <> · carried by <MemberName id={b.patronId} name={b.patron} inLink /></> : ""}</span></span>
                  <span className="lg-sc">{stageWord(b)}</span>
                </a>
              ))}
            </div>
            {shown.length > PREVIEW && (
              <button type="button" className="gtoggle" onClick={() => setAll(!all)}>
                {all ? "Show fewer" : `Show all ${shown.length.toLocaleString()}`}
              </button>
            )}
          </div>
          {STATE.features.committeeRoster && seats.length === 0 && roster !== undefined && (
            <p className="lg-foot">{roster.status === "ok" ? "No committee seats in the current committee lists."
                                                           : "Committee seats: the committee lists are unavailable right now."}</p>
          )}
          {seats.length > 0 && (
            <div>
              <h3 className="h">Committees</h3>
              {seats.map((s) => (
                <div key={`${s.chamber}-${s.committee}`} className="metarow lg-seat">
                  <span>{chamberName(s.chamber)} {s.committee}</span><span className="muted">{s.role || "Member"}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="lg-sec" aria-labelledby="lg-h-works">
        <h2 id="lg-h-works">Who they work with</h2>
        {!ties && <p className="muted">Needs the member list (parties), which is unavailable right now.</p>}
        {ties && (
          <>
            {ties.cross.n > 0 && (
              <p className="lg-sentence"><b>{kOfN(ties.cross.k, ties.cross.n)}</b> of their bills have a co-signer from another party.</p>
            )}
            <div className="lg-cols even">
              <TieList title="Who signs their bills" ties={ties.signers} byId={byId} bills={bills}
                       line={(t) => `signed ${kOfN(t.shared, t.of)} of their bills · usually ${pct(t.usual)} of other ${partyName(me.party) || ""} bills`} />
              <TieList title="Whose bills they sign" ties={ties.sponsors} byId={byId} bills={bills}
                       line={(t) => `${kOfN(t.shared, t.of)} of that member's bills · usually ${pct(t.usual)} of other ${partyName(byId.get(t.id)?.party ?? "") || ""} bills`} />
            </div>
            <p className="lg-foot">Listed only with at least {MIN_SHARED} shared bills this session and at least {RATIO}× their usual rate on
              comparable bills (same party's sponsors), so habitual signers of every bill are left out.</p>
          </>
        )}
      </section>

      <p className="lg-foot" style={{ marginTop: 40 }}>Bills, sponsors and votes: {STATE.sourceLongName}; members are matched by id, not by name.
        {dir.status === "ok" && <> Member details: {dir.source}.</>}
        {STATE.features.committeeRoster && <> Committee seats: {STATE.rosterSourceName || SOURCE}.</>}
        {me.district && <> District: Census ACS 2020–24 estimates and 2024 district maps; NCES and CMS for places.</>}
        {" "}Not shown yet: elections and your team's history with this member.</p>
    </div>
  );
}

function TieList({ title, ties, byId, bills, line }: { title: string; ties: Tie[]; byId: Map<string, Member>; bills: Bill[];
                                                       line: (t: Tie) => string }) {
  const [all, setAll] = useState(false);
  return (
    <div>
      <h3 className="h">{title} <span className="muted">· {ties.length}</span></h3>
      {ties.length === 0 && <p className="muted">No one meets the rule this session.</p>}
      {(all ? ties : ties.slice(0, 8)).map((t) => {
        const m = byId.get(t.id) ?? fromBills(t.id, bills);
        return (
          <div key={t.id} className="metarow lg-tie">
            <span><MemberName id={t.id} name={m?.name || t.id} />{m?.party ? <span className="muted"> {m.party}</span> : null}</span>
            <span className="muted">{line(t)}</span>
          </div>
        );
      })}
      {ties.length > 8 && <button type="button" className="gtoggle" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${ties.length}`}</button>}
    </div>
  );
}

const OFFICE: Record<string, string> = { capitol: "Capitol", district: "District", "district-mail": "District mail", primary: "Office" };
const officeLabel = (k: string) => OFFICE[k] ?? (k ? k[0].toUpperCase() + k.slice(1) : "Office");

/** One word for where a bill ended up, from structural fields (small caps on the row). */
function stageWord(b: Bill): string {
  if (b.outcome === "signed") return "law";
  if (b.outcome === "adopted") return "adopted";
  if (b.outcome === "vetoed") return "vetoed";
  if (b.outcome === "awaiting_governor") return "to governor";
  if (b.outcome === "dead") return b.carriedFailed ? "dead · carried over" : "dead";
  if (b.outcome === "carried_over") return "carried over";
  const f = originOf(b, STATE.chambers) === "Senate" ? b.floorSenate : b.floorHouse;
  if (f === "passed") return b.crossedOver ? "second chamber" : "passed";
  if (f === "defeated") return "defeated";
  return "in committee";
}

/** The member directory (/legislators): every member, by chamber and district, each a link. */
export function LegislatorList({ bills }: { bills: Bill[] }) {
  const dir = useDirectory();
  const [q, setQ] = useState("");
  const carried = useMemo(() => {
    const m = new Map<string, number>();
    for (const b of bills) if (b.patronId) m.set(b.patronId, (m.get(b.patronId) ?? 0) + 1);
    return m;
  }, [bills]);
  if (!dir) return <p className="center-msg">Loading…</p>;
  if (dir.status !== "ok") return <p className="center-msg">The member list is unavailable right now.</p>;
  // a name (any word order) or a district in any form a person types: "72", "district 72", "HD 72", "Senate 5"
  const rows = q.trim() ? findMembers(dir.list, q, CHAMBER_LABELS) : dir.list.filter((l) => l.serving);
  const count = (l: Member) => [l.id, ...l.otherIds].reduce((s, x) => s + (carried.get(x) ?? 0), 0);
  return (
    <div className="lg">
      <header className="wb-title"><h1>Legislators</h1><p>{rows.length} serving members · {dir.source}</p></header>
      <input className="lg-search" type="search" placeholder="Name or district (72, HD 72, Senate 5)" value={q} onChange={(e) => setQ(e.target.value)}
             aria-label="Find a member by name or district" />
      {(["House", "Senate"] as const).map((ch) => {
        const list = rows.filter((l) => l.chamber === ch);
        if (!list.length) return null;
        return (
          <section key={ch} className="lg-sec">
            <h2>{chamberLabel(ch)} <span className="muted">· {list.length}</span></h2>
            <div className="lg-dir">
              {list.map((l) => (
                <a key={l.id} className="lg-dirrow" {...linkProps(detailPath("legislators", l.id))}>
                  <span className="lg-bid">{l.district}</span><span>{l.name}</span>
                  <span className="muted">{l.party}</span><span className="muted">{count(l)} carried</span>
                </a>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
