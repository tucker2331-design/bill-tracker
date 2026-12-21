// First-run profile — F3 / M3.
//
// Shown once, after the first sign-in, before anything else. Two things are collected and nothing more:
//
//   1. WHAT TO CALL YOU. The owner's reason, and it is not cosmetic: this name appears beside every
//      interaction on the call sheet ("Tom — Mar 3"), so a teammate reading it needs a person, not an
//      address. Showing emails would also quietly publish everyone's to everyone else on the team.
//
//   2. YOUR DISTRICTS — never your address. House and Senate are picked from a list of the serving members
//      ("57 — Katrina Callsen (D)", owner 2026-12-21), so most people never type a number. The address lookup
//      goes through our Worker to the Census (worker/districts.js: used for one request and dropped, never
//      logged or stored). The user confirms the numbers and those are what persist.
//
// The address box is an ESCAPE HATCH, not the path. Someone who knows their member picks them and never
// sees it. That ordering is deliberate: asking for an address first would make handing one over feel
// required.

import { useState } from "react";
import { lookupDistricts } from "../data/districts";
import { seatOptions, useLegislators, type SeatOption } from "../data/legislators";
import { chamberLabel } from "../states";
import { APP_STATE } from "../config";
import { apiFetch, useIdentity } from "../state/auth";

/** One chamber's district: a list of serving members when the directory is loaded, a number box otherwise. The
 *  list's last choice ("Not listed — type the number") and a saved district that is not in the list both open the
 *  box, so a vacant seat or a directory gap never blocks sign-up. */
function SeatPick({ chamber, value, onChange, options }: {
  chamber: "House" | "Senate"; value: string; onChange: (v: string) => void;
  /** undefined = still loading; null = the list is unavailable; [] = loaded but empty. Three states, not one. */
  options: SeatOption[] | null | undefined;
}) {
  const known = !!options?.some((o) => o.district === value);
  const [typing, setTyping] = useState(false);
  const label = `${chamberLabel(chamber)} *`;
  if (options === undefined && !typing && !value) {
    // Loading: the same kind of control it will become, so the form does not change shape under the user.
    return <label><span>{label}</span><select disabled value=""><option value="">Loading members…</option></select></label>;
  }
  if (!options?.length || typing || (value && !known)) {
    return (
      <label><span>{label}</span>
        <input value={value} onChange={(e) => onChange(e.target.value)} inputMode="numeric" maxLength={4}
               placeholder="District number" /></label>
    );
  }
  return (
    <label><span>{label}</span>
      <select value={value} onChange={(e) => (e.target.value === "__type" ? setTyping(true) : onChange(e.target.value))}>
        <option value="">Choose your member…</option>
        {options.map((o) => <option key={o.label} value={o.district}>{o.label}</option>)}
        <option value={"__type"}>Not listed — type the number</option>
      </select></label>
  );
}

