import { formatDate } from "../data/dates";
import { STATE } from "../states";
// "Contacts" on the bill card: who from the team reached out, when, and a note. Quiet by default — a short list and
// one "Log a contact" link; the three-field form only appears when asked for. Every row is the team's own entry,
// labelled as such (P20a), never styled like LIS data.
import { useEffect, useState } from "react";
import { useIdentity } from "../state/auth";
import { useLive } from "../state/live";
import { SOURCE } from "../config";
import { addContact, loadContacts, todayLocal, type ContactsResult } from "../state/contacts";
import { LoadFailed } from "./common";

const shortDate = (iso: string) => formatDate(iso, "date", STATE.timezone) || iso;

export function ContactLog({ bill, sessionCode }: { bill: string; sessionCode: string }) {
  const identity = useIdentity();
  const [res, setRes] = useState<ContactsResult | undefined>(undefined);
  const [tick, setTick] = useState(0);
  const [open, setOpen] = useState(false);
  const [actor, setActor] = useState(identity?.name ?? "");
  const [day, setDay] = useState(todayLocal());
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // identity can arrive after mount: prefill the name once it does, but never overwrite what was typed (Gemini #243)
  const [touched, setTouched] = useState(false);
  const signedName = identity?.name ?? "";
  if (signedName && !touched && actor !== signedName) setActor(signedName);

  const live = useLive("team");   // teammates' new entries show without a reload (state/live.ts)
  useEffect(() => {
    let alive = true;
    // A background re-read that fails keeps the list already on screen (the next re-read tries again).
    loadContacts(sessionCode, bill).then((r) => { if (alive) setRes((prev) => (r.status !== "ok" && prev?.status === "ok" ? prev : r)); });
    return () => { alive = false; };
  }, [bill, sessionCode, tick, live]);

  const save = async () => {
    setErr(""); setSaving(true);
    try {
      await addContact(sessionCode, bill, { actor: actor.trim(), occurredOn: day, note: note.trim() });
      setNote(""); setOpen(false); setTick((t) => t + 1);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Couldn't save. Nothing was changed.");
    } finally {
      setSaving(false);
    }
  };

  let list;
  if (res === undefined) list = <p className="muted cl-empty">Loading…</p>;
  else if (res.status !== "ok") list = <p className="muted cl-empty">{
    res.status === "not_member" ? "Your account isn't on this team's list."
      : res.status === "not_configured" ? "The team list isn't set up yet."
      : <LoadFailed onRetry={() => setTick((t) => t + 1)} />}</p>;
  else if (res.contacts.length === 0) list = <p className="muted cl-empty">No one has logged a contact yet.</p>;
  else list = (
    <ul className="cl-list">
      {res.contacts.map((c) => (
        <li key={c.id}>
          <span className="cl-who">{c.actor}</span>
          <span className="muted cl-when">{shortDate(c.occurredOn)}</span>
          <span className="cl-note">{c.note}</span>
        </li>
      ))}
    </ul>
  );

  const canWrite = res?.status === "ok";
  return (
    <section className="cl" aria-label="Contacts">
      <div className="cl-head">
        <h3 className="h">Contacts</h3>
        {canWrite && !open && <button type="button" className="gtoggle" onClick={() => { setDay(todayLocal()); setOpen(true); }}>Log a contact</button>}
      </div>
      {open && (
        <form className="cl-form" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <label htmlFor="cl-actor">Who
            <input id="cl-actor" value={actor} onChange={(e) => { setTouched(true); setActor(e.target.value); }} maxLength={80} required />
          </label>
          <label htmlFor="cl-day">When
            <input id="cl-day" type="date" value={day} max={todayLocal()} onChange={(e) => setDay(e.target.value)} required />
          </label>
          <label htmlFor="cl-note" className="cl-note-field">Note
            <textarea id="cl-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} rows={2}
              placeholder="Who you spoke with and what they said" required />
          </label>
          <div className="cl-actions">
            <button type="submit" className="cl-save" disabled={saving || !actor.trim() || !note.trim() || !day}>
              {saving ? "Saving…" : "Save"}
            </button>
            <button type="button" className="gtoggle" onClick={() => { setOpen(false); setErr(""); }}>Cancel</button>
            {err && <span className="cl-err">{err}</span>}
          </div>
        </form>
      )}
      {list}
      <p className="muted cl-foot">Your team's entries, not from {SOURCE}.</p>
    </section>
  );
}
