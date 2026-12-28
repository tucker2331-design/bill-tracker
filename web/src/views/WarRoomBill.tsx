// The War Room bill page — one tracked bill, drilled into from the War Room list (owner 2026-07-17: the War Room
// is its OWN tab, "your bills -> drill in"; layout from the approved HB 1515 mockup, built 2026-10-31).
//
// Built from EXISTING components only, and a mockup section with no data source is OMITTED, not faked:
// Design audit #1/#3/#4/#5 (approved 2026-12-20): the top (BillHead + BillFacts) is drawn exactly as the Search
// pop-up draws it; below it, at full page width in two columns (7:5), this page's own sections, with no boxes.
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
import { BackLink } from "../components/common";
import { BillBlock, BillFacts, BillHead } from "../components/BillView";
import { MemberCalls } from "../components/MemberCalls";
import { CommitteeMembers } from "../components/CommitteeMembers";
import { PositionControl, PositionTag } from "../components/PositionControl";
import { ContactLog } from "../components/ContactLog";
import { STATE } from "../states";
import { SourcesFoot } from "../components/Sources";
import { SOURCES } from "../data/sources";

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
  return (
    <div className="wb bv">
      <BillHead bill={bill} back={back}
        extra={<>
          <PositionTag bill={bill.bill} sessionCode={sessionCode} className="wr-pos bv-pos" />
          {!tracked && <p className="muted wb-untracked">Not tracked: star it to keep it in your War Room.</p>}
        </>} />
      <div className="bv-cols">
        <div>
          <BillFacts bill={bill} sessionCode={sessionCode} />
        </div>
        <div className="bv-own">
          {STATE.features.predictions && (
            <section className="bv-blk" aria-label="Members"><MemberCalls bill={bill.bill} sessionCode={sessionCode}
              without={STATE.memberCalls.readPerBill ? <CommitteeMembers lastCommittee={bill.lastCommittee} chamber={bill.chamber} /> : undefined} /></section>
          )}
          {showRoster && (
            <section className="bv-blk" aria-label="Committee"><CommitteeMembers lastCommittee={bill.lastCommittee} chamber={bill.chamber} /></section>
          )}
          <BillBlock title="Your position" note="your team's entry" src={SOURCES.team}>
            <PositionControl bill={bill.bill} sessionCode={sessionCode} />
          </BillBlock>
          <ContactLog key={`contacts-${bill.bill}`} bill={bill.bill} sessionCode={sessionCode} />
        </div>
      </div>

      <SourcesFoot items={[
        SOURCES.bills,
        ...(showRoster ? [{ label: "Committee members", text: `From ${STATE.rosterSourceName ?? STATE.sourceLongName}.` }] : []),
        ...(STATE.features.predictions ? [{ label: "Member calls", text: "The vote model's served calls for this bill." }] : []),
        SOURCES.team,
      ]} />
    </div>
  );
}