export function FirstRun({ profile, onDone }: {
  profile: Record<string, unknown> | null;
  onDone: (saved: Record<string, unknown>) => void;
}) {
  const identity = useIdentity();
  const dir = useLegislators();
  const seats = (c: "House" | "Senate") => (dir === undefined ? undefined : dir.status === "ok" ? seatOptions(dir.list, c) : null);
  const was = (k: string) => String(profile?.[k] ?? "").trim();
  const startName = was("display_name") || (identity?.name ?? "").trim();
  // First AND last name, both required (owner 2026-12-21). The team sees "Tucker W" beside a position, so the
  // last name must exist; prefill from the Google profile when it carries one.
  const [first, setFirst] = useState(startName.split(/\s+/)[0] ?? "");
  const [last, setLast] = useState(startName.split(/\s+/).slice(1).join(" "));
  const name = `${first.trim()} ${last.trim()}`.trim();

  const [house, setHouse] = useState(was("district_house"));
  const [senate, setSenate] = useState(was("district_senate"));
  const [congress, setCongress] = useState(was("district_congress"));
  // House and Senate districts are required; Congress stays optional (state work first).
  const ready = !!first.trim() && !!last.trim() && !!house.trim() && !!senate.trim();
  const [address, setAddress] = useState("");
  const [showLookup, setShowLookup] = useState(false);
  const [looking, setLooking] = useState(false);
  const [lookupErr, setLookupErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  const doLookup = async () => {
    setLooking(true); setLookupErr(null);
    try {
      const d = await lookupDistricts(address);
      // Fill only what came back. Overwriting a value the user already typed with a blank would be the
      // lookup silently undoing their work.
      if (d.house) setHouse(d.house);
      if (d.senate) setSenate(d.senate);
      if (d.congress) setCongress(d.congress);
      // The address is never stored, and it is not kept in component state past its use either.
      setAddress("");
      if (!d.house && !d.senate && !d.congress) setLookupErr("That matched an address but returned no districts. Enter them below.");
    } catch (e) {
      setLookupErr(e instanceof Error ? e.message : "Lookup failed. Enter your districts below.");
    } finally {
      setLooking(false);
    }
  };

  const save = async () => {
    setSaving(true); setSaveErr(null);
    try {
      const saved = {
        display_name: name,
        home_state: APP_STATE,
        district_house: house.trim(),
        district_senate: senate.trim(),
        district_congress: congress.trim(),
      };
      const res = await apiFetch("/api/me", {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(saved),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(body?.error || `Save failed (HTTP ${res.status})`);
      }
      onDone(saved);
    } catch (e) {
      // Never close on failure: silently dismissing would lose what they typed and leave the profile unset.
      setSaveErr(e instanceof Error ? e.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="cardwrap">
      <div className="card fr-card" onClick={(e) => e.stopPropagation()}>
        <h2 className="fr-h">Welcome — two quick things</h2>
        <p className="fr-hint">Name, House district and Senate district are required.</p>

        <div className="fr-field">
          <span className="fr-label">Your name</span>
          <div className="fr-districts">
            <label><span>First</span>
              <input value={first} onChange={(e) => setFirst(e.target.value)} autoFocus maxLength={40} required /></label>
            <label><span>Last</span>
              <input value={last} onChange={(e) => setLast(e.target.value)} maxLength={40} required /></label>
          </div>
          <span className="fr-hint">Shown to your team as first name and last initial beside anything you set.</span>
        </div>

        <div className="fr-field">
          <span className="fr-label">Your districts</span>
          <div className="fr-districts fr-seats">
            <SeatPick chamber="House" value={house} onChange={setHouse} options={seats("House")} />
            <SeatPick chamber="Senate" value={senate} onChange={setSenate} options={seats("Senate")} />
            <label className="fr-cong"><span>Congress</span>
              <input value={congress} onChange={(e) => setCongress(e.target.value)} inputMode="numeric" maxLength={4} /></label>
          </div>

          {!showLookup ? (
            <button className="fr-link" onClick={() => setShowLookup(true)}>Don't know your members? Look up by address</button>
          ) : (
            <div className="fr-lookup">
              <span className="fr-hint">
                Looked up with the Census Bureau. The address is used for that one lookup and then dropped: it is
                not saved or logged anywhere.
              </span>
              <div className="fr-lookup-row">
                <input value={address} onChange={(e) => setAddress(e.target.value)}
                       placeholder="Street, city, state" />
                <button className="fr-btn" onClick={doLookup} disabled={looking || !address.trim()}>
                  {looking ? "Looking…" : "Look up"}
                </button>
              </div>
              {lookupErr && <span className="fr-err">{lookupErr}</span>}
            </div>
          )}
        </div>

        {saveErr && <p className="fr-err">{saveErr}</p>}

        <div className="fr-foot">
          <span className="fr-hint">Used for legislative advocacy optimization.</span>
          <button className="fr-btn fr-primary" onClick={save} disabled={saving || !ready}>
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
      </div>
    </div>
  );
}
