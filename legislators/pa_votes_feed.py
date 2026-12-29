"""Pennsylvania's member votes while a session runs: committee and floor, one record per roll call.

WHY TWO SOURCES (researched 2026-12-28, docs/knowledge/pa_votes_sources.md). Pennsylvania's bulk feeds give floor TALLIES
only, and no committee votes. Who voted which way is on one web page per roll call, and we don't
read page by page (owner). Open States reads those pages and gives them back in bulk through its API, with PA's own
roll-call link on every vote. So:
  * who voted how:  Open States API v3, only bills changed since the last run (key and daily cap: tools/text_corpus).
  * is it right, is it whole:  PA's own roll-call RSS. Same roll-call number, and the yes and no counts must agree.
This file only reads and compares; legislators/pa_member_votes.py keeps the result.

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


def changed_bills(client, session: str, since: str, max_pages: int = MAX_PAGES, lost: tuple = (OSError,)) -> Tuple[List[dict], str, str]:
    """(bills with their votes, how far we got, why we stopped before the end or "") for every bill Open States changed since
    `since` (ISO time). Each request asks for bills changed since the newest one already read, not for "page 2": a bill
    that changes while we read would shift the pages and one would be skipped. A run that reaches `max_pages`, or loses
    the connection half way (2026-12-28, after about 50 requests), keeps what it has, because everything older than the
    mark HAS been read; the next run goes on from the mark. A first request that fails raises: nothing was learned."""
    out: Dict[str, dict] = {}
    mark, page = since, 1
    for asked in range(max_pages):
        try:
            d = client.get("/bills", jurisdiction="Pennsylvania", session=session, updated_since=mark,
                           sort="updated_asc", include=["votes", "sources"], per_page=PER_PAGE, page=page)
        except lost as e:                  # only what a lost connection raises: our own mistakes must fail loudly
            if not asked:
                raise
            return list(out.values()), mark, f"API_FAILURE after {asked} requests: {e}"
        if not isinstance(d.get("results"), list) or "pagination" not in d:
            raise RuntimeError("API_FAILURE: Open States answered without results or pagination")
        rows = d["results"]
        stamps = [b["updated_at"] for b in rows]
        if stamps != sorted(stamps):
            raise RuntimeError("DATA_ANOMALY: Open States did not answer oldest change first; reading on could skip bills")
        out.update((b["id"], b) for b in rows)
        if page >= int(d["pagination"]["max_page"]):
            return list(out.values()), max(stamps + [mark]), ""
        if stamps[-1] > mark:
            mark, page = stamps[-1], 1
        else:
            page += 1                           # a whole page changed at the same moment: only the page number moves on
    return list(out.values()), mark, f"TIMING_LAG: more than {max_pages} requests' worth of changes; the next run goes on"


def one_bill(client, session: str, bill: str) -> dict:
    """One bill by its number ("HB12"), for a vote PA lists and we lack."""
    m = re.match(r"^([A-Z]+)(\d+)$", bill)
    if not m:
        raise ValueError(f"not a bill number: {bill!r}")
    return client.bill("Pennsylvania", session, f"{m[1]} {m[2]}", include=("votes", "sources"))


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
        q = urllib.parse.parse_qs(urllib.parse.urlparse(it.findtext("link") or "").query)
        out[key[1], key[2]] = {"session": f"{q.get('sessYr', [''])[0]}_{q.get('sessInd', [''])[0]}", "tally": (int(m[1]), int(m[2])) if m else None, "when": it.findtext("pubDate") or "",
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
