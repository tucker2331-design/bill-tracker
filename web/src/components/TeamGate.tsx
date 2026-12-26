// The team gate — the second front door, after sign-in (owner 2026-12-17: invite links and ask-to-join).
//
// Signed in is not the same as on the team. Before this, a signed-in stranger got the full app chrome with every
// read failing ("Couldn't load data"), and the only way in was the owner editing a Cloudflare secret. Now they see
// where they stand and can do something about it: accept an invite link, or ask to join and wait for an admin.
//
// LIKE SignInGate, THIS GATES THE UI ONLY. The Worker refuses every org read for a non-member whatever this decides.
// It fails closed in the UI too: until the server says "member", the app does not mount.

import { useCallback, useEffect, useRef, useState } from "react";
import { APP_NAME, REQUIRE_SIGN_IN } from "../config";
import { STATE } from "../states";
import { signOut, useIdentity } from "../state/auth";
import { askToJoin, clearInviteFromHash, inviteTokenFrom, joinWithInvite, loadTeamStatus, readInviteFromHash,
  type TeamStatus } from "../state/team";
import { RoleContext } from "../state/teamRole";


type Phase =
  | { kind: "checking" }
  | { kind: "error"; message: string }
  | { kind: "status"; status: TeamStatus };

export function TeamGate({ children }: { children: React.ReactNode }) {
  const identity = useIdentity();
  const [phase, setPhase] = useState<Phase>({ kind: "checking" });
  const [inviteError, setInviteError] = useState<string | null>(null);

  const check = useCallback(async () => {
    try {
      setPhase({ kind: "status", status: await loadTeamStatus() });
    } catch (e) {
      // Surfaced, never swallowed -- and the app stays closed: an unreadable answer is not a yes.
      console.error("team status failed:", e);
      setPhase({ kind: "error", message: e instanceof Error ? e.message : String(e) });
    }
  }, []);

  // Keyed on the EMAIL, not the identity object: sign-in swaps that object for an equal one after the cookie exchange,
  // and re-running on the swap abandoned an in-flight invite join (PR #305 Codex P2). The join itself lives in a ref,
  // because the token is wiped from the address bar the moment it is read: any re-run awaits the SAME join rather
  // than finding no token and showing "not on the team" to someone who just joined.
  const email = identity?.email ?? null;
  const redeem = useRef<Promise<string | null> | null>(null);
  useEffect(() => {
    if (!REQUIRE_SIGN_IN || !email) return;
    let alive = true;
    (async () => {
      if (!redeem.current) {
        const token = readInviteFromHash();
        if (token) {
          clearInviteFromHash();                // out of the address bar (and history) before anything else
          redeem.current = joinWithInvite(token).catch((e) => (e instanceof Error ? e.message : String(e)));
        }
      }
      const why = redeem.current ? await redeem.current : null;
      if (alive && why) setInviteError(why);
      if (alive) await check();
    })();
    return () => { alive = false; };
  }, [email, check]);

  // While a request is pending, look again whenever the tab comes back into view: an approval opens the app. The same
  // after a failed check, so a tab that woke without a network opens by itself.
  const pending = phase.kind === "status" && phase.status.membership === "not_member" && phase.status.request === "pending";
  const lookAgain = pending || phase.kind === "error";
  useEffect(() => {
    if (!lookAgain) return;
    const onFocus = () => { if (document.visibilityState === "visible") void check(); };
    document.addEventListener("visibilitychange", onFocus);
    window.addEventListener("focus", onFocus);
    window.addEventListener("online", onFocus);
    return () => { document.removeEventListener("visibilitychange", onFocus); window.removeEventListener("focus", onFocus);
      window.removeEventListener("online", onFocus); };
  }, [lookAgain, check]);

  if (!REQUIRE_SIGN_IN) return <RoleContext.Provider value={null}>{children}</RoleContext.Provider>;
  if (phase.kind === "status" && phase.status.membership === "member") {
    return <RoleContext.Provider value={phase.status.role}>{children}</RoleContext.Provider>;
  }

  return (
    <div className="gate">
      <div className="gate-panel">
        <h1 className="gate-h">{APP_NAME}</h1>
        {phase.kind === "checking" && <p className="gate-p">Checking your team access…</p>}
        {phase.kind === "error" && (
          <>
            <p className="gate-err">Couldn't check your team access.</p>
            <p className="gate-hint">{phase.message}</p>
            <button type="button" className="team-btn" onClick={() => { setPhase({ kind: "checking" }); void check(); }}>
              Try again
            </button>
          </>
        )}
        {phase.kind === "status" && <NotMember status={phase.status} inviteError={inviteError} onChange={check} />}
        {identity && (
          <p className="gate-hint">
            Signed in as {identity.email}.{" "}
            <button type="button" className="team-link" onClick={() => signOut()}>Use another account</button>
          </p>
        )}
      </div>
    </div>
  );
}

