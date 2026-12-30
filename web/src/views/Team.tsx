import { formatDate } from "../data/dates";
// Team — the state admins' screen (owner 2026-12-17): requests to join, invite links, and who is on the team.
//
// Shown only to admins and owners (App.tsx hides the tab otherwise), but the SERVER enforces every rule: a member
// who opened /team by hand gets a 403 from /api/team and this screen says so. Owners can also make or unmake
// admins; admins manage members only (worker/teamdb.js "WHO MAY DO WHAT").

import { useEffect, useState } from "react";
import { STATE } from "../states";
import { useTeamRole } from "../state/teamRole";
import { addMember, createInvite, decideRequest, inviteUrl, loadTeam, removeMember, revokeInvite, setRole,
  type TeamList, type TeamPerson } from "../state/team";

const fmtDate = (ms: number | null | undefined) =>
  ms ? formatDate(new Date(ms), "date", STATE.timezone) : "—";
const who = (p: TeamPerson) => p.display_name || p.name || p.email;
const districts = (p: TeamPerson) => {
  const parts = [p.district_house && `House ${p.district_house}`, p.district_senate && `Senate ${p.district_senate}`]
    .filter(Boolean);
  return parts.length ? parts.join(" · ") : "not set";
};

const USES = [{ n: 1, label: "1 person" }, { n: 5, label: "5 people" }, { n: 25, label: "25 people" }];
const DAYS = [1, 7, 14];

