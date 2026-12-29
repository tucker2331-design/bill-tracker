"""Pennsylvania's three locked "will it get out of its first committee" forecasts (rounds 4, 5 and 6), made while a session runs.

The locked files are not edited: this only hands them the state's export as it is today, as one more session after the ones they learned from.
A bill is forecast once, on the first run after its filing day on which the export names its first committee. `late` is the days in between; the
locked test asks about the filing day, so a large `late` means the forecast had longer to look.

ASSUMED, how it breaks, what notices:
  * the export names a bill's committee within days of filing: `waiting_for_committee` and `late` are counted every run.
  * the title and co-sponsor list are today's, not the final ones. That is the point: the past-session tests could only see the final ones.
"""
from __future__ import annotations

import contextlib
import datetime
import glob
import gzip
import json
import os
import pickle
import sys
import tempfile

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "tools", "calibration", "pa"))
import pa_batch3  # noqa: E402
import pa_corpus  # noqa: E402
import pa_fate_v4 as V4  # noqa: E402
import pa_fate_v5 as V5  # noqa: E402
import pa_fate_v6 as V6  # noqa: E402
import pa_frame  # noqa: E402

VERSIONS = {"round 4": V4, "round 5": V5, "round 6": V6}
STREAM = "PA · out of first committee"
SEATS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pa_seats.json.gz")


def locked_ok() -> list:
    """Names of locked parts that differ from what was locked; empty when all three are untouched."""
    bad = []
    for name, m in VERSIONS.items():
        with open(m.FROZEN, encoding="utf-8") as fh:
            want = json.load(fh)["code_sha256"]
        bad += [f"{name}: {k}" for k, v in m.pinned().items() if want.get(k) != v]
    return bad


def seats_loader(live=()):
    """pa_batch3.load()'s two tables, cut down to what the locked code reads from them: each member's first roll call in each committee. The full Open States
    files are 400 MB and stay out of the repo; this gives the same seats (checked 2026-12-29: every seat of every bill). live: the same rows for the
    running session, once its named votes are collected. Until then round 6 uses last session's seats, as it does for any bill filed before a room's first vote."""
    import pandas as pd
    with gzip.open(SEATS, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)["rows"] + [list(r) for r in live]
    E = pd.DataFrame([{"eid": i, "session": r[0], "chamber": r[1], "org": r[2], "date": r[5], "committee": True} for i, r in enumerate(rows)])
    B = pd.DataFrame([(i, r[3], r[4], "yes") for i, r in enumerate(rows)], columns=["eid", "who", "party", "opt"])
    return lambda _F: (E, B, {})


@contextlib.contextmanager
def with_session(session: str, export: str, seats=()):
    """The locked code's own loader, seeing `export` (a zip the state published) as `session`, after every earlier session."""
    earlier = [s for s in pa_corpus.SESSIONS if s < session]
    was = pa_corpus.SESSIONS, pa_corpus.CACHE, pa_corpus._export_path, pa_batch3.load
    data = {s: d for s, d in pa_corpus.load().items() if s in earlier}
    tmp = tempfile.NamedTemporaryFile(suffix=".pkl", delete=False)
    try:
        pa_corpus._export_path = lambda s: export if s == session else was[2](s)
        data[session] = pa_corpus.parse_session(session)
        with tmp:
            pickle.dump({"data": data}, tmp)
        pa_corpus.CACHE = tmp.name
        pa_corpus.SESSIONS = pa_frame.SESSIONS = earlier + [session]
        pa_batch3.load = seats_loader([r for r in seats if r[0] == session])
        yield data
    finally:
        pa_corpus.SESSIONS, pa_corpus.CACHE, pa_corpus._export_path, pa_batch3.load = was
        pa_frame.SESSIONS = was[0]
        os.unlink(tmp.name)


