"""OpenElections results files -> per-seat state-legislative races. Shared by every state OpenElections covers.

SOURCE (docs/knowledge/election_results_sources.md): GitHub `openelections/openelections-data-<st>`, one CSV per
election, compiled from county and state returns (public records; the repository states no licence, so the page
credits OpenElections and the counties). Read through raw.githubusercontent.com, never a results web page.

CONTRACTS, each with the runtime check that notices when it breaks (Standard #1):
  * FILE NAME. OpenElections names every file `YYYYMMDD__<st>__<stage>[__special-detail]__<level>.csv`
    (README of every state repo). The date and stage come from that name; a name that does not fit is counted in
    `files_unrecognised` and never read as a guess.
  * COLUMNS. Read by header name: `office`, `district`, `candidate`, `party`, `votes` (precinct files also carry
    `county`, `precinct`). A file without them raises — a changed format stops the run, it does not shrink the page.
  * OFFICES. OpenElections' standard office names `State House` and `State Senate` (shared across state repos).
  * DISTRICT. Must be a whole number. A legislative row whose district is blank or `NA` is COUNTED by county in
    `district_unlabelled` (PA 2024: every Philadelphia row) — a hole is published, never shown as "no race".
  * DISTRICT FILL. A county whose rows for one election carry no district (PA 2024 Philadelphia) gets its districts
    from another election of the same district map whose rows DO carry them, by (county, precinct, chamber):
    `precinct_districts` keeps a precinct only when every row with votes names one district (a precinct listed under
    several districts at 0 votes, as PA's 2026 Philadelphia file does, is read by its votes). `fill_districts`
    accepts a donor for a county only if (a) it maps EVERY unlabelled precinct with votes, and (b) every named
    candidate's votes then fall in exactly one district (a candidate runs in one district — the join checks
    itself). A county that fails stays in `district_unlabelled`; one that passes is counted in `district_filled`
    with the donor's date. Measured 2026-12-21: Philadelphia 2024 general House, 1,703 of 1,703 precincts mapped
    from the 2026 general, 0 split, 28 of 28 candidates in one district each.
  * PARTY IN THE NAME. PA's 2024 Philadelphia rows end the candidate's name with the row's own party code
    ("MALCOLM KENYATTA DEM", party DEM). A final word equal to that row's party column is dropped and counted in
    `candidate_party_suffix`; nothing else in a name is touched.
  * PARTY. A short code. A party value longer than PARTY_MAX characters means columns slid (PA 2024 Philadelphia
    rows carry the candidate's name in `party`); counted in `party_anomalies`, the row is not used.
  * ONE PERSON, SEVERAL SPELLINGS. County files spell a candidate their own way ("Bud Cook" / "BUD COOK"). Within
    one race (and, in a primary, one party), names equal after upper-casing and dropping punctuation are one
    candidate, shown with the spelling that carried the most votes; in a general their party lines are summed. Check: a general (one nominee per party) left with two candidates of the
    same party is counted in `same_party_twice` and listed — a spelling the fold did not catch, never hidden.
  * NO-PARTY LINES IN A GENERAL. Some counties omit party for a nominee or label write-ins their own way. Under the
    one-nominee rule, a no-party line with NO_PARTY_RECONCILE or more of the race marks the race `reconciled: False`
    (counted in `races_not_reconciled` and listed); a smaller one joins the total as a write-in tally and is counted
    in `minor_no_party_lines`. A line whose statewide total is 0 votes is dropped and counted (`zero_vote_lines`).
  * NOT CANDIDATES. "Over Votes", "Under Votes" and the like stay out of a race and are counted per label in
    `non_candidate_rows`. Write-ins count toward the race's total (the share's denominator) but are not a candidate.
"""
from __future__ import annotations

import collections
import csv
import io
import re
from typing import Dict, Iterable, List, Optional, Tuple

OFFICES = {"State House": "House", "State Senate": "Senate"}
PARTY_MAX = 6
FILE_NAME = re.compile(r"^(\d{4})(\d{2})(\d{2})__([a-z]{2})__(general|primary|special__general|special__primary)"
                       r"(?:__(state_house|state_senate)__(\d+))?(?:__(precinct|county))?\.csv$")