export function Team() {
  const role = useTeamRole();
  const [team, setTeam] = useState<TeamList | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uses, setUses] = useState(1);
  const [days, setDays] = useState(7);
  const [fresh, setFresh] = useState<{ url: string; copied: boolean } | null>(null);
  const [addEmail, setAddEmail] = useState("");

  // Every read is a bump of `tick`; the effect owns the fetch, and state is set only in its callbacks.
  const [tick, setTick] = useState(0);
  const reload = () => setTick((t) => t + 1);
  useEffect(() => {
    let alive = true;
    loadTeam()
      .then((t) => { if (alive) { setTeam(t); setErr(null); } })
      .catch((e) => {
        console.error("team load failed:", e);
        if (alive) setErr(e instanceof Error ? e.message : String(e));
      });
    return () => { alive = false; };
  }, [tick]);

  // Every action: one at a time, the server's refusal shown in its own words, then a fresh read.
  const act = async (f: () => Promise<unknown>) => {
    setBusy(true); setActionErr(null);
    try { await f(); } catch (e) { setActionErr(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); reload(); }
  };

  // A re-read that fails keeps the list on screen: replacing it would also take away a new invite link, which is shown only once.
  if (err && !team) return <p className="center-msg">Couldn't load the team: {err}</p>;
  if (!team) return <p className="center-msg">Loading the team…</p>;
  const isOwner = role === "owner";

  const makeLink = () => act(async () => {
    const r = await createInvite(uses, days);
    setFresh({ url: inviteUrl(r.token), copied: false });
  });
  const copy = async () => {
    if (!fresh) return;
    try { await navigator.clipboard.writeText(fresh.url); setFresh({ ...fresh, copied: true }); }
    catch (e) { console.warn("clipboard refused; the link is selectable", e); }
  };

  return (
    <div className="team">
      <h2 className="team-h">{STATE.name} team</h2>
      {actionErr && <p className="team-err" role="alert">{actionErr}</p>}
      {err && <p className="team-err" role="alert">Couldn't load the team: {err}</p>}

      {team.requests.length > 0 && (
        <section className="panel team-sec">
          <h3>Asking to join <span className="n">{team.requests.length}</span></h3>
          {team.requests.map((p) => (
            <div key={p.email} className="team-row">
              <div className="team-who">
                <b>{who(p)}</b> <span className="muted">{p.email}</span>
                {p.note && <div className="team-note-q">“{p.note}”</div>}
                <div className="muted">asked {fmtDate(p.requested_at)}</div>
              </div>
              <div className="team-acts">
                <button type="button" className="team-btn primary" disabled={busy}
                  onClick={() => act(() => decideRequest(p.email, "approve"))}>Approve</button>
                <button type="button" className="team-btn" disabled={busy}
                  onClick={() => act(() => decideRequest(p.email, "decline"))}>Decline</button>
              </div>
            </div>
          ))}
        </section>
      )}

      <section className="panel team-sec">
        <h3>Invite link</h3>
        <p className="muted">Anyone who opens the link and signs in with Google joins as a member.</p>
        <div className="team-form">
          <label>For <select value={uses} onChange={(e) => setUses(Number(e.target.value))}>
            {USES.map((u) => <option key={u.n} value={u.n}>{u.label}</option>)}
          </select></label>
          <label>Expires in <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {DAYS.map((d) => <option key={d} value={d}>{d === 1 ? "1 day" : `${d} days`}</option>)}
          </select></label>
          <button type="button" className="team-btn primary" disabled={busy} onClick={makeLink}>Make link</button>
        </div>
        {fresh && (
          <div className="team-fresh">
            <input readOnly value={fresh.url} onFocus={(e) => e.currentTarget.select()} aria-label="Invite link" />
            <button type="button" className="team-btn" onClick={copy}>{fresh.copied ? "Copied" : "Copy"}</button>
            <p className="muted">Copy it now: for safety it is shown only once.</p>
          </div>
        )}
        {team.invites.length > 0 && (
          <div className="team-list">
            {team.invites.map((i) => (
              <div key={i.id} className="team-row">
                <div className="team-who">
                  <b>{i.uses} of {i.max_uses} used</b>{" "}
                  <span className="muted">· expires {fmtDate(i.expires_at)} · made by {i.created_by}</span>
                </div>
                <div className="team-acts">
                  <button type="button" className="team-btn" disabled={busy}
                    onClick={() => act(() => revokeInvite(i.id))}>Turn off</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="panel team-sec">
        <h3>Members <span className="n">{team.members.length + team.owner_count + team.listed_count}</span></h3>
        <div className="team-row">
          <div className="team-who">
            <b>{team.owner_count === 1 ? "1 owner" : `${team.owner_count} owners`}</b>{" "}
            <span className="muted">· changed only in the site's Cloudflare settings{team.owners?.length ? `: ${team.owners.join(", ")}` : ""}</span>
          </div>
        </div>
        {team.listed_count > 0 && (
          <div className="team-row">
            <div className="team-who">
              <b>{team.listed_count === 1 ? "1 member" : `${team.listed_count} members`}</b>{" "}
              <span className="muted">· changed only in the site's Cloudflare settings{team.listed?.length ? `: ${team.listed.join(", ")}` : ""}</span>
            </div>
          </div>
        )}
        {team.members.map((p) => {
          const canRemove = p.role === "member" || isOwner;
          return (
            <div key={p.email} className="team-row">
              <div className="team-who">
                <b>{who(p)}</b> {p.role === "admin" && <span className="team-tag">admin</span>}{" "}
                <span className="muted">{p.email}</span>
                <div className="muted">Districts: {districts(p)} · joined by {p.via === "invite" ? "invite" : p.via === "request" ? "request" : "admin"}</div>
              </div>
              <div className="team-acts">
                {isOwner && (
                  <button type="button" className="team-btn" disabled={busy}
                    onClick={() => act(() => setRole(p.email, p.role === "admin" ? "member" : "admin"))}>
                    {p.role === "admin" ? "Make member" : "Make admin"}
                  </button>
                )}
                {canRemove && (
                  <button type="button" className="team-btn" disabled={busy}
                    onClick={() => { if (window.confirm(`Remove ${who(p)} from the ${STATE.name} team? They lose access at once.`)) void act(() => removeMember(p.email)); }}>
                    Remove
                  </button>
                )}
              </div>
            </div>
          );
        })}
        <form className="team-form" onSubmit={(e) => { e.preventDefault(); const v = addEmail.trim(); if (v) void act(async () => { await addMember(v); setAddEmail(""); }); }}>
          <label>Add by email <input type="email" value={addEmail} onChange={(e) => setAddEmail(e.target.value)}
            placeholder="name@example.org" /></label>
          <button type="submit" className="team-btn" disabled={busy || !addEmail.trim()}>Add</button>
        </form>
      </section>
    </div>
  );
}
