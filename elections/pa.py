"""Pennsylvania's election results for the legislator page: every State House and State Senate race since the
current district map took effect, from OpenElections (elections/openelections.py reads the files).

PENNSYLVANIA RULES (isolated here, Standard #6), each with the runtime check that notices a break:
  * MAP ERA. PA's current House and Senate maps were first used in the 2022 elections (Legislative Reapportionment
    Commission, final plan 2022). FIRST_YEAR = 2022: earlier races were on other lines and are not shown as this
    district's history. Check: none needed for the past; a new map (after the 2030 census) is a new era, and the
    `seat_counties` join below fails loudly when the member feed's counties stop matching the results.
  * SENATE HALVES. Half the Senate is elected each even year: odd-numbered seats in presidential years (2024),
    even-numbered in the others (2022, 2026). Check: `coverage[...]["outside_seats_up"]` — a regular-general race for
    a seat this rule says was not up — must be empty; the job raises otherwise.
  * ONE NOMINEE PER PARTY in a general for a single-seat office (PA Election Code): lines of one party are one
    nominee (elections/openelections.race_rows). Check: `same_party_twice` must be empty after the fold.
  * WHICH COUNTIES MAKE UP A DISTRICT come from PA's own member feed (`palegis.us /{house,senate}/rss/session/members`,
    <parss:County>, e.g. "Crawford County (Part), Forest County and Warren County"). That field is a list in words,
    read here ONLY to decide whether a race is COMPLETE (every county of the district reported rows for it) — it can
    hide or flag a race, never add a number. A county name that is not one of the counties in the results files is
    counted in `seat_counties_unknown` and the run raises (a changed spelling must not mark races complete).
    Measured 2026-12-20: 2024 general HD 65 has no Warren County rows (OpenElections' Warren file lacks the race), so
    HD 65's total is short a whole county; this join is what catches it.
"""
from __future__ import annotations

import collections
import re
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, List, Set, Tuple

from . import openelections as OE

REPO = "openelections/openelections-data-pa"
STATE = "pa"
FIRST_YEAR = 2022
SEATS = {"House": 203, "Senate": 50}          # checked against the member feed at runtime (`seats_in_feed`)
OFFICE = {"House": "State House", "Senate": "State Senate"}
NS = "{https://www.legis.state.pa.us/RSS}"
CHAMBERS = {"house": "House", "senate": "Senate"}


def legislative_general(year: int) -> bool:
    """PA elects its legislature in even years only (House every two years, half the Senate each time)."""
    return year % 2 == 0


def seats_up(year: int) -> Dict[str, List[int]]:
    """Seats elected at the regular general of `year` (PA: every House seat; the Senate half by parity)."""
    odd = year % 4 == 0
    return {"House": list(range(1, SEATS["House"] + 1)),
            "Senate": [d for d in range(1, SEATS["Senate"] + 1) if (d % 2 == 1) == odd]}


def county_names(field: str) -> List[str]:
    """'Crawford County (Part), Forest County and Warren County' -> ['CRAWFORD', 'FOREST', 'WARREN'];
    'Butler and Lawrence Counties (Part)' -> ['BUTLER', 'LAWRENCE']."""
    parts = re.split(r",|\band\b", field or "")
    return [" ".join(re.sub(r"\(parts?\)|\bcount(?:y|ies)\b", " ", p, flags=re.I).split()).upper()
            for p in parts if p.strip()]


def seat_counties(feeds: Dict[str, bytes]) -> Dict[Tuple[str, str], Set[str]]:
    """{(chamber, district): {COUNTY, ...}} from the member feeds (`feeds` = {"house": xml, "senate": xml})."""
    out: Dict[Tuple[str, str], Set[str]] = {}
    for ch, xml in feeds.items():
        for it in ET.fromstring(xml).iter("item"):
            d = (it.findtext(NS + "District") or "").strip().lstrip("0")
            if d.isdigit():
                out[(CHAMBERS[ch], d)] = set(county_names(it.findtext(NS + "County") or ""))
    return out