# Labels OpenElections uses for tallies that are not a person running. Compared case-insensitively, whole value.
NON_CANDIDATES = {"over votes", "under votes", "overvotes", "undervotes", "blank", "total", "total votes",
                  "total votes cast", "times cast", "ballots cast", "registered voters"}
# Votes cast for the office but for no listed person. They count toward the race's total (the share's denominator,
# as on the official returns) and are not a candidate. Over/under votes are not votes for the office: excluded.
WRITE_INS = {"write-ins", "write-in", "write ins", "scattered", "scatter", "not assigned", "unresolved write-in"}
WRITE_IN_WORDS = ("write-in", "write in", "write0in", "writein")   # "Write-In: Scattered", "Write-In Totals", "Write0ins"
# A no-party line in a general (one nominee per party) at or above this share of the race is a real person the
# county left without a party, or an independent: the race cannot be split into people by structure alone, so it is
# published as not reconciled (the page says so) rather than with a wrong share. Below it: a write-in tally.
NO_PARTY_RECONCILE = 0.01
WRITE_IN = ("(write-ins)", "")
REQUIRED = ("office", "district", "candidate", "party", "votes")


def file_info(name: str) -> Optional[dict]:
    """'20241105__pa__general__precinct.csv' -> {date, state, stage, special, level}; None when the name does not fit."""
    m = FILE_NAME.match(name)
    if not m:
        return None
    y, mo, d, st, stage, sp_office, sp_dist, level = m.groups()
    return {"date": f"{y}-{mo}-{d}", "state": st, "stage": stage.replace("special__", ""),
            "special": stage.startswith("special"), "level": level or "",
            "special_seat": (OFFICES.get(sp_office.replace("_", " ").title()), sp_dist) if sp_office else None}


def _int(v: str) -> Optional[int]:
    v = (v or "").replace(",", "").strip()
    if not v:
        return None
    try:
        f = float(v)
    except ValueError:
        return None
    return int(f) if f == int(f) and f >= 0 else None


def name_key(name: str) -> str:
    """'Lisa A. Borowski' and 'LISA A BOROWSKI' -> 'LISA A BOROWSKI'. Only case and punctuation fold; nothing fuzzy."""
    return " ".join(re.sub(r"[^\w\s]", " ", name.upper()).split())


