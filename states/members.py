"""Members, every state: who a sponsor IS (a stable member id) and the directory the legislator page reads (2026-12-19).

Owner (2026-12-19): bring PA and CA to Virginia's level, then implement the legislator page. Virginia's bill tab
carries a Patron ID (LIS member number, e.g. H0308) on every bill and a member_id on every co-patron; PA's and CA's
carried none, so a sponsor could not be linked to anything (0% filled, measured). This module supplies both halves:

  1. THE LINK — a sponsor -> the state's own member id, by the SEAT the source gives (chamber + district during the
     session), checked against the surname the source prints. Never by name alone.
  2. THE DIRECTORY — one row per member (name, chamber, district, party, offices, official page) -> the Legislators
     tab, which the legislator page's header reads.

Source: Open States `people` (public domain, CC0), a plain git checkout of data/<state> — `legislature/*.yml` (serving
now) and `retired/*.yml` (served before). Each person carries dated roles (chamber, district, start, end), aliases,
offices and links; the links carry each state's OWN member id, so the key the site uses is the publisher's:
  * PA — the PA member id (palegis.us …/members/bio/1742/…, the same `memberId` PA's roster feed uses);
  * VA — the LIS member number (house.vga.virginia.gov/members/H0308; legp604.exe?…+mbr+S113), the bill tab's own key;
  * CA — pubinfo has no member id at all, so the Open States person id (the key CA's committee roster already uses).

THE ONE TEXT CHECK (documented heuristic, Standard #1). The link is the seat; the surname only REFUSES. A sponsor at
seat (H, 116) printed "WATRO" links only if exactly one person held that seat during the session AND one of their
surnames (family name or an alias's surname) is WATRO. The check can block a link; it can never create one.
  * Assumes: the source prints a sponsor's surname as the last word (PA "M. MACKENZIE", CA LAST_NAME).
  * Breaks if: a seat changes hands mid-session between two people with the same surname (never seen), or the source
    prints a name Open States does not list as an alias.
  * Runtime check: every refusal is COUNTED by reason (`members_unlinked_by_reason`) and published in the completeness
    payload; Health reads it. Measured 2026-12-19 on PA 2025-26: 260 of 262 sponsor seats link; the 2 refusals are a
    placeholder ("SPONSORS WITHDRAWN", Senate district 600) and one member whose earlier House role Open States
    dropped when he moved to the Senate. Where PA's own members feed also names the seat, the two sources never
    disagreed (0 of 224).
"""
from __future__ import annotations

import datetime
import glob
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

CHAMBER = {"lower": "House", "upper": "Senate"}     # the site's Chamber vocabulary (CA's Assembly is "House" there)
PARTY = {"Democratic": "D", "Republican": "R", "Independent": "I", "Nonpartisan": "NP"}
_SUFFIX = {"JR", "SR", "II", "III", "IV", "V"}
LEGISLATORS_HEADER = ["Member ID", "Name", "Chamber", "District", "Party", "Serving", "Offices (JSON)", "Links (JSON)",
                      "Other IDs (JSON)", "Source", "Data As Of (UTC)", "Email", "Chamber Since"]
# The last two columns were added 2026-12-20 (owner: "senator since or delegate since and no or earlier"; "fill out the
# capitol office info phone number email"). They go AFTER the eleven the site checks, so a site built before them still
# reads the tab (web/src/data/legislators_rules.ts compares the first eleven only).
CONTINUOUS_GAP_DAYS = 92
SOURCE = "Open States people (CC0)"


# ── each state's own member id, read from the links Open States keeps ─────────────────────────────────────────────
_PA_ID = re.compile(r"(?:/members/bio/|_bio\.cfm\?id=|[?&]memberId=|/images/members/\d+/)(\d+)")
_VA_ID = re.compile(r"(?:house\.vga\.virginia\.gov/members/|memberpage\.php\?id=|members\.php\?id=|\+mbr\+|"
                    r"display_image/)([HS])0*(\d{1,4})\b")


def pa_keys(d: dict) -> Set[str]:
    return set(_PA_ID.findall(" ".join(_urls(d))))


def va_keys(d: dict) -> Set[str]:
    """LIS member numbers as the bill tab writes them: a letter and four digits ("H308" and "H0308" are one id)."""
    return {f"{c}{int(n):04d}" for c, n in _VA_ID.findall(" ".join(_urls(d)))}


def ocd_keys(d: dict) -> Set[str]:
    return {d["id"]} if d.get("id") else set()


