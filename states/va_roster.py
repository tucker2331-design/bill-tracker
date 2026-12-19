"""Virginia committee rosters — who sits on each standing committee, and in what role, from LIS (2026-12-19).

Brings Virginia level with PA and CA, which have had a `Committee_Roster` tab since November: the War Room lists the
current committee's members and the legislator page shows a member's committee seats. Virginia had neither.

SOURCE (structural, authorized): the LIS Committee API lists the session's committees (CommitteeID, CommitteeNumber
"H08", Name, ChamberCode, ParentCommitteeID); MembersByCommittee/GetCommitteeMembersListAsync lists one committee's
members with MemberNumber ("H0285", the same id the bill tab's Patron ID uses) and CommitteeRoleTitle. The fetching
is tools/roster/roster.RosterFetcher (probe-confirmed 2026-07-17, tested offline); this module only turns its answer
into the shared roster rows. The bulk `CommitteeMembers.csv` was not used: it carries no role (audit #131).

THE KEY. A bill's `Last Committee` is calendar_worker.build_committee_maps' name for the committee's code: "House " /
"Senate " + the Committee API's Name. `committee_key` applies the same rule to the same API fields, so the join in
the browser is exact string equality, as for PA and CA. Runtime check: `bills_committee_without_roster` (bills whose
Last Committee has no roster) is published by the job, never a silent empty list.

Only standing committees (no ParentCommitteeID) are written: a bill's Last Committee is always the parent (a
subcommittee vote refid resolves to its parent code), so subcommittee rosters would be rows no bill can reach.

ROLES are LIS's closed vocabulary (measured on H21: Chair, Vice-Chair, Member). A plain member shows no role, as for
PA and CA; a role outside the set is shown as LIS wrote it and counted (`roster_roles_unrecognised`), never flattened.
"""
from __future__ import annotations

import collections
import json
from typing import Any, Dict, Iterable, List, Set, Tuple

from states.pa_roster import ROSTER_HEADER

ROLE = {"Chair": "Chair", "Vice-Chair": "Vice Chair", "Member": ""}
ROLE_ORDER = {"Chair": 0, "Vice Chair": 1, "": 2}
CHAMBER = {"H": "House", "S": "Senate"}


def committee_key(chamber_code: str, name: str) -> str:
    """('H', 'Courts of Justice') -> 'House Courts of Justice' — calendar_worker.build_committee_maps' full_name rule
    (the string a bill's Last Committee carries). A code outside H/S gets no prefix there either."""
    prefix = CHAMBER.get(chamber_code, "")
    return f"{prefix} {name}" if prefix else name


def directory_of(legislator_rows: List[list]) -> Dict[str, Tuple[str, str, str]]:
    """Legislators tab rows -> {member id: (name, party, district)}, every id a row answers to (its own and the
    Other IDs it lists), so a roster seat reads the same name and party the legislator page shows."""
    if not legislator_rows:
        return {}
    head = legislator_rows[0]
    i_id, i_name, i_party = head.index("Member ID"), head.index("Name"), head.index("Party")
    i_dist, i_other = head.index("District"), head.index("Other IDs (JSON)")
    out: Dict[str, Tuple[str, str, str]] = {}
    width = len(head)
    for r in legislator_rows[1:]:
        r = list(r) + [""] * (width - len(r))    # a short row reads blanks; never dropped (Gemini, PR #318)
        info = (r[i_name], r[i_party], r[i_dist])
        out.setdefault(r[i_id], info)
        try:
            others = json.loads(r[i_other] or "[]")
        except ValueError:
            others = []
        for o in others if isinstance(others, list) else []:
            out.setdefault(str(o), info)
    return out


def build_roster(committees: List[dict], rosters: Dict[object, List[dict]], directory: Dict[str, Tuple[str, str, str]],
                 ) -> Tuple[List[dict], Dict[str, Any]]:
    """RosterFetcher's committees + per-committee assignments -> roster rows (dicts) + counts for the payload."""
    stats: collections.Counter = collections.Counter()
    unknown_roles: Set[str] = set()
    no_directory: Set[str] = set()
    rows: List[dict] = []
    for c in committees:
        if c.get("parent_id") is not None:
            continue
        key = committee_key(c.get("chamber", ""), c.get("name", ""))
        seats = rosters.get(c["committee_id"], [])
        stats["roster_committees"] += 1
        if not seats:
            stats["roster_committees_empty"] += 1
        for a in seats:
            mid = (a.get("member_number") or "").strip()
            if not mid:
                stats["roster_members_unreadable"] += 1
                continue
            title = (a.get("role") or "").strip()
            role = ROLE.get(title)
            if role is None:
                stats["roster_roles_unrecognised"] += 1        # shown as LIS wrote it, counted
                unknown_roles.add(title)
                role = title
            name, party, district = directory.get(mid, ("", "", ""))
            if mid not in directory:
                no_directory.add(mid)                           # LIS's own name, party/district blank; counted
            seq = a.get("voting_sequence")
            rows.append({"chamber": CHAMBER.get(c.get("chamber", ""), c.get("chamber", "")), "key": key,
                         "committee": c.get("name", ""), "member_id": mid,
                         "member": name or (a.get("name") or "").strip(), "party": party, "district": district,
                         "role": role, "_seq": seq if isinstance(seq, int) else 999})
    rows.sort(key=lambda x: (x["key"], ROLE_ORDER.get(x["role"], 3), x["_seq"], x["member"]))
    out: Dict[str, Any] = {k: stats.get(k, 0) for k in ("roster_committees", "roster_committees_empty",
                                                        "roster_members_unreadable", "roster_roles_unrecognised")}
    out.update({"roster_seats": len(rows), "roster_roles_unrecognised_sample": sorted(unknown_roles)[:10],
                "roster_members_without_legislator": len(no_directory),
                "roster_members_without_legislator_sample": sorted(no_directory)[:10],
                "roster_source": "LIS Committee + MembersByCommittee API"})
    return rows, out


def coverage(last_committees: Iterable[str], rows: List[dict]) -> dict:
    """The runtime check on the key: bills whose Last Committee has no roster."""
    keys = {x["key"] for x in rows}
    miss = [k for k in last_committees if k and k not in keys]
    return {"bills_committee_without_roster": len(miss), "committees_without_roster_sample": sorted(set(miss))[:10]}


def roster_rows(rows: List[dict]) -> List[List[str]]:
    return [ROSTER_HEADER] + [[x["chamber"], x["key"], x["committee"], x["member_id"], x["member"], x["party"],
                               x["district"], x["role"]] for x in rows]
