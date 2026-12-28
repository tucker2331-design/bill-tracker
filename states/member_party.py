"""Which party is this member in? One answer for every member in every state, from the member directory the daily jobs
already check out (Open States people, CC0, data/<state>), never from a saved copy (2026-12-28, anti-pattern #26).

WHY. Virginia's vote history took a member's party from a file saved once and matched by name. Elizabeth Guzman was out
of office when it was saved and Ghazala Hashmi became Lieutenant Governor, so neither was in it. From 2019 to 2026
61,436 of 2,375,084 yes and no votes got no party, and nothing said so. A saved list always goes out of date; a member's id does not.

HOW. `PartyBook(people)` holds everyone who has ever had a seat (states/members.load_people reads every folder, so a
member who left for another office stays). It is asked with whatever the source gives, best first:
  1. the state's own member id, or the Open States person id printed on a vote;
  2. only when the source prints no id: the name, among the people who held a seat in that chamber on that day. A name
     that fits two people of different parties gets no answer.
The party is the one they held on the date asked about: a member who switched keeps the old party on old votes.

NEVER SILENT. Every question is counted. `report()` says how many members and votes got no party, who, and why, and
`alarm` is true when anyone got none. The caller publishes the counts and fails its run, or shows the seat as unknown;
it never drops the member. `other` counts members of neither big party: known, so no alarm.

ASSUMES the directory lists every sitting member with a party. Breaks when Open States is slow to add a new member:
that is `no_such_id` or `no_such_name`, and the alarm. Runs offline; needs only the checkout.
"""
from __future__ import annotations

import collections
import re
from typing import Dict, Iterable, List, Optional, Set, Tuple

from states.members import Person, _SUFFIX, fold, surname

MAIN = ("D", "R")
_SAMPLE = 10


def _tokens(name: str) -> Tuple[str, ...]:
    """'Guzman, Elizabeth R.' and 'Elizabeth R. Guzmán' -> ('ELIZABETH', 'R', 'GUZMAN'). Quoted nicknames are words."""
    name = re.sub(r"\([^)]*\)", " ", name or "")                  # "Jill Vogel (incorporated chief co-patron)"
    name = re.sub(r"\s*-?\s*\bresigned\b.*$", "", name, flags=re.I)  # "Chris Collins-Resigned 6/28/20"
    last, comma, first = name.partition(",")
    if comma and re.sub(r"[^A-Z]", "", fold(first)) not in _SUFFIX:
        name = f"{first} {last}"
    words = re.sub(r"[^A-Z\- ]", " ", fold(name).replace("'", "")).split()
    return tuple(w for w in words if w not in _SUFFIX)


def party_on(person: Person, day: str = "") -> str:
    """The party letter held on `day` (ISO; "" = now). "" when the record names none."""
    dated = person.parties or [(person.party, "", "")]
    if day:
        fits = [p for p, s, e in dated if (s or "0000") <= day <= (e or "9999")]
        bounded = [p for p, s, e in dated if (s or e) and (s or "0000") <= day <= (e or "9999")]
        return (bounded or fits or [""])[0]      # a spell with a date on it says more than one without
    return person.party


class PartyBook:
    def __init__(self, people: Iterable[Person]):
        self.people: List[Person] = [p for p in people if p.roles]
        self.by_id: Dict[str, Person] = {}
        for p in self.people:
            for k in {k.strip() for k in (p.ocd_id, *p.keys) if k and k.strip()}:      # a blank id is nobody
                self.by_id.setdefault(k, p)
        self.by_surname: Dict[str, List[Person]] = collections.defaultdict(list)
        self.names: Dict[str, Set[Tuple[str, ...]]] = {}
        for p in self.people:
            self.names[p.ocd_id] = {t for t in (_tokens(n) for n in (p.name, *p.aliases)) if t}
            for s in p.surnames | {t[-1] for t in self.names[p.ocd_id]}:
                self.by_surname[s].append(p)
        self.placed: collections.Counter = collections.Counter()
        self.missing: Dict[Tuple[str, str], collections.Counter] = {}

    # ── who is it ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _seated(self, p: Person, chamber: str, start: str, end: str) -> bool:
        return any((not chamber or ch == chamber) and (e or "9999") >= start and (s or "0000") <= end
                   for ch, _d, s, e in p.roles)

    def _by_name(self, name: str, chamber: str, start: str, end: str) -> Tuple[List[Person], str]:
        want = _tokens(name)
        if not want:
            return [], "no_name"
        pool = [p for p in self.by_surname.get(want[-1], []) or self.by_surname.get(surname(name), [])
                if self._seated(p, chamber, start, end)]
        if len(want) == 1:                                       # the source printed a surname alone
            return pool, "" if pool else "no_such_name"
        exact = [p for p in pool if want in self.names[p.ocd_id]]
        if exact:
            return exact, ""
        given = want[:-1]                                        # "Ware, R. Lee" is Lee Ware, not Onzlee Ware
        full = [p for p in pool if any(set(given) & set(t[:-1]) - {w for w in given if len(w) == 1}
                                       for t in self.names[p.ocd_id])]
        initial = [p for p in pool if any(t[0][:1] == given[0][:1] for t in self.names[p.ocd_id] if len(t) > 1)]
        # last, a spelling the record lists in full, whatever its dates: they can have holes (Ronnie Campbell's 2020 seat)
        hits = full or initial or [p for p in self.people if want in self.names[p.ocd_id]]
        return hits, "" if hits else "no_such_name"

    def find(self, member_id: str = "", name: str = "", chamber: str = "", start: str = "", end: str = "",
             votes: int = 1) -> Tuple[str, Optional[Person], str]:
        """(party letter, person, "") or ("", person or None, reason). `start`/`end` bound when they were in office (ISO);
        one day is start alone. `votes` weighs the question in the report. Reasons: no_such_id, no_such_name,
        no_name, two_people (the name fits people of different parties), no_party_on_record."""
        start = start or "0000"
        end = end or (start if start != "0000" else "9999")
        member_id = (member_id or "").strip()
        p = self.by_id.get(member_id)
        why = ""
        party = ""
        if p is not None:
            party = party_on(p, "" if end == "9999" else end)
            why = "" if party else "no_party_on_record"
        else:
            hits, why = self._by_name(name, chamber, start, end)
            if member_id and not hits:
                why = "no_such_id"
            if hits:
                sides = {party_on(h, "" if end == "9999" else end) for h in hits}
                p = hits[0] if len(hits) == 1 else None
                if len(sides) > 1:
                    why = "two_people"
                else:
                    party = sides.pop()
                    why = "" if party else "no_party_on_record"
        if party:
            self.placed["votes"] += votes
            self.placed["other"] += votes if party not in MAIN else 0
        else:
            self.missing.setdefault((name or member_id or "(blank)", why), collections.Counter())["votes"] += votes
        return party, p, why

    # ── what must not be silent ───────────────────────────────────────────────────────────────────────────────────
    @property
    def alarm(self) -> bool:
        return bool(self.missing)

    def report(self) -> dict:
        lost = sum(c["votes"] for c in self.missing.values())
        top = sorted(self.missing.items(), key=lambda kv: -kv[1]["votes"])[:_SAMPLE]
        return {"members_without_party": len({n for n, _w in self.missing}), "votes_without_party": lost,
                "votes_asked": lost + self.placed["votes"], "votes_other_party": self.placed["other"],
                "members_without_party_sample": [f"{n}: {why} ({c['votes']})" for (n, why), c in top]}

