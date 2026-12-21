import { formatDate } from "../data/dates";
// The War Room bill page — one tracked bill, drilled into from the War Room list (owner 2026-07-17: the War Room
// is its OWN tab, "your bills -> drill in"; layout from the approved HB 1515 mockup, built 2026-10-31).
//
// Built from EXISTING components only, and a mockup section with no data source is OMITTED, not faked:
//   Status        LIS (statusLis / outcome / lastCommittee / patron / co-patrons / latest vote / next meeting)
//   Members       the served calls (MemberCalls — frozen arm C, private War_Room_Calls tab)
//   Your position your team's entry (PositionControl, Worker+D1)
//   Contact log   your team's entries (ContactLog, Worker+D1)
//   More          LIS summary (Summary) + the LIS bill link
// Omitted because nothing in the product serves them yet: the "subcommittee record" tiles, "earlier versions"
// (VA + other states), and "factors tested and not used". Add a section here only when its source ships.
// A state with no vote model (PA) shows the current committee and its members (CommitteeMembers, from the state's
// roster feed) where the member calls would be; a state with no summary text hides the summary, keeping the link.
import type { Bill } from "../data/types";
import { BackLink, OutcomeChip, Star } from "../components/common";
import { Copatrons, NextMeeting, Summary } from "../components/BillCard";
import { MemberName } from "../components/MemberName";
import { MemberCalls } from "../components/MemberCalls";
import { ClampedTitle } from "../components/ClampedTitle";
import { CommitteeMembers } from "../components/CommitteeMembers";
import { PositionControl } from "../components/PositionControl";
import { ContactLog } from "../components/ContactLog";
import { sourceBillUrl, SOURCE } from "../config";
import { STATE, billLabel } from "../states";

import { useStarred } from "../state/tracking";

// The committee's member list from the roster tab: only where there is no vote model. Virginia's War Room lists the
// room's members through MemberCalls (the vote model's calls), so its roster (2026-12-19) feeds the legislator page's
// committee seats and is not listed here a second time. Showing both is a design call for the owner.
const showRoster = STATE.features.committeeRoster && !STATE.features.predictions;

export function WarRoomBill({ id, bills, sessionCode }: { id: string; bills: Bill[]; sessionCode: string }) {
  const tracked = useStarred().has(id);
  const bill = bills.find((b) => b.bill === id);
  const back = <BackLink parent={{ kind: "tab", tab: "warroom" }} />;

  if (!bill) {
    return (
      <div className="wb">
        <nav className="wb-nav">{back}</nav>
        <p className="center-msg">{id} is not in this session's bill list.</p>
      </div>
    );
  }
  const v = bill.latestVote;
  const last = bill.history.length ? bill.history[bill.history.length - 1] : null;
  const link = sourceBillUrl(sessionCode, bill.bill);   // "" = the state has no per-bill page we link to

  return (
    <div className="wb">
      <nav className="wb-nav">{back}<Star id={bill.bill} /></nav>

      <header className="wb-title">
        <h1>{billLabel(bill.bill)}</h1>
        <ClampedTitle className="wb-ttl" text={bill.title} />
        {!tracked && <p className="muted wb-untracked">Not tracked — star it to keep it in your War Room.</p>}
      </header>

      <section className="wb-status" aria-label="Status">
        <div className="wb-kicker">Status <span className="muted">· {SOURCE}</span></div>
        <div className="wb-state">{bill.statusLis || <span className="muted">No status on {SOURCE} yet</span>}</div>
        <div className="wb-where">
          {bill.lastCommittee || `${bill.chamber} (no current committee)`}
          {last ? ` · ${formatDate(last.date, "date", STATE.timezone) || last.date}` : ""}
        </div>
        <div className="wb-facts">
          <OutcomeChip outcome={bill.outcome} bill={bill} />
          {bill.crossedOver && <span className="chip crossed">crossed over</span>}
          {bill.referrals > 1 && <span className="chip referral">{bill.referrals} referrals</span>}
        </div>
        <div className="wb-rows">
          <div className="metarow"><span className="k">Patron</span><span>{bill.patron ? <MemberName id={bill.patronId} name={bill.patron} /> : <span className="muted">No patron listed</span>}</span></div>
          <div className="metarow"><span className="k">Co-patrons</span><Copatrons list={bill.copatrons} /></div>
          <div className="metarow"><span className="k">Latest vote</span>
            <span>{v.tally ? <>{v.tally} <span className="muted">— {v.location || "Floor"}{v.date ? `, ${formatDate(v.date, "date", STATE.timezone) || v.date}` : ""}</span></> : <span className="muted">No recorded vote</span>}</span></div>
          <NextMeeting bill={bill} />
        </div>
      </section>

      {STATE.features.predictions && (
        <section className="wb-group" aria-label="Members">
          <MemberCalls bill={bill.bill} sessionCode={sessionCode} />
        </section>
      )}
      {showRoster && (
        <section className="wb-group" aria-label="Committee">
          <CommitteeMembers lastCommittee={bill.lastCommittee} chamber={bill.chamber} />
        </section>
      )}

      <section className="wb-group" aria-label="Your position">
        <h3 className="h">Your position</h3>
        <PositionControl bill={bill.bill} sessionCode={sessionCode} />
      </section>

      <section className="wb-group">
        <ContactLog key={`contacts-${bill.bill}`} bill={bill.bill} sessionCode={sessionCode} />
      </section>

      {(STATE.features.summaries || link || bill.links.length > 0) && (
        <section className="wb-group" aria-label="More">
          <h3 className="h">More</h3>
          {STATE.features.summaries && <Summary key={`summary-${bill.bill}`} bill={bill.bill} lisUrl={link} />}
          {link && <a href={link} target="_blank" rel="noopener noreferrer">Bill and history on {SOURCE} ↗</a>}
          {/* The bill's own documents, as the state's export names them (PA: text, sponsor's memo, fiscal notes). */}
          {bill.links.length > 0 && (
            <ul className="wb-links">
              {bill.links.map((l) => (
                <li key={l.url}><a href={l.url} target="_blank" rel="noopener noreferrer">{l.label} ↗</a></li>
              ))}
            </ul>
          )}
        </section>
      )}

      <p className="muted wb-foot">Status, votes, committees{STATE.features.summaries ? " and the summary" : ""}
        {showRoster && !STATE.rosterSourceName ? ", committee members" : ""}: {STATE.sourceLongName}.
        {showRoster && STATE.rosterSourceName ? ` Committee members: ${STATE.rosterSourceName}.` : ""}
        {STATE.features.predictions ? " Member calls: the vote model's served calls." : ""} Position and contacts: your
        team's own entries, not from {SOURCE}.</p>
    </div>
  );
}
