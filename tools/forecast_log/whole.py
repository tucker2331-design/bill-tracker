"""Is what a daily run read whole? Everything it could not read, did not find or had to skip is named here, saved with the day, and told to Slack once (run.py).

Each run also saves a `day` entry, even when nothing else changed. So "no new co-sponsors" can only be read from a day whose entry says every list was read;
a day with no entry was not saved, and forecast_watch.yml says so.

MEASURED on the nine past sessions (2009 to 2026, docs/testing/forecast_log.md), so each of these is a real sign and not a guess:
  * the export says how many documents it holds (totalDocuments), and it was right in all nine.
  * a bill's sponsors are numbered 1, 2, 3 with nothing missing: all 27,000 or so bills since 2013. Every bill has a sponsor.
  * a bill is sent to a committee the day it is filed. At most 29 in a session waited more than a week.
ASSUMED, how it breaks, what notices:
  * a list cut off at the end still counts 1, 2, 3, so it looks like members leaving. Members who left are counted, and many at once on one day is told. How many
    leave on an ordinary day is not known, because the past exports have no dates; MANY_LEFT is a first setting, to be measured in the 2027 session.
  * the export is remade hourly on working days, so STALE_H covers a long holiday weekend.
"""
from __future__ import annotations

import datetime
import zipfile
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

SHARP, A_FEW = .1, 5        # more than this share (and more than a few) gone or unreadable: the whole file is wrong, so nothing is saved from it. Fewer are saved as unknown and told
STALE_H = 96
WAIT_DAYS = 7
MANY_LEFT = 20
REMIND_DAYS = 7             # a problem with the whole file or job is told again after this long. One bill's is told once, then counted every day and in every later message
LISTED_BY = 3               # days after the session opens by which the state should list it


def stamp(text: str) -> datetime.datetime | None:
    """'October 31, 2026 7:30:14 PM EDT', Harrisburg time."""
    try:
        return datetime.datetime.strptime((text or "").rsplit(" ", 1)[0].strip(), "%B %d, %Y %I:%M:%S %p").replace(tzinfo=ZoneInfo("America/New_York"))
    except ValueError:
        return None


def sponsors(bill) -> tuple:
    """([co-sponsors in order, "H|SURNAME|district"], "") or (None, why it can't be read)."""
    rows = list(bill.iter("sponsor"))
    if not rows:
        return None, "no sponsors"
    seq = [(s.get("sequenceNumber") or "").strip() for s in rows]
    if not all(q.isdigit() for q in seq) or sorted(map(int, seq)) != list(range(1, len(seq) + 1)):
        return None, "a sponsor is missing or repeated"
    who = [((s.get("body") or "").strip(), (s.text or "").strip().upper(), (s.get("districtNumber") or s.get("distictNumber") or "").strip()) for s in rows]
    if not all(all(w) for w in who):
        return None, "a sponsor has no name, chamber or district"
    return ["|".join(w) for _q, w in sorted(zip(map(int, seq), who))][1:], ""


def read(session: str, path: str) -> dict:
    """What the export holds: {documents, stamp, lists: {bill: names}, unreadable: {bill: why}}. A file that contradicts its own total raises: nothing in it can be trusted to be whole."""
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".xml")]
        if len(names) != 1:
            raise RuntimeError(f"DATA_ANOMALY: the export should hold one XML file and holds {len(names)}; nothing saved")
        x = ET.fromstring(z.read(names[0]))
    rows, says = list(x.iter("bill")), x.get("totalDocuments") or ""
    if not says.isdigit() or int(says) != len(rows):
        raise RuntimeError(f"DATA_ANOMALY: the export says it holds {says or 'an unknown number of'} documents and holds {len(rows)}; nothing saved")
    made = stamp(x.get("exportDate"))
    out: dict = {"documents": len(rows), "stamp": made.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if made else "unknown", "lists": {}, "unreadable": {}}
    for b in rows:
        if (b.findtext("type") or "").strip() == "B":
            bill = f"{session[:4]}_{(b.findtext('body') or '').strip()}B{int(b.findtext('number') or '')}"
            if bill in out["lists"] or bill in out["unreadable"]:
                raise RuntimeError(f"DATA_ANOMALY: the export lists {bill} twice; nothing saved")
            names, why = sponsors(b)
            if why:
                out["unreadable"][bill] = why
            else:
                out["lists"][bill] = names
    return out


