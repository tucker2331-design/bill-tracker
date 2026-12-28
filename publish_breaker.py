"""Publish breaker: a bill tab is never replaced by a SMALLER list within the same session (Standard #2: "on anomalous
data, stop and alert — don't write bad data").

Measured before building (2026-12-19, every state's Metrics_History): about 200 publishes, VA 89 since 2026-11-03, PA 90
since 2026-11-01, CA 20 since 2026-11-18. Within one session the published bill count NEVER went down. The three drops
on record were all session changes: VA 3,645 -> 3,512 on 2026-12-10 was the session read backwards (20261 -> 20251,
audit #163), and VA 3,645 -> 501 on 2026-12-15 and CA 5,040 -> 140 on 2026-12-14 were the new sessions starting. So a
shrink inside a session is a fault (a truncated feed, a partial download, a parse that silently dropped rows), never a
legislature removing bills. A session that goes BACKWARDS is a fault too.

What it does: the job reads the payload of the tab it is about to replace (its own completeness cell) and calls
`judge`. On HOLD, the rows are not written. The payload cell is rewritten as the PRIOR payload plus `publish_held`
(what was refused, why, how many runs in a row) and `publish_held_runs`, so the payload still describes the rows on
screen, and Health shows a counted row. The job also raises a CRITICAL alert.

Un-stick (Standard #8: zero routine maintenance): the SAME BILLS missing on `UNSTICK` runs in a row are accepted as gone and
the list is published, with the acceptance recorded in `publish_breaker` and `publish_removed`. The bills are compared, not the
total: in session the total grows on every run, so "the same lower total three times" never came and the site would have stopped
until new bills outnumbered the lost ones (open_anti_patterns #24). A real removal costs a few runs of delay, never a frozen site.
Bills that go missing while the list still grew are published (nothing says the read was short) and named in the reason.
CANNOT CATCH a source that leaves out the same bills three runs in a row by mistake: they come off, with a WARN, and return
on the first run that lists them. A session is replaced by another only when the new one's time has come and it holds a bill (session_gate.py);
an older session replaces the published one only when the published one's own time has NOT come, so it was a wrong reading.

Session codes compare as text only when they have the same length (VA 20261/20271, PA 2025_0, CA 20252026, NY's
year 2025). A code that is not that state's shape is refused, never guessed at.
"""
import datetime
import hashlib
import json
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import session_gate

UNSTICK = 3