KEY_FUNCS: Dict[str, Callable[[dict], Set[str]]] = {"PA": pa_keys, "VA": va_keys, "CA": ocd_keys}


def _urls(d: dict) -> List[str]:
    out = [str(x.get("url", "")) for k in ("links", "sources") for x in (d.get(k) or []) if isinstance(x, dict)]
    return out + [str(d.get("image") or "")]


def iso_date(text: str) -> str:
    """'2026-01-14…' or '1/14/2026' -> '2026-01-14'; anything else -> '' (the caller counts it). Sources differ: PA
    and CA write ISO dates in history, Virginia's LIS writes M/D/YYYY."""
    t = (text or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return m.group(0)
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", t)
    if m:
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return ""


def window(dates: Iterable[str], today: datetime.date) -> Tuple[str, str, int]:
    """(start, end, unreadable) over a session's recorded action dates; today..today when there are none yet."""
    iso = [iso_date(d) for d in dates]
    good = sorted(d for d in iso if d)
    if not good:
        return today.isoformat(), today.isoformat(), len(iso)
    return good[0], good[-1], len(iso) - len(good)


# ── people ────────────────────────────────────────────────────────────────────────────────────────────────────────
def fold(text: str) -> str:
    """Upper case with accents off ("Guzmán" -> "GUZMAN"): one source prints them, the other may not."""
    t = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in t if not unicodedata.combining(ch)).upper()


def surname(text: str) -> str:
    """'M. MACKENZIE' -> 'MACKENZIE'; 'Rouse, Aaron R.' -> 'ROUSE'; 'Arthur L Haywood III' -> 'HAYWOOD';
    'Arreguín' -> 'ARREGUIN' (accents folded: one source prints them, the other may not)."""
    t = fold(text)
    if "," in t:
        t = t.split(",")[0]
    words = [w for w in re.split(r"[\s]+", t.replace(".", ". ").strip()) if w and w.rstrip(".") not in _SUFFIX]
    return words[-1].rstrip(".") if words else ""


@dataclass
class Person:
    ocd_id: str
    name: str
    keys: Set[str]
    surnames: Set[str]
    party: str
    roles: List[Tuple[str, str, str, str]]        # (chamber, district, start, end) — dates ISO, "" when open
    offices: List[dict] = field(default_factory=list)
    page: str = ""
    email: str = ""
    aliases: Tuple[str, ...] = ()                # every other spelling Open States lists for this person
    parties: List[Tuple[str, str, str]] = field(default_factory=list)   # (party letter, start, end) — members switch


def _parties(d: dict) -> List[Tuple[str, str, str]]:
    return [(PARTY.get(str(p.get("name", "")), str(p.get("name", ""))[:1]), str(p.get("start_date") or ""),
             str(p.get("end_date") or "")) for p in (d.get("party") or []) if isinstance(p, dict) and p.get("name")]


def _party(d: dict) -> str:
    parties = [p for p in (d.get("party") or []) if isinstance(p, dict)]
    current = [p for p in parties if not p.get("end_date")] or parties
    return PARTY.get(str(current[0].get("name", "")), str(current[0].get("name", ""))[:1]) if current else ""


def person(d: dict, key_fn: Callable[[dict], Set[str]]) -> Optional[Person]:
    """One Open States record -> a Person, or None when it has no id or name (the caller counts it)."""
    if not isinstance(d, dict) or not d.get("id") or not d.get("name"):
        return None
    roles = []
    for r in d.get("roles") or []:
        if isinstance(r, dict) and r.get("type") in CHAMBER and r.get("district") not in (None, ""):
            roles.append((CHAMBER[r["type"]], str(r["district"]).lstrip("0") or "0",
                          str(r.get("start_date") or ""), str(r.get("end_date") or "")))
    names = [d.get("family_name") or d["name"]] + [o.get("name", "") for o in (d.get("other_names") or [])
                                                   if isinstance(o, dict)]
    offices = [{"kind": str(o.get("classification", "")), "address": str(o.get("address") or ""),
                "phone": str(o.get("voice") or "")} for o in (d.get("offices") or []) if isinstance(o, dict)]
    links = [str(x.get("url", "")) for x in (d.get("links") or []) if isinstance(x, dict)]
    email = d.get("email")
    return Person(ocd_id=d["id"], name=str(d["name"]), keys=key_fn(d), surnames={surname(n) for n in names} - {""},
                  party=_party(d), roles=roles, offices=offices, page=links[0] if links else "",
                  email=str(email).strip() if isinstance(email, str) else "", aliases=tuple(names[1:]),
                  parties=_parties(d))


