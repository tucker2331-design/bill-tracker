// The top of every bill view, drawn one way (design audit #1, approved 2026-12-20: "visual design language
// consistency … not mushing everything into the same concept"). The Search pop-up (the bill as on LIS) and the War
// Room page (the team's working view) keep their own content; the parts both show are this header (back, star,
// number, title, status line) and this facts block (patron, co-patrons, latest vote, next meeting, then the summary
// and the source link), in this order and with these words. Approved mock: design audit finding 1
// (docs/design/ui_standardization_audit.md). Section titles and labels follow #3; no boxes (#4).
import type { ReactNode } from "react";
import type { Bill } from "../data/types";
import { formatDate } from "../data/dates";
import { SOURCE, sourceBillUrl } from "../config";
import { STATE, billLabel } from "../states";
import { OutcomeChip, Star } from "./common";
import { Copatrons, NextMeeting, Summary } from "./BillCard";
import { PatronName } from "./PatronName";

/** Back link (or the pop-up's close), star, number, title, then the status line: LIS status in bold, where and when,
 *  and the outcome tag. `extra` sits under the title (the War Room's "not tracked" note). */
export function BillHead({ bill, back, extra }: { bill: Bill; back: ReactNode; extra?: ReactNode }) {
  const last = bill.history.length ? bill.history[bill.history.length - 1] : null;
  const when = last ? formatDate(last.date, "date", STATE.timezone) || last.date : "";
  const where = bill.lastCommittee ? `in ${bill.lastCommittee}` : `${bill.chamber}, no current committee`;
  return (
    <header className="bv-head">
      <nav className="bv-nav">{back}<Star id={bill.bill} /></nav>
      <h1>{billLabel(bill.bill)}</h1>
      <p className="bv-ttl">{bill.title}</p>
      {extra}
      <div className="bv-keys"><div className="bv-key">
        <b>{bill.statusLis || <span className="muted">No status on {SOURCE} yet</span>}</b>
        <span>{where}{when ? ` · ${when}` : ""} · <OutcomeChip outcome={bill.outcome} bill={bill} />
          {bill.crossedOver && <> · <span className="sc">Crossed over</span></>}
          {bill.referrals > 1 && <> · <span className="sc">{bill.referrals} referrals</span></>}</span>
      </div></div>
    </header>
  );
}

/** The facts both views share, then the summary and the bill on the source, then the bill's own documents. */
export function BillFacts({ bill, sessionCode }: { bill: Bill; sessionCode: string }) {
  const v = bill.latestVote;
  const link = sourceBillUrl(sessionCode, bill.bill);   // "" = the state has no per-bill page we link to
  return (
    <div className="bv-facts">
      <div className="metarow"><span className="k">Patron</span><span>{bill.patron
        ? <PatronName id={bill.patronId} patron={bill.patron} /> : <span className="muted">No patron listed</span>}</span></div>
      <div className="metarow"><span className="k">Co-patrons</span><Copatrons list={bill.copatrons} /></div>
      <div className="metarow"><span className="k">Latest vote</span>
        <span>{v.tally ? <>{v.tally} <span className="muted">· {v.location || "Floor"}{v.date ? `, ${formatDate(v.date, "date", STATE.timezone) || v.date}` : ""}</span></>
          : <span className="muted">No recorded vote</span>}</span></div>
      <NextMeeting bill={bill} />
      {(STATE.features.summaries || link) && (
        <div className="bv-more">
          {STATE.features.summaries && <Summary key={`summary-${bill.bill}`} bill={bill.bill} lisUrl={link} />}
          {link && <a href={link} target="_blank" rel="noopener noreferrer">Bill on {SOURCE} ↗</a>}
        </div>
      )}
      {/* The bill's own documents, as the state's export names them (PA: text, sponsor's memo, fiscal notes). */}
      {bill.links.length > 0 && (
        <ul className="wb-links">
          {bill.links.map((l) => <li key={l.url}><a href={l.url} target="_blank" rel="noopener noreferrer">{l.label} ↗</a></li>)}
        </ul>
      )}
    </div>
  );
}

/** A section of a bill view below the shared top: a label, an optional grey note on the right, its content. */
export function BillBlock({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="bv-blk" aria-label={title}>
      <div className="bv-gh"><h3 className="h">{title}</h3>{note && <span className="muted bv-note">{note}</span>}</div>
      {children}
    </section>
  );
}