def _session_text(v: Any) -> Optional[str]:
    """A session value as text: NY stores its session as an int year (2025), the others as a code string."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return str(v)
    return v if isinstance(v, str) else None


def missing_bills(published: Sequence[Any], new: Sequence[Any]) -> List[str]:
    """Bill numbers on the published tab that the new list does not have, sorted."""
    return sorted({str(b).strip() for b in published} - {str(b).strip() for b in new} - {""})


def _named(gone: List[str]) -> str:
    return f"{len(gone)} published bill(s) not in it: {', '.join(gone[:5])}{', ...' if len(gone) > 5 else ''}"


def judge(prior: Optional[Dict[str, Any]], session: Any, count: int,
          session_key: str = "session_code", *, state: str, today: datetime.date, new_bills: Optional[Sequence[Any]] = None,
          published: Optional[Callable[[], Sequence[Any]]] = None) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """(publish?, reason, held). `held` is the publish_held record to stamp when publish is False. `session_key` names
    the payload field that holds the session (`session_code`; NY's payload calls it `session_year`). `state` and `today`
    (the legislature's own date) decide which sessions can have begun. `new_bills` are the bill numbers about to be written and
    `published()` reads the ones on the tab; without either, the totals alone are compared. An accepted removal returns the
    record of it as the third value, for `note`."""
    if not isinstance(prior, dict):
        return True, "no prior payload", None
    p_sess, p_count, session = _session_text(prior.get(session_key)), prior.get("records_written"), _session_text(session)
    if not isinstance(p_sess, str) or not isinstance(p_count, int) or not isinstance(session, str) or not session:
        return True, "prior payload has no session or count", None
    if session != p_sess:
        def refuse(kind: str, why: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
            return False, why, {"kind": kind, "session": session, "from_session": p_sess, "count": count, "runs": 1}
        if not session_gate.begun(state, session, today):
            return refuse("session_not_open", f"session {session} cannot have begun by {today}; {p_sess} stays")
        if count < 1:
            return refuse("session_empty", f"session {session} holds no bill yet; {p_sess} stays")
        if not session_gate.begun(state, p_sess, today):
            return True, f"back to {session}: the published session {p_sess} cannot have begun yet", None
        if session < p_sess:
            return refuse("session_backwards", f"session went backwards ({p_sess} -> {session})")
        return True, f"new session ({p_sess} -> {session})", None
    on_tab = list(published() or []) if published is not None and new_bills is not None else []
    gone = missing_bills(on_tab, new_bills or []) if on_tab else None
    if count >= p_count:
        return True, f"ok, but the list grew with {_named(gone)}" if gone else "ok", None
    if gone == []:
        return True, f"ok: the total fell ({p_count} -> {count}) but every published bill is still listed", None
    # What must repeat: the very bills that are missing (as a fingerprint: 5,000 numbers do not fit one cell), else the total.
    same: Any = hashlib.sha256("\n".join(gone).encode()).hexdigest()[:16] if gone else count
    held = prior.get("publish_held") if isinstance(prior.get("publish_held"), dict) else {}
    ours = held.get("kind") == "shrink" and held.get("session") == session
    base = held.get("from") if ours else p_count
    runs = int(held.get("runs", 0)) + 1 if ours and held.get("same", held.get("count")) == same else 1
    what = f"; {_named(gone)}" if gone else ""
    if runs >= UNSTICK:
        return True, f"accepted a lower count after {runs} identical runs ({base} -> {count}{what})", {
            "session": session, "from": base, "count": count, "bills": len(gone) if gone else base - count,
            "sample": (gone or [])[:5]}
    return False, f"bill list shrank within session {session}: {base} -> {count} (run {runs} of {UNSTICK}{what})", {
        "kind": "shrink", "session": session, "from": base, "count": count, "same": same, "runs": runs}


def note(payload: Dict[str, Any], prior: Optional[Dict[str, Any]], why: str, removed: Optional[Dict[str, Any]], now_utc: str,
         session_key: str = "session_code") -> None:
    """Stamp a run that publishes. An accepted removal is carried on every later payload of the session, so a check that looks
    only every few hours (shape_watch) still learns of it."""
    payload["publish_breaker"], payload["publish_held_runs"] = why, 0
    old = (prior or {}).get("publish_removed")
    if removed:
        payload["publish_removed"] = dict(removed, at=now_utc)
    elif isinstance(old, dict) and old.get("session") == _session_text(payload.get(session_key)):
        payload["publish_removed"] = old


def read_prior(ws, cell: str) -> Optional[Dict[str, Any]]:
    """The payload in `cell` of the tab about to be replaced, or None when there is none or it does not parse (then the
    breaker cannot judge, and says so through `judge`'s reason)."""
    raw = ws.acell(cell).value
    if not raw:
        return None
    try:
        v = json.loads(raw)
    except ValueError:
        print(f"::warning::publish breaker: the payload at {cell} does not parse; no baseline this run")
        return None
    return v if isinstance(v, dict) else None


def roster_outdated(comp: Dict[str, Any], prior: Optional[Dict[str, Any]], fresh: bool) -> bool:
    """True when the saved committee list belongs to another session than the bills now published. Without a fresh list the old one is
    kept, which is right within a session; across one it would show last session's members on the new bills. No members is the
    honest answer then. `roster_session` in the payload says whose list is SAVED, "" when unknown
    (a first run, or a payload that did not read), and an unknown one is kept. The payload is written before the
    list, so it keeps the old answer here and `roster_saved` corrects it: a write that fails is then made good by the next run."""
    now, prior = comp.get("session_code"), prior or {}
    was = prior["roster_session"] if "roster_session" in prior else prior.get("session_code") or ""
    comp["roster_session"] = was
    if fresh or not now or not was or was == now:
        return False
    comp["roster_status"] = f"{comp.get('roster_status')}; the list from {was} is not shown for {now}"
    return True


def roster_saved(sheet, tab: str, cell: str, comp: Dict[str, Any]) -> None:
    """After a fresh committee list is saved: say it is this session's. One write, and only when the answer changes."""
    if comp.get("roster_session") != comp.get("session_code"):
        comp["roster_session"] = comp.get("session_code")
        sheet.worksheet(tab).update(values=[[json.dumps(comp, ensure_ascii=False)]], range_name=cell, value_input_option="RAW")


def hold(ws, cell: str, prior: Dict[str, Any], held: Dict[str, Any], reason: str, now_utc: str) -> Dict[str, Any]:
    """Keep the rows on screen and stamp the refusal on the prior payload, in one single-cell write. Returns the payload
    written."""
    stamped = dict(prior)
    stamped["publish_held"] = dict(held, reason=reason, at=now_utc)
    stamped["publish_held_runs"] = held.get("runs", 1)
    stamped["publish_breaker"] = f"held: {reason}"
    ws.update(values=[[json.dumps(stamped, ensure_ascii=False)]], range_name=cell, value_input_option="RAW")
    return stamped
