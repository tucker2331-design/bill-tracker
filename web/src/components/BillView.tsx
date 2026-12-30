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
import { STATE, billLabel, chamberLabel } from "../states";
import { OutcomeChip, Star } from "./common";
import { cardState } from "../data/outcome_label";
import { Copatrons, NextMeeting, Summary } from "./BillCard";
import { PatronName } from "./PatronName";
import { Info, type Src } from "./Sources";

/** Back link (or the pop-up's close), star, number, title, then the status line: LIS status in bold, where and when,
 *  and the outcome tag. `extra` sits under the title (the War Room's "not tracked" note). */
export function BillHead({ bill, back, extra }: { bill: Bill; back: ReactNode; extra?: ReactNode }) {
  const when = formatDate(bill.lastAction, "date", STATE.timezone) || bill.lastAction;   // the status's own date
  const where = bill.lastCommittee ? `in ${bill.lastCommittee}` : `${chamberLabel(bill.chamber)}, no current committee`;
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
          : <span className="muted">{bill.unreadable.includes("latestVote") ? "Could not be read" : "No recorded vote"}</span>}</span></div>
      <NextMeeting bill={bill} />
      {(STATE.features.summaries || link) && (
        <div className="bv-more">
          {STATE.features.summaries && <Summary key={`summary-${sessionCode}-${bill.bill}`} bill={bill.bill} sessionCode={sessionCode} lisUrl={link} />}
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
export function BillBlock({ title, note, src, children }: { title: string; note?: ReactNode; src?: Src; children: ReactNode }) {
  return (
    <section className="bv-blk" aria-label={title}>
      <div className="bv-gh"><h3 className="h">{title}{src && <Info src={src} />}</h3>{note && <span className="muted bv-note">{note}</span>}</div>
      {children}
    </section>
  );
}

/** The start every bill card in a list shares (design audit #2, approved 2026-12-20): number · patron with party and
 *  the state on the right; the title on two lines; one grey "where · when" line. Each page adds its own rows below
 *  (the War Room: next meeting, member calls, your position). */
export function BillCardStart({ bill, inLink = false }: { bill: Bill; inLink?: boolean }) {
  const when = formatDate(bill.lastAction, "date", STATE.timezone) || bill.lastAction;   // the status's own date
  const status = bill.statusLis || `No status on ${SOURCE} yet`;
  const state = cardState(bill, chamberLabel);
  const where = [state.note, status + (bill.lastCommittee ? ` in ${bill.lastCommittee}` : ""), when,
                 bill.referrals > 1 ? `${bill.referrals} referrals` : ""].filter(Boolean).join(" · ");
  return (
    <>
      <div className="lc-1">
        <span className="lc-id">{billLabel(bill.bill)}{bill.patron && <> · <PatronName id={bill.patronId} patron={bill.patron} inLink={inLink} /></>}</span>
        <span className={`chip ${bill.outcome}`}>{state.chip}</span>
      </div>
      {/* Two lines ending in "…"; the full title is on the bill page (audit #2 mock: one rule for every list). */}
      <div className="lc-t ttl-clamp" title={bill.title}>{bill.title}</div>
      <div className="lc-l">{where}</div>
    </>
  );
}