def forecast(session: str, export: str, today: str, done=frozenset(), seats=()) -> tuple:
    """([{bill, filed, committee, late, p: {version: chance}, cosponsors}], counts) for every bill not in `done`. Bills filed today wait a day,
    because round 5 counts how many bills their sponsor files that day."""
    import pandas as pd
    with with_session(session, export, seats) as data:
        F = pa_frame.frame(data).reset_index(drop=True)
        mine = (F.session == session).to_numpy()
        named = (F.cmte != "(none)").to_numpy()
        filed = F.intro.dt.strftime("%Y-%m-%d").fillna("").to_numpy()
        new = mine & ~F.sid.isin(done).to_numpy()
        ready = new & named & (filed != "") & (filed < today) & (F.out.to_numpy() == 0)
        counts = {"bills": int(mine.sum()), "already forecast": int((mine & ~new).sum()), "waiting_for_committee": int((new & ~named).sum()), "filed today": int((new & named & (filed >= today)).sum()),
                  "no filing date": int((new & named & (filed == "")).sum()), "reported before any forecast": int((new & named & (F.out.to_numpy() == 1)).sum()), "forecast now": int(ready.sum())}
        if not ready.any():
            return [], counts
        G, names = V4.inputs(F), V6.signers(F)
        p4, p5 = V5.ahead(F, G, (session,))
        p = {"round 4": p4, "round 5": p5, "round 6": V6.ahead(F, G, [V6.signers_in_room(F, V6.room_seats(F), names)], (session,))}
    day = pd.Timestamp(today)
    return [{"bill": F.sid[i], "filed": filed[i], "committee": F.cmte[i], "late": int((day - F.intro[i]).days), "hard": bool(.2 <= p5[i] < .8),
             "p": {k: round(float(v[i]), 4) for k, v in p.items()}, "cosponsors": len(names[i])} for i in np.flatnonzero(ready)], counts


def cosigners(session: str, export: str) -> dict:
    """{bill: its co-sponsors in list order, "H|SURNAME|district"}. The export has no signing dates, so saving the list daily is the only way to know them."""
    was = pa_corpus._export_path
    try:
        pa_corpus._export_path = lambda s: export
        bills = pa_corpus.parse_session(session)["bills"]
    finally:
        pa_corpus._export_path = was
    return {b["sid"]: [f"{c['body']}|{c['surname']}|{c['district']}" for c in sorted(b["cosponsors"], key=lambda c: int(c["seq"] or 999))] for b in bills}


def changed_lists(saved: dict, now: dict) -> list:
    """[{bill, names}] for lists that are new or different since the last save; a bill gone from the export is noted with names None."""
    return [{"bill": b, "names": v} for b, v in sorted(now.items()) if saved.get(b) != v] + [{"bill": b, "names": None} for b in sorted(saved) if saved[b] is not None and b not in now]


def outcomes(session: str, export: str) -> dict:
    """{bill: day its first committee reported it, or "" (not so far)}; a reported bill whose day can't be read is "unknown"."""
    was = pa_corpus._export_path
    try:
        pa_corpus._export_path = lambda s: export
        bills = pa_corpus.parse_session(session)["bills"]
    finally:
        pa_corpus._export_path = was
    out = {}
    for b in bills:
        d = [a[0] for a in b["actions"] if a[3] == "reported" and a[1] == b["body"] and a[4] == b["first_cmte"] and a[0]] if b["reported1"] else []
        out[b["sid"]] = min(d).isoformat() if d else "unknown" if b["reported1"] else ""
    return out


def saved_export(session: str) -> str:
    (path,) = glob.glob(os.path.join(ROOT, "tools", "historical_cache", "pa", session, "PA-Bill-History-*.zip"))
    return path


def as_of(session: str, day: str, out: str) -> str:
    """For a rehearsal: a past session's export with everything after `day` taken out. Titles and co-sponsor lists can't be turned back; no dated copy exists."""
    import zipfile
    from xml.etree import ElementTree as ET
    with zipfile.ZipFile(saved_export(session)) as z:
        name = z.namelist()[0]
        root = ET.fromstring(z.read(name))
    last = datetime.date.fromisoformat(day)
    up = {c: p for p in root.iter() for c in p}
    for b in list(root.iter("bill")):
        for a in list(b.iter("action")):
            d = pa_corpus._date(a.findtext("date"))
            if d is None or d > last:
                up[a].remove(a)
        if next(b.iter("action"), None) is None:
            up[b].remove(b)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, ET.tostring(root))
    return out
