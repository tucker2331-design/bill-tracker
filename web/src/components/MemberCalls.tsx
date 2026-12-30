// Each member's call with its evidence (P23), on the bill page — the member list of the approved bill-level War
// Room page. A call is the frozen model's (yes / no only when the chance is at least 81 in 100 either way); the
// evidence is the model's OWN inputs for that member, measured before the vote, as k-of-n (P26). Every line is
// one fixed template over those fields (P25): no sentence is written per member.
import { useEffect, useState, type ReactNode } from "react";
import { STATE } from "../states";
import { formatDate } from "../data/dates";
import type { Bill } from "../data/types";
import { listsAge, loadBillCalls, memberList, testWords, type CallsLoad, type MemberCall } from "../data/warroom";
import { useFeedOrAway } from "../state/live";

const EVIDENCE = STATE.memberCalls.evidence;
const CALL_LABEL = { yes: "yes", no: "no", cant_call: "can't call" } as const;

// `without`: what a state shows for a bill that has no list (Pennsylvania: who sits on the committee).
export function MemberCalls({ bill, sessionCode, without }: { bill: Bill; sessionCode: string; without?: ReactNode }) {
  const [res, setRes] = useState<CallsLoad | undefined>(undefined);
  const feed = useFeedOrAway();
  useEffect(() => { let alive = true; loadBillCalls(bill.bill, feed).then((r) => { if (alive) setRes(r); }); return () => { alive = false; }; }, [bill.bill, feed]);
  if (!res) return <><h3 className="h">Members</h3><p className="muted bv-p">Loading…</p></>;
  const day = (d: string) => formatDate(d, "date", STATE.timezone);
  const list = memberList(res, bill, sessionCode, day), c = list.calls;
  const age = listsAge(res, sessionCode, Date.now(), day);
  const say = <><p className="mc-say">{list.say}.</p>{age && <p className="mc-say">{age}</p>}</>;
  if (!list.say) return <>{without}</>;   // we could not read it: no line, and never "none"
  if (!c) return <div className="mc"><h3 className="h">Members</h3>{say}{without}</div>;
  const called = c.members.filter((m) => m.call !== "cant_call"), cant = c.members.filter((m) => m.call === "cant_call");
  const s = res.status === "ok" ? res.summary : null;
  return (
    <div className="mc">
      <h3 className="h">Members · {c.room}</h3>
      {say}
      {STATE.memberCalls.note && list.kind === "open" && <p className="muted bv-p">{STATE.memberCalls.note}</p>}
      <p className="mc-sum">{c.calledYes} yes · {STATE.memberCalls.callsNo && <>{c.calledNo} no · </>} {c.cantCall} can't call · needs {c.yesNeeded} of {c.ballots}
      </p>
      {[["Called", called], ["Can't call", cant]].map(([label, list]) => (list as MemberCall[]).length > 0 && (
        <div key={label as string}>
          <div className="mc-sub">{label as string} · {(list as MemberCall[]).length}</div>
          {(list as MemberCall[]).map((m) => <Member key={m.who} m={m} />)}
        </div>
      ))}
      {s && <p className="mc-foot">{testWords(s)}</p>}
    </div>
  );
}

function Member({ m }: { m: MemberCall }) {
  return (
    <details className="mc-m">
      <summary>
        <span className="mc-who">{m.who} <span className="muted">{m.party || "party unknown"}</span></span>
        <span className={`mc-call${m.call === "cant_call" ? "" : " on"}`}>{CALL_LABEL[m.call]}</span>
      </summary>
      <div className="mc-ev">
        <div><span>chance of a yes</span><b>{Math.round(m.p * 100)} in 100</b></div>
        {m.actual && <div><span>recorded vote</span><b>{m.actual}</b></div>}
        {EVIDENCE.map(([k, label]) => {
          const n = m.ev[k] ?? (STATE.memberCalls.leavesOutNone ? [0, 0] : null);   // a malformed row never gets here (warroom_rules members)
          return <div key={k}><span>{label}</span><b>{!n ? "unknown" : n[1] ? `yes on ${n[0]} of ${n[1]}` : "none before"}</b></div>;
        })}
      </div>
    </details>
  );
}
