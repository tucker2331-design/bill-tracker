"""Pennsylvania's member votes while a session runs: committee and floor, one record per roll call.

WHY TWO SOURCES (researched 2026-12-28, docs/knowledge/pa_votes_sources.md). Pennsylvania's bulk feeds give floor TALLIES
only, and no committee votes. Who voted which way is on one web page per roll call, and we don't
read page by page (owner). Open States reads those pages and gives them back in bulk through its API, with PA's own
roll-call link on every vote. So:
  * who voted how:  Open States API v3, only bills changed since the last run (key and daily cap: tools/text_corpus).
  * is it right, is it whole:  PA's own roll-call RSS. Same roll-call number, and the yes and no counts must agree.
Nothing here is scheduled and nothing is written to a sheet.

ASSUMPTIONS -> what notices
  * every vote carries PA's link, which names the chamber, floor or committee, and the number -> `no_pa_link`
  * the names listed under a vote add up to its own yes and no counts -> `ballots_do_not_add_up`
  * a voter without an Open States id is kept by name and counted, never guessed -> `voters_without_id`
  * Open States has read every floor vote PA lists -> `check_floor`: missing, and different
  * committee votes have NO official feed to check against: only the first two checks cover them
"""
from __future__ import annotations

import collections
import re
import urllib.parse
from typing import Dict, Iterable, List, Optional, Tuple
from xml.etree import ElementTree

PER_PAGE = 20                       # the API's most when votes are included
MAX_PAGES = 60                      # one run's own ceiling; the day's cap lives in tools/text_corpus/budget.py
API = "https://v3.openstates.org"     # the client's own address (tools/text_corpus/openstates.py), named here for the source register
RSS = "https://www.palegis.us/{chamber}/rss/session/votes"
_FLOOR = re.compile(r"^/(house|senate)/roll-calls/summary$")
_COMMITTEE = re.compile(r"^/(house|senate)/committees/roll-call-votes/")
_TALLY = re.compile(r"^(\d+) YEAS \*\*\* (\d+) NAYS\b")      # the feed's one fixed form
SIDE = {"yes": "Y", "no": "N"}


class TooMuch(RuntimeError):
    """More pages than one run may ask for. Nothing partial is returned: a cut-off read looks like votes that don't exist."""


def changed_bills(client, session: str, since: str) -> List[dict]:
    """Every bill Open States changed since `since` (ISO time), with its votes. Whole or an error."""
    out: List[dict] = []
    page = 1
    while True:
        if page > MAX_PAGES:
            raise TooMuch(f"DATA_ANOMALY: more than {MAX_PAGES * PER_PAGE} bills changed since {since}")
        d = client.get("/bills", jurisdiction="Pennsylvania", session=session, updated_since=since,
                       sort="updated_asc", include=["votes", "sources"], per_page=PER_PAGE, page=page)
        if not isinstance(d.get("results"), list) or "pagination" not in d:
            raise RuntimeError("API_FAILURE: Open States answered without results or pagination")
        out += d["results"]
        if page >= int(d["pagination"]["max_page"]):
            total = int(d["pagination"]["total_items"])
            ids = {b["id"] for b in out}
            if len(ids) < total:            # a bill that changed while we read moves to the end and shifts the pages
                raise RuntimeError(f"DATA_ANOMALY: read {len(ids)} bills of {total}")
            return out
        page += 1


def key_of(urls: Iterable[str]) -> Optional[Tuple]:
    """('floor', 'H', '1625') or ('committee', 'S', '19', '616'), from PA's own link; None when there isn't one."""
    for u in urls:
        p = urllib.parse.urlparse(u)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(p.query).items()}
        m = _FLOOR.match(p.path)
        if m and q.get("rcNum"):
            return ("floor", m.group(1)[0].upper(), q["rcNum"])
        m = _COMMITTEE.match(p.path)
        if m and q.get("committeecode") and q.get("rollcallid"):
            return ("committee", m.group(1)[0].upper(), q["committeecode"], q["rollcallid"])
    return None


def roll_calls(bills: Iterable[dict]) -> Tuple[Dict[tuple, dict], collections.Counter]:
    """{(PA key, bill): roll call}. One roll call can cover several bills (a calendar vote), so the bill is in the key."""
    out: Dict[tuple, dict] = {}
    n: collections.Counter = collections.Counter()
    for b in bills:
        bill = b["identifier"].replace(" ", "")
        for v in b.get("votes") or []:
            n["roll_calls"] += 1
            key = key_of(s.get("url", "") for s in v.get("sources") or [])
            if key is None:
                n["no_pa_link"] += 1
                continue
            count = {c["option"]: c["value"] for c in v.get("counts") or []}
            ballots = [((x.get("voter") or {}).get("id") or "", x["voter_name"], x["option"]) for x in v.get("votes") or []]
            side = collections.Counter(o for _i, _n, o in ballots)
            whole = all(side[o] == count.get(o, 0) for o in SIDE)
            n["ballots_do_not_add_up"] += not whole
            n["voters"] += len(ballots)
            n["voters_without_id"] += sum(not i for i, _n, _o in ballots)
            n[key[0]] += 1
            out[key, bill] = {"date": v["start_date"], "motion": v["motion_text"], "yes": count.get("yes", 0), "no": count.get("no", 0),
                              "whole": whole, "ballots": ballots}
    return out, n


def official_floor(rss: bytes) -> Dict[tuple, dict]:
    """PA's own list of floor votes: {(chamber, number): tally, time}. A tally we can't read is None, never 0."""
    out: Dict[tuple, dict] = {}
    for it in ElementTree.fromstring(rss).iter("item"):
        key = key_of([it.findtext("link") or ""])
        if key is None:
            raise RuntimeError("DATA_ANOMALY: a roll call in PA's feed has no number in its link")
        m = _TALLY.match((it.findtext("description") or "").strip())
        out[key[1], key[2]] = {"tally": (int(m[1]), int(m[2])) if m else None, "when": it.findtext("pubDate") or "",
                               "title": (it.findtext("title") or "").strip()}
    return out


def check_floor(rolls: Dict[tuple, dict], official: Dict[tuple, dict], bill_votes: Iterable[tuple]) -> dict:
    """Open States against PA's own feed. `bill_votes`: the official keys known to be votes on a bill (PA also lists
    attendance and nominations, which Open States leaves out on purpose)."""
    ours = {k[1:]: r for (k, _b), r in rolls.items() if k[0] == "floor"}
    both = [k for k in official if k in ours]
    return {"official": len(official), "matched": len(both),
            "different": sorted(k for k in both if official[k]["tally"] != (ours[k]["yes"], ours[k]["no"])),
            "missing": sorted(k for k in bill_votes if k not in ours)}