def _full_date(text: str) -> bool:
    try:
        datetime.date.fromisoformat(text[:10])
        return True
    except ValueError:
        return False


def chamber_since(roles: List[Tuple[str, str, str, str]], chamber: str, today: str) -> str:
    """The first day of the member's UNBROKEN service in `chamber` up to `today` (ISO), or "" when it is not on record.

    Seniority is continuous service in one chamber, so the walk goes back from the role held today through earlier roles
    in the same chamber, joining two roles when the earlier one ended at most CONTINUOUS_GAP_DAYS before the later one
    began (a new district after redistricting: VA ended 2024-01-08 and began 2024-01-10; PA 2022-11-30 -> 2022-12-01).
    A longer gap is a break (PA's Ed Neilson left 2014-12-31 and returned 2015-08-25: since 2015).
      * Assumes: Open States records each role's start and end date (measured 2026-12-20: VA 136 of 139 serving
        members have every date the walk needs, PA 246 of 253).
      * Breaks if: a role in the chain has no start date (VA's Mark Obenshain: his first Senate role has none). The
        answer is then "" and the page says the start is not on record; it never guesses an earlier year.
      * Runtime check: the job counts members with no answer (`members_since_unknown`), published in the payload."""
    import datetime as _dt
    mine = sorted((r for r in roles if r[0] == chamber), key=lambda r: (r[2] or "0000", r[3] or "9999"))
    now = [r for r in mine if (r[2] or "0000") <= today and (not r[3] or r[3] >= today)]
    if not now or any(d and not _full_date(d) for r in mine for d in r[2:4]):
        return ""       # a date that is only a year or a month can't be counted from: not on record, counted like the rest
    cur = now[-1]
    while True:
        if not cur[2]:
            return ""
        start = _dt.date.fromisoformat(cur[2][:10])
        prev = [r for r in mine if r is not cur and r[3] and r[3][:10] <= cur[2][:10]
                and (start - _dt.date.fromisoformat(r[3][:10])).days <= CONTINUOUS_GAP_DAYS]
        if not prev:
            return cur[2][:10]
        cur = max(prev, key=lambda r: r[3])


def load_people(state_dir: str, key_fn: Callable[[dict], Set[str]]) -> Tuple[List[Person], List[str]]:
    """Every person who holds or held a seat, plus the files that could not be read (counted, never dropped silently).
    A missing directory raises FileNotFoundError: no checkout is not "no members".

    Open States files a person under the office they hold TODAY: a senator who becomes Lieutenant Governor moves from
    legislature/ to executive/, a delegate who becomes mayor to municipalities/. So every folder is read, and those two
    give only the people with a seat on record (2026-12-28: VA's Ghazala Hashmi and Jay Jones, PA's Austin Davis and
    four Californians were missing while only legislature/ and retired/ were read)."""
    import yaml
    if not os.path.isdir(os.path.join(state_dir, "legislature")):
        raise FileNotFoundError(f"no Open States checkout at {state_dir}")
    people, bad = [], []
    for f in sorted(g for folder in ("legislature", "retired", "executive", "municipalities")
                    for g in glob.glob(os.path.join(state_dir, folder, "*.yml"))):
        try:
            with open(f, encoding="utf-8") as fh:
                p = person(yaml.safe_load(fh), key_fn)
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            p = None
        if p is None:
            bad.append(os.path.basename(f))
        elif not p.roles and os.path.basename(os.path.dirname(f)) in ("executive", "municipalities"):
            continue                             # never a legislator
        else:
            people.append(p)
    return people, bad


# ── the link ──────────────────────────────────────────────────────────────────────────────────────────────────────
class Directory:
    """People who held a seat during [start, end] (ISO dates), indexed by seat."""

    def __init__(self, people: Iterable[Person], start: str, end: str):
        self.start, self.end = start, end
        self.by_seat: Dict[Tuple[str, str], List[Person]] = {}
        self.by_key: Dict[str, Person] = {}
        for p in people:
            for ch, dist, s, e in p.roles:
                if (e or "9999") >= start and (s or "0000") <= end:
                    lst = self.by_seat.setdefault((ch, dist), [])
                    if p not in lst:
                        lst.append(p)
            for k in p.keys:
                self.by_key.setdefault(k, p)

    def resolve(self, chamber: str, district: str, printed: str) -> Tuple[str, str]:
        """(member id, "") or ("", reason). Reasons: no_seat (nobody held it in the window), name_mismatch (somebody
        did, not this surname), no_name (the source printed none), ambiguous (two people match), no_member_id (the person has no id for this state, or
        more than one)."""
        if not chamber or not str(district).strip():
            return "", "no_seat_in_source"   # the source gives no seat (a committee as author, a placeholder row)
        seat = self.by_seat.get((chamber, str(district).lstrip("0") or "0"), [])
        if not seat:
            return "", "no_seat"
        sn = surname(printed)
        if not sn:
            return "", "no_name"      # the source printed no name for the seat (a vacancy row): nothing to check
        hits = [p for p in seat if sn and sn in p.surnames]
        if not hits:
            return "", "name_mismatch"
        if len(hits) > 1:
            return "", "ambiguous"
        if len(hits[0].keys) != 1:
            return "", "no_member_id"
        return next(iter(hits[0].keys)), ""