def _rows(text: str):
    rd = csv.DictReader(io.StringIO(text))
    cols = [c.strip().lower() for c in (rd.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in cols]
    if missing:
        raise ValueError(f"DATA_ANOMALY: OpenElections file lacks column(s) {missing}; has {cols}")
    rd.fieldnames = cols
    return rd


PrecinctKey = Tuple[str, str, str]          # (COUNTY, precinct, chamber)


def precinct_districts(text: str) -> Dict[PrecinctKey, str]:
    """{(COUNTY, precinct, chamber): district} from rows that carry a district AND votes. A precinct whose voting rows
    name more than one district is left out (split or ambiguous); the caller's coverage check then refuses it."""
    seen: Dict[PrecinctKey, set] = collections.defaultdict(set)
    for r in _rows(text):
        chamber = OFFICES.get((r.get("office") or "").strip())
        dist = (r.get("district") or "").strip()
        if chamber and dist.isdigit() and (_int(r.get("votes")) or 0) > 0:
            seen[((r.get("county") or "").strip().upper(), (r.get("precinct") or "").strip(), chamber)].add(
                str(int(dist)))
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def fill_districts(text: str, donors: List[Tuple[str, Dict[PrecinctKey, str]]],
                   stats: collections.Counter, target: str = "") -> Dict[PrecinctKey, str]:
    """For each (county, chamber) whose legislative rows in `text` carry no district, the first donor (date, map) in
    `donors` that passes both checks (module doc, DISTRICT FILL). `target` (the filled election's date) labels the
    counters `<target> <COUNTY> <chamber> from <donor date>`. Returns the accepted {precinct key: district}."""
    need: Dict[Tuple[str, str], List[dict]] = collections.defaultdict(list)
    for r in _rows(text):
        chamber = OFFICES.get((r.get("office") or "").strip())
        if chamber and not (r.get("district") or "").strip().isdigit() and (_int(r.get("votes")) or 0) > 0:
            need[((r.get("county") or "").strip().upper(), chamber)].append(r)
    out: Dict[PrecinctKey, str] = {}
    for (county, chamber), rs in sorted(need.items()):
        for date, donor in donors:
            keys = [(county, (r.get("precinct") or "").strip(), chamber) for r in rs]
            if not all(k in donor for k in keys):
                continue
            where: Dict[str, set] = collections.defaultdict(set)
            for k, r in zip(keys, rs):
                cand = " ".join((r.get("candidate") or "").split()).lower()
                if cand and cand not in WRITE_INS and cand not in NON_CANDIDATES and \
                        not any(w in cand for w in WRITE_IN_WORDS):
                    where[name_key(cand)].add(donor[k])
            if any(len(v) > 1 for v in where.values()):
                stats[f"district_fill_refused|{target} {county} {chamber} from {date}"] += 1
                continue
            out.update({k: donor[k] for k in keys})
            stats[f"district_filled|{target} {county} {chamber} from {date}"] += len(rs)
            break
    return out


def read(text: str, stats: collections.Counter,
         seen: Optional[Dict[Tuple[str, str], set]] = None,
         present: Optional[Dict[Tuple[str, str], Dict[Tuple[str, str], set]]] = None,
         fill: Optional[Dict[PrecinctKey, str]] = None,
         ) -> Dict[Tuple[str, str], Dict[Tuple[str, str], int]]:
    """CSV text -> {(chamber, district): {(candidate, party): votes}}. Counts every row it does not use (`stats`).
    `seen`, when given, collects {(chamber, district): {COUNTY}} for counties whose rows carried votes for the race
    (a county file listing every race at 0 votes, as PA's 2026 Philadelphia file does, is not a county reporting).
    `present`, when given, collects {(chamber, district): {(candidate, party): {COUNTY}}}: every county with a row for
    that candidate, votes or not (see `race_rows`, BALLOT PRESENCE). `fill` = accepted districts from
    `fill_districts` for rows that carry none."""
    rd = _rows(text)
    races: Dict[Tuple[str, str], Dict[Tuple[str, str], int]] = collections.defaultdict(collections.Counter)
    for r in rd:
        chamber = OFFICES.get((r.get("office") or "").strip())
        if not chamber:
            stats["other_office_rows"] += 1             # another office (President, U.S. House...): not this table
            continue
        stats["legislative_rows"] += 1
        dist = (r.get("district") or "").strip()
        if not dist.isdigit() and fill:
            dist = fill.get(((r.get("county") or "").strip().upper(), (r.get("precinct") or "").strip(), chamber), dist)
        if not dist.isdigit():
            stats[f"district_unlabelled|{(r.get('county') or '?').strip()}"] += 1
            continue
        party = (r.get("party") or "").strip().upper()
        cand = " ".join((r.get("candidate") or "").split())
        if party and cand.upper().endswith(" " + party):
            cand = cand[:-len(party) - 1].rstrip()
            stats["candidate_party_suffix"] += 1
        if len(party) > PARTY_MAX:
            stats["party_anomalies"] += 1
            continue
        votes = _int(r.get("votes"))
        if votes is None:
            stats["votes_unreadable"] += 1
            continue
        if cand.lower() in WRITE_INS or any(w in cand.lower() for w in WRITE_IN_WORDS):
            races[(chamber, str(int(dist)))][WRITE_IN] += votes
            stats["write_in_rows"] += 1
            continue
        if not cand or cand.lower() in NON_CANDIDATES:
            stats[f"non_candidate_rows|{cand.lower() or '(blank)'}"] += 1
            continue
        races[(chamber, str(int(dist)))][(cand, party)] += votes
        stats["rows_used"] += 1
        if present is not None:
            present.setdefault((chamber, str(int(dist))), {}).setdefault((cand, party), set()).add(
                (r.get("county") or "").strip().upper())
        if seen is not None and votes > 0:
            seen.setdefault((chamber, str(int(dist))), set()).add((r.get("county") or "").strip().upper())
    return races


def race_rows(races: Dict[Tuple[str, str], Dict[Tuple[str, str], int]], info: dict, source: str,
              one_nominee_per_party: bool = False, counts: Optional[collections.Counter] = None,
              seen: Optional[Dict[Tuple[str, str], set]] = None,
              present: Optional[Dict[Tuple[str, str], Dict[Tuple[str, str], set]]] = None) -> List[dict]:
    """One dict per candidate, with the race's share and margin. A primary is one race per party (each party's
    primary is its own contest); a general or special is one race per seat.

    `one_nominee_per_party`: the state's ballot rule that a general lists one candidate per party line for a
    single-seat office (PA: Election Code, one nominee per party). Then every line of one party in a general is
    that party's one nominee, whatever each county called them ("Cathy Spahr" / "Catherine E. Spahr"). Off for a
    state without that rule.

    BALLOT PRESENCE (`seen` + `present`, from `read`): a candidate is on the ballot in every county of the district,
    so every county that reported the race must have a row for every candidate. A candidate missing from a reporting
    county means one person split under two spellings ("Kathy L Rapp" in one county, "Kathy Rapp" in another: the
    2022 and 2026 HD 65 primaries would show her beating herself) or a county that left someone off. Either way
    the race cannot be split into people by structure, so it is marked not reconciled (counted, listed). Pure."""
    out = []
    for (chamber, dist), cands in races.items():
        groups: Dict[str, List[Tuple[str, str, int]]] = collections.defaultdict(list)
        write_in = cands.get(WRITE_IN, 0)
        primary = info["stage"] == "primary"
        # A primary's party IS its contest, so a person is (name, party). In a general, a person is the name: lines
        # for one name are summed (PA lets a candidate cross-file onto two lines; some counties leave party blank),
        # and the party shown is every non-blank line, "DEM/REP" for a cross-filer.
        spellings: Dict[object, collections.Counter] = collections.defaultdict(collections.Counter)
        parties: Dict[object, set] = collections.defaultdict(set)
        where: Dict[object, set] = collections.defaultdict(set)
        race_present = (present or {}).get((chamber, dist), {})
        for (cand, party), v in cands.items():
            if (cand, party) != WRITE_IN:
                key = (name_key(cand), party) if primary else name_key(cand)
                spellings[key][cand] += v
                parties[key].add(party)
                where[key] |= race_present.get((cand, party), set())
        people: Dict[object, collections.Counter] = collections.defaultdict(collections.Counter)
        people_where: Dict[object, set] = collections.defaultdict(set)
        for key, sp in spellings.items():
            party = key[1] if primary else "/".join(sorted(p for p in parties[key] if p))
            merge = (party,) if (not primary and one_nominee_per_party and party) else (key, party)
            people[merge].update(sp)
            people_where[merge] |= where[key]
        for merge, sp in people.items():
            shown = max(sp.items(), key=lambda kv: (kv[1], kv[0]))[0]
            party = merge[-1]
            if sum(sp.values()) == 0:
                if counts is not None:
                    counts["zero_vote_lines"] += 1
                continue
            groups[party if primary else ""].append((shown, party, sum(sp.values())))
        bad: set = set()                               # contests (a primary's party, or "" for a general) not reconciled
        reporting = (seen or {}).get((chamber, dist), set())
        race_votes = sum(sum(sp.values()) for sp in people.values()) + write_in
        if present is not None and reporting and race_votes:
            for merge, sp in people.items():
                # Named write-ins (a few votes, itemised by some counties only) are not on the ballot: only a line
                # with NO_PARTY_RECONCILE or more of the race is held to every reporting county.
                contest = merge[-1] if primary else ""
                if (contest not in bad and sum(sp.values()) / race_votes >= NO_PARTY_RECONCILE
                        and not reporting <= people_where[merge]):
                    bad.add(contest)
                    if counts is not None:
                        counts[f"races_not_reconciled|{info['date']} {chamber} {dist}{' ' + contest if contest else ''}"
                               f" (a candidate absent from {', '.join(sorted(reporting - people_where[merge]))})"] += 1
        if not primary and one_nominee_per_party and "" in groups:
            lines = groups[""]
            seat_total = sum(v for _, _, v in lines) + write_in
            if any(p for _, p, _ in lines):            # nominees present: no-party lines are not a party's nominee
                keep = []
                for cand, party, v in lines:
                    if party:
                        keep.append((cand, party, v))
                    elif seat_total and v / seat_total >= NO_PARTY_RECONCILE:
                        bad.add("")
                        keep.append((cand, party, v))
                    else:
                        write_in += v
                        if counts is not None:
                            counts["minor_no_party_lines"] += 1
                groups[""] = keep
            if "" in bad and counts is not None:
                counts[f"races_not_reconciled|{info['date']} {chamber} {dist} (a no-party line beside the nominees)"] += 1
        for contest, lst in groups.items():
            # A primary file's write-ins carry no party, so they join a primary's total only when one party ran.
            total = sum(v for _, _, v in lst) + (write_in if info["stage"] != "primary" or len(groups) == 1 else 0)
            if total <= 0:                             # no votes at all: nothing to show, never a 0% share
                if counts is not None:
                    counts["contests_without_votes"] += 1
                continue
            lst.sort(key=lambda t: (-t[2], t[0]))
            # Margin = winner minus runner-up, as a share of the total; an unopposed winner's runner-up is the
            # write-in tally (0 when none), so "won by" never claims more than the votes show.
            second = lst[1][2] if len(lst) > 1 else (write_in if total > lst[0][2] else 0)
            margin = (lst[0][2] - second) / total
            for rank, (cand, party, v) in enumerate(lst, 1):
                out.append({"chamber": chamber, "district": dist, "date": info["date"], "stage": info["stage"],
                            "special": info["special"], "contest_party": contest, "candidate": cand, "party": party,
                            "votes": v, "share": round(v / total, 4), "rank": rank,
                            "candidates": len(lst), "margin": round(margin, 4), "reconciled": contest not in bad,
                            "source": source})
    return out


def same_party_twice(rows: Iterable[dict]) -> List[str]:
    """General/special races with two candidates of one party (excluding no-party rows): a spelling the fold missed."""
    seen: Dict[Tuple[str, str, str, str], int] = collections.Counter()
    for r in rows:
        if r["stage"] != "primary":
            for p in filter(None, r["party"].split("/")):
                seen[(r["date"], r["chamber"], r["district"], p)] += 1
    return sorted(f"{d} {c} {dist} {p}" for (d, c, dist, p), n in seen.items() if n > 1)


def summarize(stats: collections.Counter) -> dict:
    """Flatten the per-county / per-label counters into the published completeness payload."""
    out: dict = {"district_unlabelled": {}, "non_candidate_rows": {}, "races_not_reconciled": {},
                 "district_filled": {}, "district_fill_refused": {}}
    for k, v in stats.items():
        if "|" in k:
            group, label = k.split("|", 1)
            out[group][label] = out[group].get(label, 0) + v
        else:
            out[k] = v
    out["district_unlabelled_rows"] = sum(out["district_unlabelled"].values())
    return out


def coverage(rows: Iterable[dict], up: Dict[str, Iterable[int]], date: str) -> dict:
    """Seats with a race on `date` against the seats that were up (the state's rule, e.g. PA Senate: half per
    general), per chamber. `missing` lists each seat up with no race in the file."""
    have: Dict[str, set] = collections.defaultdict(set)
    for r in rows:
        if r["date"] == date:
            have[r["chamber"]].add(int(r["district"]))
    out = {}
    for ch, seats in up.items():
        seats = set(seats)
        out[ch] = {"seats_up": len(seats), "seats_with_race": len(have[ch] & seats),
                   "missing": sorted(seats - have[ch]), "outside_seats_up": sorted(have[ch] - seats)}
    return out


PRESIDENT = "President"
MAJOR = {"DEM": "D", "REP": "R"}


def district_president(text: str, chamber_office: str, stats: collections.Counter,
                       fill: Optional[Dict[PrecinctKey, str]] = None) -> Dict[str, Dict[str, int]]:
    """Presidential votes inside each district of one chamber, from ONE precinct file: a precinct's presidential rows
    join to the district its own legislative rows name (same county + precinct key, same file) — no map, no name.

    Returns {district: {"D": votes, "R": votes, "other": votes}}. Counted, never guessed:
      * `president_precincts_unmapped`: precincts with presidential votes but no numbered district row for this
        chamber (Philadelphia 2024; a Senate seat not up that year).
      * `president_precinct_two_districts`: a precinct key naming two districts of one chamber (a split precinct the
        file does not divide) — its votes are left out rather than given to one side.
      * write-ins and over/under votes are not presidential votes for a candidate: left out of "other"."""
    rd = csv.DictReader(io.StringIO(text))
    rd.fieldnames = [c.strip().lower() for c in (rd.fieldnames or [])]
    if not {"county", "precinct", "office", "district", "party", "votes", "candidate"} <= set(rd.fieldnames):
        raise ValueError("DATA_ANOMALY: precinct file lacks county/precinct columns; cannot join president to districts")
    where: Dict[Tuple[str, str], set] = collections.defaultdict(set)
    pres: Dict[Tuple[str, str], collections.Counter] = collections.defaultdict(collections.Counter)
    for r in rd:
        key = ((r["county"] or "").strip().upper(), (r["precinct"] or "").strip().upper())
        office = (r["office"] or "").strip()
        if office == chamber_office:
            d = (r["district"] or "").strip()
            if not d.isdigit() and fill:
                d = fill.get((key[0], (r["precinct"] or "").strip(), OFFICES[chamber_office]), d)
            if d.isdigit() and (_int(r["votes"]) or 0) > 0:   # a 0-vote row lists a race not on this ballot
                where[key].add(str(int(d)))
        elif office == PRESIDENT:
            cand = (r["candidate"] or "").strip().lower()
            v = _int(r["votes"])
            if v is None or cand in NON_CANDIDATES or cand in WRITE_INS or any(w in cand for w in WRITE_IN_WORDS):
                continue                                   # not a vote for a listed candidate (see docstring)
            pres[key][MAJOR.get((r["party"] or "").strip().upper(), "other")] += v
    out: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for key, votes in pres.items():
        ds = where.get(key, set())
        if len(ds) == 1:
            out[next(iter(ds))].update(votes)
        elif not ds:
            stats["president_precincts_unmapped"] += 1
        else:
            stats["president_precinct_two_districts"] += 1
    stats["president_precincts_mapped"] += sum(1 for k in pres if len(where.get(k, ())) == 1)
    return {d: dict(v) for d, v in out.items()}


REPEAT_FLOOR = 50


def repeated_totals(rows: List[dict]) -> List[Tuple[str, str, str, str]]:
    """Races where a candidate's total in one election EXACTLY equals their total in another election for the same
    seat and stage (at least REPEAT_FLOOR votes). Measured 2026-12-21: 1 of 199 candidates in both PA primaries
    (HD 168, 6,090 and its 63 write-ins, with different precinct numbers beneath) — a copied total in one of the two
    files, and which one cannot be told. Returns (date, chamber, district, stage) for every race involved; the caller
    marks them not reconciled (the page says so) rather than choosing a side."""
    seen: Dict[Tuple[str, str, str, str, int], set] = collections.defaultdict(set)
    for r in rows:
        if r["votes"] >= REPEAT_FLOOR:
            seen[(r["chamber"], r["district"], r["stage"], name_key(r["candidate"]), r["votes"])].add(r["date"])
    out = set()
    for (ch, d, stage, _, _), dates in seen.items():
        if len(dates) > 1:
            out |= {(date, ch, d, stage) for date in dates}
    return sorted(out)