function NotMember({ status, inviteError, onChange }:
  { status: TeamStatus; inviteError: string | null; onChange: () => void }) {
  const identity = useIdentity();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [pasted, setPasted] = useState("");
  const [pasteErr, setPasteErr] = useState<string | null>(null);

  if (status.membership === "not_configured") {
    return <p className="gate-p">The {STATE.name} team list isn't set up yet. The site owner needs to add it.</p>;
  }
  if (status.membership === "unavailable") {
    return (
      <>
        <p className="gate-p">The team list can't be read right now, so nobody new can get in. Try again shortly.</p>
        <button type="button" className="team-btn" onClick={onChange}>Try again</button>
      </>
    );
  }
  if (status.membership !== "not_member") return null;

  const ask = async () => {
    setBusy(true); setErr(null);
    try { await askToJoin(note, identity?.name ?? ""); onChange(); }
    catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  };

  // A link that lost its #invite= part on the way (an in-app browser, a re-typed address) can be pasted here.
  const usePasted = async () => {
    const token = inviteTokenFrom(pasted);
    if (!token) { setPasteErr("That isn't an invite link. It ends in #invite= and a long code."); return; }
    setBusy(true); setPasteErr(null);
    try { const why = await joinWithInvite(token); if (why) setPasteErr(why.charAt(0).toUpperCase() + why.slice(1)); else onChange(); }
    catch (e) { setPasteErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  };
  const pasteBox = (
    <div className="team-note">
      <span>Have an invite link? Paste it here.</span>
      <input value={pasted} onChange={(e) => setPasted(e.target.value)} placeholder="https://…/#invite=…"
             aria-label="Invite link" />
      <button type="button" className="team-btn" disabled={busy || !pasted.trim()} onClick={usePasted}>Use invite link</button>
      {pasteErr && <p className="gate-err">{pasteErr}</p>}
    </div>
  );

  return (
    <>
      {inviteError && <p className="gate-err">{inviteError.charAt(0).toUpperCase() + inviteError.slice(1)}</p>}
      {status.request === "pending" ? (
        <>
          <p className="gate-p">Your request to join the {STATE.name} team is waiting for an admin.</p>
          <p className="gate-hint">This page opens on its own once you're approved.</p>
          <button type="button" className="team-btn" onClick={onChange}>Check now</button>
        </>
      ) : status.request === "declined" ? (
        <p className="gate-p">
          An admin declined your request to join the {STATE.name} team. If that was a mistake, ask them for an invite
          link.
        </p>
      ) : (
        <>
          <p className="gate-p">You're signed in, but not on the {STATE.name} team yet.</p>
          <label className="team-note">
            <span>Note for the admins (optional)</span>
            <textarea value={note} maxLength={280} rows={2} onChange={(e) => setNote(e.target.value)}
              placeholder="Who you are, or who sent you" />
          </label>
          <button type="button" className="team-btn primary" disabled={busy} onClick={ask}>
            {busy ? "Sending…" : "Ask to join"}
          </button>
          {err && <p className="gate-err">{err}</p>}
        </>
      )}
      {pasteBox}
    </>
  );
}