def link_records(records: List[dict], seats: Dict[str, List[Tuple[str, str, str]]], directory: Directory,
                 check: Optional[Callable[[str, str, str], str]] = None) -> dict:
    """Fill patron_id and each co-patron's member_id IN PLACE from `seats`: bill -> [(chamber, district, printed
    name), …], the chief first, then the co-patrons in the record's order. `check(chamber, district, printed)` is an
    optional second source (PA's own members feed): when it names a DIFFERENT id for the same seat and surname, the
    link is refused as `sources_disagree`. Returns the census (published; Health reads it)."""
    from collections import Counter
    reasons: Counter = Counter()
    linked = total = disagree = 0
    for r in records:
        rows = seats.get(r["bill"], [])
        people = [r] + list(r.get("copatrons") or [])
        for i, (ch, dist, printed) in enumerate(rows[:len(people)]):
            total += 1
            key, why = directory.resolve(ch, dist, printed)
            if key and check is not None:
                other = check(ch, dist, printed)
                if other and other != key:
                    key, why = "", "sources_disagree"
                    disagree += 1
            if key:
                linked += 1
            else:
                reasons[why] += 1
            people[i]["patron_id" if i == 0 else "member_id"] = key
    return {"members_sponsor_seats": total, "members_linked": linked,
            "members_unlinked": total - linked, "members_unlinked_by_reason": dict(sorted(reasons.items())),
            "members_sources_disagree": disagree}


# ── the directory tab ─────────────────────────────────────────────────────────────────────────────────────────────
def primary_key(p: Person, chamber: str) -> str:
    """A person with more than one id (VA gives a delegate who becomes a senator a new LIS number: H0237 -> S0122)
    is listed once, under the id of the chamber they sit in now; the others go in Other IDs, so a bill that names an
    old id still finds them."""
    keys = sorted(p.keys)
    same = [k for k in keys if k[:1] == chamber[:1]]
    return (same or keys)[0] if keys else ""


def legislator_rows(directory: Directory, today: datetime.date, linked_ids: Iterable[str], now_utc: str) -> List[list]:
    """One row per PERSON who held a seat in the session window, is serving today, or is linked from a bill. The
    seat shown is the latest one they held up to today. Sorted by chamber, then district number."""
    iso = today.isoformat()
    want = set(linked_ids)
    out = {}
    seen: Set[str] = set()
    for p in directory.by_key.values():
        if p.ocd_id in seen:
            continue
        seen.add(p.ocd_id)
        held = [r for r in p.roles if (r[2] or "0000") <= iso]
        serving = any(not e or e >= iso for _, _, s, e in held)
        in_window = any((e or "9999") >= directory.start and (s or "0000") <= directory.end for _, _, s, e in p.roles)
        if not (serving or in_window or p.keys & want) or not held:
            continue
        ch, dist, _, _ = max(held, key=lambda r: (r[2], r[3] or "9999"))
        key = primary_key(p, ch)
        out[key] = [key, p.name, ch, dist, p.party, "yes" if serving else "no",
                    _json([o for o in p.offices if o["address"] or o["phone"]]),
                    _json({"page": p.page} if p.page else {}), _json(sorted(p.keys - {key})), SOURCE, now_utc,
                    p.email, chamber_since(p.roles, ch, iso) if serving else ""]
    rows = sorted(out.values(), key=lambda x: (x[2], int(x[3]) if x[3].isdigit() else 9999, x[1]))
    return [LEGISLATORS_HEADER] + rows


