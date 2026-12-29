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

A bill that was published is never dropped inside its session (2026-12-29). When the source stops listing one, nobody can tell
from the feed whether it was really removed or the source is wrong, so nothing is decided for the reader: the last row we read
stays on the site, `publish_held_runs` keeps counting, and Health stays red with the bills named until the source lists them
again or the session ends. While the whole list is SHORTER, the first `RETRIES` - 1 runs publish nothing (a short read usually
heals itself); after that the fresh rows go out with the missing bills' last rows added, so the site never freezes either.
CANNOT CATCH a bill the source never listed, or listed only between two runs. A row we published under a wrong number by our own
mistake is kept too, and named, until a person fixes the parser and deletes it from the tab. A session is replaced by another only when the new one's time has come and it holds a bill (session_gate.py);
an older session replaces the published one only when the published one's own time has NOT come, so it was a wrong reading.

Session codes compare as text only when they have the same length (VA 20261/20271, PA 2025_0, CA 20252026, NY's
year 2025). A code that is not that state's shape is refused, never guessed at.
"""
import datetime
import json
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import session_gate

RETRIES = 3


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


def _named(gone: List[str], tail: str = " not in it") -> str:
    return f"{len(gone)} published bill(s){tail}: {', '.join(gone[:5])}{', ...' if len(gone) > 5 else ''}"


def judge(prior: Optional[Dict[str, Any]], session: Any, count: int,
          session_key: str = "session_code", *, state: str, today: datetime.date, new_bills: Sequence[Any],
          published: Optional[Callable[[], Sequence[Any]]]) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """(publish?, reason, record). `record` is what to stamp: why nothing was published, or (publish is True) which bills the
    source no longer lists, for `keep_rows`. `session_key` names the payload field that holds the session (`session_code`; NY's
    payload calls it `session_year`). `state` and `today` (the legislature's own date) decide which sessions can have begun.
    `new_bills` are the bill numbers about to be written; `published()` reads the ones on the tab (None = the tab does not exist)."""
    on_tab = [b for b in (published() if published is not None else []) if str(b).strip()]
    if not isinstance(prior, dict):
        return True, (f"ok, but the tab held {len(on_tab)} bills and no readable summary, so nothing could be compared"
                      if on_tab else "no prior payload"), None
    p_sess, p_count, session = _session_text(prior.get(session_key)), prior.get("records_written"), _session_text(session)
    if not isinstance(p_sess, str) or not isinstance(p_count, int) or not isinstance(session, str) or not session:
        return True, "ok, but the last summary names no session or count, so nothing could be compared", None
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
    gone = missing_bills(on_tab, new_bills)
    unnamed = p_count - len(on_tab) if not gone and count < p_count and len(on_tab) < p_count else 0   # rows someone took off the tab
    if not gone and not unnamed:
        return True, "ok", None
    held = prior.get("publish_held") if isinstance(prior.get("publish_held"), dict) else {}
    ours = held.get("kind") == "missing" and held.get("session") == session
    runs = int(held.get("runs", 0)) + 1 if ours else 1
    rec = {"kind": "missing", "session": session, "from": len(set(on_tab)), "count": count, "runs": runs, "bills": len(gone),
           "sample": gone[:5], "gone": gone}
    if unnamed:
        why = f"the tab holds {len(on_tab)} bills where the last summary counted {p_count}, and the source lists {count}"
        if runs < RETRIES:
            return False, f"{why} (run {runs} of {RETRIES})", dict(rec, bills=unnamed)
        return True, f"ok, but {why}; the {unnamed} missing cannot be named", None
    if count < p_count and runs < RETRIES:   # p_count = what the source listed at the last publish, kept bills not included
        return False, f"bill list shrank within session {session}: {_named(gone)} (run {runs} of {RETRIES} before the rest is updated)", rec
    return True, f"the source no longer lists {_named(gone, '')}; each stays as last read (run {runs})", rec


def note(payload: Dict[str, Any], why: str, missing: Optional[Dict[str, Any]], now_utc: str) -> None:
    """Stamp a run that publishes. While bills are missing at the source, `publish_held_runs` keeps counting (Health's limit is 0)."""
    payload["publish_breaker"], payload["publish_held_runs"] = why, missing["runs"] if missing else 0
    if missing:
        payload["publish_held"] = dict({k: v for k, v in missing.items() if k != "gone"}, reason=why, at=now_utc)


def keep_rows(ws, rows: List[List[Any]], missing: Optional[Dict[str, Any]]) -> List[List[Any]]:
    """`rows` plus the last published row of every bill the source no longer lists, matched to today's columns by NAME. A bill
    whose row cannot be found raises: publishing without it would be the silent loss this exists to stop."""
    if not missing:
        return rows
    old = ws.get_values(value_render_option="UNFORMATTED_VALUE")   # numbers and yes/no stay what they are
    at = {str(h).strip(): i for i, h in reversed(list(enumerate(old[0] if old else [])))}
    want, kept = set(missing["gone"]), {}
    for r in old[1:]:
        bill = str(r[0]).strip() if r else ""
        if bill in want and bill not in kept:
            kept[bill] = [r[at[h]] if h in at and at[h] < len(r) else "" for h in (str(x).strip() for x in rows[0])]
    if len(kept) != len(want):
        raise ValueError(f"{len(want) - len(kept)} published bill(s) could not be read back to keep them; nothing is replaced")
    return rows + [kept[b] for b in missing["gone"]]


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
    stamped["publish_held"] = dict({k: v for k, v in held.items() if k != "gone"}, reason=reason, at=now_utc)
    stamped["publish_held_runs"] = held.get("runs", 1)
    stamped["publish_breaker"] = f"held: {reason}"
    ws.update(values=[[json.dumps(stamped, ensure_ascii=False)]], range_name=cell, value_input_option="RAW")
    return stamped