def pick_files(tree: Iterable[dict]) -> Dict[str, List[dict]]:
    """From the repository tree, the files to read per election date (>= FIRST_YEAR):
    a statewide precinct file when the date has one, else every county precinct file of that date (the 2026
    general is published county by county); each special election's own file. Returns {date|stage|special: [files]}
    plus "unrecognised": names under a year folder that fit no OpenElections name (counted, not read)."""
    statewide: Dict[str, dict] = {}
    by_county: Dict[str, List[dict]] = collections.defaultdict(list)
    specials: Dict[str, List[dict]] = collections.defaultdict(list)
    unrecognised = []
    for t in tree:
        path = t.get("path", "")
        if t.get("type") != "blob" or not path.endswith(".csv") or not path[:4].isdigit() or int(path[:4]) < FIRST_YEAR:
            continue
        name = path.rsplit("/", 1)[-1]
        if "/counties/" in path:
            m = re.match(r"^(\d{8}__[a-z]{2}__(?:general|primary))__[a-z_]+__precinct\.csv$", name)
            if m:
                info = OE.file_info(m.group(1) + "__precinct.csv")
                by_county[f"{info['date']}|{info['stage']}|regular"].append({**t, "info": info, "county_file": True})
            continue                                  # county-level (not precinct) county files: the precinct file covers it
        info = OE.file_info(name)
        if info is None or info["state"] != STATE:
            unrecognised.append(path)
            continue
        if info["special"]:
            specials[f"{info['date']}|{info['stage']}|special|{path}"].append({**t, "info": info})
        elif info["level"] == "precinct":
            statewide[f"{info['date']}|{info['stage']}|regular"] = {**t, "info": info}
    out: Dict[str, List[dict]] = {}
    for key in set(statewide) | set(by_county):
        out[key] = [statewide[key]] if key in statewide else sorted(by_county[key], key=lambda f: f["path"])
    out.update(specials)
    out["unrecognised"] = unrecognised          # type: ignore[assignment]
    return out


def mark_complete(rows: List[dict], seen: Dict[Tuple[str, str, str], Set[str]],
                  counties: Dict[Tuple[str, str], Set[str]], stats: collections.Counter) -> None:
    """Set row["complete"] and row["missing_counties"]: every county of the district reported votes for the race.
    `seen[(date, chamber, district)]` = counties whose rows carried votes for that race."""
    for r in rows:
        want = counties.get((r["chamber"], r["district"]))
        if want is None:
            r["complete"], r["missing_counties"] = False, "district not in the member feed"
            stats["races_seat_not_in_feed"] += 1
            continue
        missing = sorted(want - seen.get((r["date"], r["chamber"], r["district"]), set()))
        r["complete"], r["missing_counties"] = not missing, ", ".join(missing)


HEADER = ["Chamber", "District", "Date", "Stage", "Special", "Contest Party", "Candidate", "Party", "Votes", "Share",
          "Rank", "Candidates", "Margin", "Reconciled", "Complete", "Missing Counties", "Source"]
DISTRICT_HEADER = ["Chamber", "District", "Year", "Office", "D", "R", "Other", "Complete", "Missing Counties", "Source"]


def grid(rows: List[dict]) -> List[list]:
    order = sorted(rows, key=lambda r: (r["chamber"], int(r["district"]), r["date"], r["stage"], r["contest_party"],
                                        r["rank"]))
    return [HEADER] + [[r["chamber"], r["district"], r["date"], r["stage"], "Y" if r["special"] else "",
                        r["contest_party"], r["candidate"], r["party"], r["votes"], r["share"], r["rank"],
                        r["candidates"], r["margin"], "Y" if r["reconciled"] else "N", "Y" if r["complete"] else "N",
                        r["missing_counties"], r["source"]] for r in order]
