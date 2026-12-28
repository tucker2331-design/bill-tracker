import { formatDate } from "../data/dates";
import { STATE } from "../states";
// "Your position" on a bill — the team's own entry, shared through the Worker. Built from the demo approved 2026-12-16
// (HB 1515 War Room): five positions with what each means, a separate star for bills we're involved with, a question
// before every change because it is the whole team's, and a history. Text in grey and full ink, never a coloured chip
// (doctrine rule 5 / P20a — an org-asserted value must not look like a sourced one). Saving is confirmed by the server
// before the screen changes, so the page never shows a position the team does not actually have.
import { useEffect, useState } from "react";
import { useIdentity } from "../state/auth";
import { useLive } from "../state/live";
import { SOURCE } from "../config";
import { INVOLVED_MEANS, STANCES, STANCE_LABEL, STANCE_MEANS, changeWords, loadHistory, retryPositions, savePosition,
  usePositions, type HistoryResult, type Stance } from "../state/positions";
import { billLabel } from "../states";
import { LoadFailed } from "./common";

const shortDate = (iso: string) => formatDate(iso, "date", STATE.timezone);
/** "Tucker Ward" -> "Tucker W" (owner 2026-12-21). An email or an empty name never shows: "a teammate". */
const shortName = (n: string) => {
  const w = n.trim().split(/\s+/).filter(Boolean);
  if (!w.length || n.includes("@")) return "a teammate";
  return w.length === 1 ? w[0] : `${w[0]} ${w[w.length - 1][0]}`;
};

/** A change waiting for a yes. The words are one template per kind of change, from the approved demo. */
interface Ask { title: string; body: string; yes: string; change: { stance?: Stance | null; involved?: boolean }; }

export function PositionControl({ bill, sessionCode }: { bill: string; sessionCode: string }) {
  const identity = useIdentity();
  const { status, byBill } = usePositions(sessionCode);
  const [picking, setPicking] = useState(false);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [showHistory, setShowHistory] = useState(false);

  if (status === "signed_out") return <span className="muted">Sign in to see and set your team's position.</span>;
  if (status === "not_member") return <span className="muted">Your account isn't on this team's list.</span>;
  if (status === "not_configured") return <span className="muted">Team positions aren't set up yet.</span>;
  if (status === "error") return <LoadFailed onRetry={() => retryPositions(sessionCode)} />;
  if (status === "loading") return <span className="muted">Loading…</span>;

  const cur = byBill.get(bill);
  const stance = cur?.stance ?? null, involved = cur?.involved ?? false;
  const label = billLabel(bill);
  const pick = (s: Stance) => setAsk({ title: `Change to ${STANCE_LABEL[s]}?`, yes: "Change position", change: { stance: s },
    body: "This is your organization's position. Everyone on your team will see it." });
  const star = () => setAsk(involved
    ? { title: "Remove the involved star?", yes: "Remove star", change: { involved: false },
        body: `Everyone on your team will see ${label} as a bill you track, not one you wrote or got introduced. Your position stays ${stance ? STANCE_LABEL[stance] : "not set"}.` }
    : { title: "Mark as involved?", yes: "Mark involved", change: { involved: true },
        body: `Everyone on your team will see that you wrote ${label} or got it introduced.${stance ? "" : " It also sets your position to Watching."}` });
  const remove = () => setAsk({ title: "Remove your position?", yes: "Remove position", change: { stance: null, involved: false },
    body: `Everyone on your team will see no position${involved ? " and no involved star" : ""} on ${label}. The history stays.` });
  const save = async (change: Ask["change"]) => {
    setErr(""); setSaving(true);
    try { await savePosition(sessionCode, bill, change, identity?.name ?? ""); setPicking(false); }   // shown as "set by"; the server records the email
    catch (e) { setErr(e instanceof Error ? e.message : "Couldn't save. Nothing was changed."); }
    finally { setSaving(false); setAsk(null); }
  };

  return (
    <div className="pos">
      <div className="pos-now">
        <span><b>{stance ? STANCE_LABEL[stance] : "No position set"}</b>
          {stance && <span className="muted pos-meta">{STANCE_MEANS[stance]}</span>}</span>
        <button type="button" className="gtoggle" aria-expanded={picking} disabled={saving}
          onClick={() => { setPicking((v) => !v); setAsk(null); }}>{picking ? "Close" : stance ? "Change" : "Set a position"}</button>
      </div>
      {picking && (
        <div className="pos-list" role="radiogroup" aria-label="Your organization's position">
          {STANCES.map((s) => (
            <button key={s} type="button" role="radio" aria-checked={stance === s} className="pos-opt" disabled={saving}
              onClick={() => { if (stance !== s) pick(s); }}>
              <span><b>{STANCE_LABEL[s]}</b><span className="muted pos-meta">{STANCE_MEANS[s]}</span></span>
              <span className="pos-check" aria-hidden="true">{stance === s ? "✓" : ""}</span>
            </button>
          ))}
        </div>
      )}
      <button type="button" className="pos-inv" aria-pressed={involved} disabled={saving} onClick={star}>
        <span className={`pos-star${involved ? " on" : ""}`} aria-hidden="true">{involved ? "★" : "☆"}</span>
        <span><b>{involved ? "Involved" : "Not involved"}</b><span className="muted pos-meta">{INVOLVED_MEANS}</span></span>
      </button>
      {ask && (
        <div className="pos-ask" role="alertdialog" aria-label={ask.title}>
          <b>{ask.title}</b>
          <p>{ask.body}</p>
          <span className="btns">
            <button type="button" className="keep" autoFocus disabled={saving} onClick={() => setAsk(null)}>Cancel</button>
            <button type="button" className="yes" disabled={saving} onClick={() => void save(ask.change)}>{saving ? "Saving…" : ask.yes}</button>
          </span>
        </div>
      )}
      {err && <span className="pos-err" role="alert">{err}</span>}
      <span className="muted pos-meta">
        {stance && cur ? `Set by ${shortName(cur.updatedBy)}${shortDate(cur.updatedAt) ? ` · ${shortDate(cur.updatedAt)}` : ""}. ` : ""}Your team's entry, not from {SOURCE}.
      </span>
      <span className="pos-more">
        <button type="button" className="gtoggle" aria-expanded={showHistory} onClick={() => setShowHistory((v) => !v)}>{showHistory ? "Hide history" : "History"}</button>
        {cur && <button type="button" className="gtoggle" disabled={saving} onClick={remove}>Remove position</button>}
      </span>
      {showHistory && <PositionHistory bill={bill} sessionCode={sessionCode} stamp={`${stance}|${involved}`} />}
    </div>
  );
}