def directory_gaps(rows: List[list]) -> dict:
    """Counts of serving members whose page will say a fact is not on record (payload keys; Health can read them)."""
    import json
    col = {h: i for i, h in enumerate(rows[0])} if rows else {}
    serving = [r for r in rows[1:] if r[col["Serving"]] == "yes"] if col else []
    return {"members_serving": len(serving),
            "members_party_missing": sum(1 for r in serving if not r[col["Party"]]),
            "members_since_unknown": sum(1 for r in serving if not r[col["Chamber Since"]]),
            "members_email_missing": sum(1 for r in serving if not r[col["Email"]]),
            "members_capitol_phone_missing": sum(1 for r in serving if not any(
                o.get("kind") == "capitol" and o.get("phone") for o in json.loads(r[col["Offices (JSON)"]])))}


def _json(v) -> str:
    import json
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def write_tab(sheet, rows: List[list], tab: str = "Legislators") -> str:
    """Write the Legislators tab; returns a status for the heartbeat. A list with no members is NOT written — an empty
    answer is not a directory (audit #178: an empty roster replaced a full one and said "ok"); the previous tab stays.

    The replace is ONE values write: the new rows, then blank rows down to the sheet's current last row, so stale
    members below are cleared in the same call. It lands whole or not at all; a clear-then-write would publish an
    empty tab whenever the second call failed (Codex, PR #314)."""
    if len(rows) <= 1:
        print(f"::error::{tab}: no members to write; the previous tab stays")
        return "empty: the previous tab stays"
    import sheet_replace
    sheet_replace.replace_or_create(sheet, tab, rows, width=len(LEGISLATORS_HEADER))
    return "ok"


def fill_parties(records: List[dict], people: List[Person], start: str, end: str) -> dict:
    """A co-sponsor whose party the source left blank gets it from the directory, by member id or by a name that fits one
    party's members (states/member_party.py). The ones still blank are counted and published. Measured
    2026-12-28: California printed 3 of 177 blank, all Blanca E. Rubio, whom its author table spells another way."""
    from states.member_party import PartyBook
    book, filled = PartyBook(people), 0
    for r in records:
        for c in r.get("copatrons") or []:
            if "party" in c and not c["party"] and c.get("name"):
                c["party"] = book.find(c.get("member_id", ""), c["name"], start=start, end=end)[0]
                filled += bool(c["party"])
    left = book.report()
    return {"sponsor_party_filled": filled, "sponsor_party_unknown": left["votes_without_party"],
            "sponsor_party_unknown_sample": left["members_without_party_sample"]}


def link_state(records: List[dict], seats: Dict[str, List[Tuple[str, str, str]]], people_dir: Optional[str],
               key_fn: Callable[[dict], Set[str]], today: datetime.date, now_utc: str, out: dict,
               check: Optional[Callable[[str, str, str], str]] = None, label: str = "") -> dict:
    """The whole step for one state's bill job: load the checkout, link every sponsor, build the Legislators rows
    (into out["legislators"]). Returns the census for the completeness payload. A missing checkout never holds back
    the bills: the ids stay blank and `members_status` says why (Health and the heartbeat read it).

    The window is the session's own span of recorded actions (data-derived, never a calendar constant): anyone who
    held a seat while this session's bills were acted on."""
    # Fail open for the bills (the product), loud for the ids (an enrichment): the run goes on with blank ids, and
    # `members_directory_missing = 1` turns a Health intake row red (Gemini, PR #314: a status string alone is silent).
    if not people_dir:
        print(f"::error::{label} members not linked: no Open States checkout path; sponsor ids stay blank")
        return {"members_status": "failed: no Open States checkout path", "members_directory_missing": 1}
    try:
        people, bad = load_people(people_dir, key_fn)
    except FileNotFoundError as e:
        print(f"::error::{label} members not linked ({e}); sponsor ids stay blank")
        return {"members_status": f"failed: {e}", "members_directory_missing": 1}
    start, end, undated = window((h["date"] for r in records for h in (r.get("history") or []) if h.get("date")),
                                 today)
    directory = Directory(people, start, end)
    stats = link_records(records, seats, directory, check)
    stats.update(fill_parties(records, people, start, end))
    linked = {r["patron_id"] for r in records if r.get("patron_id")} | \
             {c["member_id"] for r in records for c in (r.get("copatrons") or []) if c.get("member_id")}
    out["legislators"] = legislator_rows(directory, today, linked, now_utc)
    if bad:
        print(f"::warning::{len(bad)} Open States {label} file(s) unreadable: {bad[:5]}")
    stats.update({"members_status": "ok", "members_directory_missing": 0, "members_window": [start, end], "members_window_dates_unreadable": undated,
                  "members_people": len(people),
                  "members_files_unreadable": len(bad), "legislator_rows": len(out["legislators"]) - 1,
                  **directory_gaps(out["legislators"])})
    return stats
