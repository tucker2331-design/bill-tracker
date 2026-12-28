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

Un-stick (Standard #8: zero routine maintenance): the SAME lower count on `UNSTICK` runs in a row is accepted and
published, with the acceptance recorded in `publish_breaker`. A real removal therefore costs a few runs of delay, never
a frozen site. A backwards session has no un-stick: it cannot be legitimate, so a person looks.

Session codes compare as text only when they have the same length (VA 20261/20271, PA 2025_0, CA 20252026, NY's
year 2025). A different shape is treated as a new session, never guessed at.
"""
import json
from typing import Any, Dict, Optional, Tuple

UNSTICK = 3


def _session_text(v: Any) -> Optional[str]:
    """A session value as text: NY stores its session as an int year (2025), the others as a code string."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return str(v)
    return v if isinstance(v, str) else None


def judge(prior: Optional[Dict[str, Any]], session: Any, count: int,
          session_key: str = "session_code") -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """(publish?, reason, held). `held` is the publish_held record to stamp when publish is False. `session_key` names
    the payload field that holds the session (`session_code`; NY's payload calls it `session_year`)."""
    if not isinstance(prior, dict):
        return True, "no prior payload", None
    p_sess, p_count, session = _session_text(prior.get(session_key)), prior.get("records_written"), _session_text(session)
    if not isinstance(p_sess, str) or not isinstance(p_count, int) or not isinstance(session, str) or not session:
        return True, "prior payload has no session or count", None
    if session != p_sess:
        if len(session) == len(p_sess) and session < p_sess:
            return False, f"session went backwards ({p_sess} -> {session})", {
                "kind": "session_backwards", "session": session, "from_session": p_sess, "count": count, "runs": 1}
        return True, f"new session ({p_sess} -> {session})", None
    if count >= p_count:
        return True, "ok", None
    held = prior.get("publish_held") if isinstance(prior.get("publish_held"), dict) else None
    runs = 1
    if held and held.get("kind") == "shrink" and held.get("session") == session and held.get("count") == count:
        runs = int(held.get("runs", 0)) + 1
    if runs >= UNSTICK:
        return True, f"accepted a lower count after {runs} identical runs ({held.get('from') if held else p_count} -> {count})", None
    base = held.get("from") if held and held.get("kind") == "shrink" and held.get("session") == session else p_count
    return False, f"bill list shrank within session {session}: {base} -> {count} (run {runs} of {UNSTICK})", {
        "kind": "shrink", "session": session, "from": base, "count": count, "runs": runs}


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