/** Who changed the position or the star, and when, newest first. `stamp` changes when our own copy does: read again. */
function PositionHistory({ bill, sessionCode, stamp }: { bill: string; sessionCode: string; stamp: string }) {
  const [res, setRes] = useState<HistoryResult | "failed" | undefined>(undefined);
  const [again, setAgain] = useState(0);
  const live = useLive("team");
  useEffect(() => {
    let alive = true;
    loadHistory(sessionCode, bill).then((r) => { if (alive) setRes(r); })
      .catch((e) => { console.warn("Position history: load failed", e); if (alive) setRes((prev) => (typeof prev === "object" ? prev : "failed")); });
    return () => { alive = false; };
  }, [bill, sessionCode, stamp, again, live]);
  if (res === undefined) return <p className="muted cl-empty">Loading…</p>;
  if (res === "failed") return <LoadFailed onRetry={() => { setRes(undefined); setAgain((n) => n + 1); }} />;
  if (!res.changes.length) return <p className="muted cl-empty">No changes yet.</p>;
  return (
    <>
      <ul className="pos-hist">
        {res.changes.map((c) => <li key={c.id}><span>{changeWords(c)}</span><span className="muted">{shortName(c.by)} · {shortDate(c.at) || "date unknown"}</span></li>)}
      </ul>
      {res.more && <p className="muted cl-empty">Only the latest {res.changes.length} are shown.</p>}
    </>
  );
}

const StarWord = () => <><span className="pos-star on" aria-hidden="true">★</span> Involved</>;

/** The position in one line: "★ Involved · Support". The star never shows without its word. Nothing when there is neither. */
export function PositionTag({ bill, sessionCode, className = "wr-pos" }: { bill: string; sessionCode: string; className?: string }) {
  const { status, byBill } = usePositions(sessionCode);
  const p = status === "ready" ? byBill.get(bill) : undefined;
  return <span className={className}>{p?.involved && <StarWord />}{p?.involved && p.stance ? " · " : ""}{p?.stance ? STANCE_LABEL[p.stance] : ""}</span>;
}
