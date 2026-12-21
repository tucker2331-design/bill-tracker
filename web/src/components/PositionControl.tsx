import { formatDate } from "../data/dates";
import { STATE } from "../states";
// "Our position" on a bill — the team's own entry, shared through the Worker (F2). Grey by default: the four
// stances are small-caps TEXT, the current one in full ink, never a coloured chip (doctrine rule 5 / P20a —
// an org-asserted value must not look like a sourced one). Saving is confirmed by the server before the
// screen changes, so the page never shows a position the team does not actually have.
import { useState } from "react";
import { useIdentity } from "../state/auth";
import { SOURCE } from "../config";
import { STANCES, STANCE_LABEL, retryPositions, savePosition, usePositions, type Stance } from "../state/positions";
import { LoadFailed } from "./common";

const shortDate = (iso: string) => formatDate(iso, "date", STATE.timezone);
/** "Tucker Ward" -> "Tucker W" (owner 2026-12-21). An email or an empty name never shows: "a teammate". */
const shortName = (n: string) => {
  const w = n.trim().split(/\s+/).filter(Boolean);
  if (!w.length || n.includes("@")) return "a teammate";
  return w.length === 1 ? w[0] : `${w[0]} ${w[w.length - 1][0]}`;
};

export function PositionControl({ bill, sessionCode }: { bill: string; sessionCode: string }) {
  const identity = useIdentity();
  const { status, byBill } = usePositions(sessionCode);
  const [saving, setSaving] = useState<Stance | "clear" | null>(null);
  const [err, setErr] = useState("");

  if (status === "signed_out") return <span className="muted">Sign in to see and set your team's position.</span>;
  if (status === "not_member") return <span className="muted">Your account isn't on this team's list.</span>;
  if (status === "not_configured") return <span className="muted">Team positions aren't set up yet.</span>;
  if (status === "error") return <LoadFailed onRetry={() => retryPositions(sessionCode)} />;
  if (status === "loading") return <span className="muted">Loading…</span>;

  const cur = byBill.get(bill);
  const choose = async (s: Stance | null) => {
    setErr(""); setSaving(s ?? "clear");
    try { await savePosition(sessionCode, bill, s, identity?.name ?? ""); }   // shown as "set by"; the server records the email
    catch (e) { setErr(e instanceof Error ? e.message : "Couldn't save. Nothing was changed."); }
    finally { setSaving(null); }
  };

  return (
    <span className="pos">
      <span className="pos-row" role="radiogroup" aria-label="Our position">
        {STANCES.map((s) => (
          <button key={s} type="button" role="radio" aria-checked={cur?.stance === s}
            className={`pos-opt${cur?.stance === s ? " on" : ""}`} disabled={saving !== null}
            onClick={() => choose(cur?.stance === s ? null : s)}
            title={cur?.stance === s ? "Click again to clear" : undefined}>
            {saving === s ? "Saving…" : STANCE_LABEL[s]}
          </button>
        ))}
      </span>
      <span className="muted pos-meta">
        {cur ? `set by ${shortName(cur.updatedBy)}${shortDate(cur.updatedAt) ? ` · ${shortDate(cur.updatedAt)}` : ""} · your team's entry, not from ${SOURCE}`
             : `no position set · your team's entry, not from ${SOURCE}`}
      </span>
      {err && <span className="pos-err">{err}</span>}
    </span>
  );
}

/** The War Room list's read-only column: the stance as small-caps text, or nothing. */
export function PositionTag({ bill, sessionCode }: { bill: string; sessionCode: string }) {
  const { status, byBill } = usePositions(sessionCode);
  const p = status === "ready" ? byBill.get(bill) : undefined;
  return <span className="wr-pos">{p ? STANCE_LABEL[p.stance] : ""}</span>;
}