def compare(got: dict, saved: dict) -> tuple:
    """(lists to save, {bill: names that left}, bills on record and not in the export, today or since earlier). saved: {bill: last saved list, None once gone}. An unreadable list is never saved as a change."""
    lists, bad = got["lists"], got["unreadable"]
    gone = sorted(b for b, v in saved.items() if v is not None and b not in lists and b not in bad)
    had = sum(v is not None for v in saved.values())
    for what, n, of in (("gone from the export", len(gone), had), ("unreadable", len(bad), len(lists) + len(bad))):
        if n > max(A_FEW, SHARP * of):
            raise RuntimeError(f"DATA_ANOMALY: {n} of {of} bills are {what}; nothing saved")
    left = {b: sorted(set(saved[b]) - set(v)) for b, v in lists.items() if saved.get(b) and set(saved[b]) - set(v)}
    changed = [{"bill": b, "names": v} for b, v in sorted(lists.items()) if saved.get(b) != v] + [{"bill": b, "names": None} for b in gone]
    return changed, left, sorted(gone + [b for b, v in saved.items() if v is None and b not in lists and b not in bad])


def _some(bills) -> str:
    bills = sorted(bills)
    return ", ".join(bills[:5]) + (f" and {len(bills) - 5} more" if len(bills) > 5 else "")


def problems(got: dict, left: dict, gone: list, lost: dict, now: datetime.datetime) -> dict:
    """{what kind and which: one plain line}. The key says when it is the same problem as yesterday's."""
    out = {}
    for kind, bills, text in (("unreadable", got["unreadable"], "co-sponsor lists could not be read, so they are saved as unknown, not as unchanged"),
                              ("gone", gone, "bills on record are no longer in the state's file"),
                              ("waiting", lost["waiting"], f"bills have no committee {WAIT_DAYS} days after filing, so they have no forecast"),
                              ("undated", lost["undated"], "bills have no filing date, so they have no forecast"),
                              ("no answer", lost["no answer"], "bills got no usable forecast from the locked models"),
                              ("unknown day", lost["unknown day"], "bills left committee on a day that can't be read, so their forecasts can't be scored")):
        for b in bills:
            out[f"{kind} {b}"] = (kind, b, text)
    if got["stamp"] == "unknown":
        out["stamp"] = ("stamp", "", "The state's file no longer says when it was made, so an old copy can't be told from a new one")
    elif (now - datetime.datetime.fromisoformat(got["stamp"].replace("Z", "+00:00"))).total_seconds() > STALE_H * 3600:
        out["stale"] = ("stale", "", f"The state's file was made more than {STALE_H // 24} days ago ({got['stamp']}), so newer co-sponsors and filings are missing")
    if len(left) >= MANY_LEFT:
        out["left"] = ("left", "", f"{len(left)} bills lost co-sponsors in one day, which may be lists cut short")
    return out


def not_listed(session: str, wanted: str, today: datetime.date) -> dict:
    """The state must list the new session within days of its opening: the first Tuesday of January (Pennsylvania Constitution, Article II, section 4)."""
    first = datetime.date(int(wanted[:4]), 1, 1)
    opens = first + datetime.timedelta(days=(1 - first.weekday()) % 7)
    if session < wanted and today > opens + datetime.timedelta(days=LISTED_BY):
        return {"not listed": ("not listed", "", f"The state still lists {session} as its newest session, and {wanted} opened on {opens}. No forecast can be saved until it does")}
    return {}


def to_tell(now: dict, told: dict, today: str) -> tuple:
    """(message lines, the new `told`). told: {key: day it was last told}. New problems are told at once, and those of no single bill again after REMIND_DAYS; one that went away is forgotten, so it is new if it returns."""
    due = [k for k in now if k not in told or not now[k][1] and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(told[k])).days >= REMIND_DAYS]
    by: dict = {}
    for k in due:
        kind, bill, text = now[k]
        by.setdefault(text, []).append(bill)
    lines = [f"{len(b)} {text}: {_some(b)}" if b[0] else text for text, b in by.items()]
    if lines and len(due) < len(now):
        lines.append(f"{len(now) - len(due)} told earlier and still there")
    return lines, {k: today if k in due else told[k] for k in now}
