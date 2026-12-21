import type { Bill } from "../data/types";
import { Star } from "./common";
import { BillCardStart } from "./BillView";

// The ONE bill component reused in every view (search, timeline drill-down, feed targets).
export function BillBox({ bill, onOpen }: { bill: Bill; onOpen: (b: Bill) => void }) {
  return (
    <div className={`billbox ${bill.chamber === "Senate" ? "senate" : "house"}`} onClick={() => onOpen(bill)} role="button" tabIndex={0}
      onKeyDown={(e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onOpen(bill); } }}>
      <Star id={bill.bill} />
      <div className="lc" style={{ minWidth: 0 }}><BillCardStart bill={bill} /></div>
    </div>
  );
}
