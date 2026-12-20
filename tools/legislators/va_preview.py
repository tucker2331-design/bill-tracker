#!/usr/bin/env python3
"""PREVIEW ONLY: one Virginia delegate's approved-page data, assembled offline, so the owner can see a real VA member
in the approved design before the page goes live. Not a production path: production reads LIS and the shared tabs
on a schedule (legislators/ — see docs/ideas/legislator_portfolio.md "Ship plan").

Inputs (all already on disk, nothing fetched):
  LIS bulk files for the closed sessions (dir/<code>/BILLS.CSV, Sponsors.csv, HISTORY.CSV, VOTE.CSV) and the repo's
  cached Members.csv; the cached committee rosters (code -> name); local CSV copies of the VA sheet's
  Bill_Tracker, Legislators and Committee_Roster tabs; the neighbourhood files (web/districts/va/detail/...).
PREVIEW SHORTCUT (production uses LIS's member list per session instead): a member who left before 2026 has no row
in today's Legislators tab, so their party comes from the cached Open States people file by surname (either chamber;
first initial breaks a tie), used only when exactly one person matches; the rest are counted and left out of party
comparisons. (A surname + same-chamber match gave 2025 Delegate Michael J. Jones (D) the party of S. Chris Jones (R)
and flipped the 2025 House majority; found by the inverted majority/minority benchmark, 2026-12-20.)

Usage: python3 tools/legislators/va_preview.py <lis dir> <tabs dir> <member id> <out.json>
"""
from __future__ import annotations

import collections
import csv
import gzip
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from legislators import portfolio as P, va_history as VH  # noqa: E402
from states.va import VA  # noqa: E402

HC = os.path.join(ROOT, "tools", "historical_cache")
PARTY = {"Democratic": "D", "Republican": "R", "Independent": "I"}


def csv_grid(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.reader(f))


def committee_names(code):
    rows = json.load(gzip.open(os.path.join(HC, "va_rosters", f"{code}.json.gz")))["rows"]
    out = {}
    for r in rows:
        no = r["committee_no"]
        if len(no) == 3:                                   # parent committees only (H14); subcommittees add digits
            out[no] = ("House " if no[0] == "H" else "Senate ") + r["committee_name"]
    return out


def unpack_detail(f):
    """The packed neighbourhood file in the page's DETAIL shape: the same rules as web/src/data/legislator_detail.ts
    (which the live page will run at view time): share = count / of, rough = margin / 1.645 / count > 0.30."""
    keys = f["keys"]

    def un(p):
        if p is None:
            return None
        out = {"people": p["p"], "median_income": {"value": p["mi"][0], "moe": p["mi"][1]}}
        for k, (count, moe, of) in zip(keys, p["v"]):
            out[k] = {"count": count, "moe": moe, "of": of, "share": count / of if of else None,
                      "unreliable": bool(count) and moe / 1.645 / count > 0.3}
        return out
    d = f["district"]
    return {**f, "tracts": [{**t, "m": un(t["m"])} for t in f["tracts"]],
            "towns": [{**t, "m": un(t["m"])} for t in f["towns"]], "county": {**f["county"], "m": un(f["county"]["m"])},
            "district": {**un(d["m"]), "places": d["places"], "local": d["local"], "senate_overlap": d["senate_overlap"]}}


def main(lis_dir, tabs_dir, member, out_path):
    leg = csv_grid(os.path.join(tabs_dir, "j_VA_Legislators.csv"))
    hd = leg[0]
    L = [dict(zip(hd, r)) for r in leg[1:]]
    by_id = {x["Member ID"]: x for x in L}
    party = {x["Member ID"]: x["Party"] for x in L}
    chamber_now = {x["Member ID"]: ("H" if x["Chamber"] == "House" else "S") for x in L}
    people = json.load(open(os.path.join(HC, "va", "openstates_va_people.json"), encoding="utf-8"))
    unmatched = collections.Counter()
    sessions, names = [], {}
    for code, label in (("20251", "2025"), ("20261", "2026")):
        read = lambda n, c=code: (gzip.open(os.path.join(HC, "va", c, n + ".gz"), "rt", encoding="latin-1").read()
                                  if n == "Members.csv" else open(os.path.join(lis_dir, c, n), encoding="latin-1").read())
        mem = VH._rows(read("Members.csv"))
        pmap = dict(party)
        for r in mem:
            mid, nm = r["MBR_MBRNO"], " ".join(r["MBR_NAME"].split())
            names.setdefault(mid, nm)
            if pmap.get(mid):
                continue
            parts = [w for w in nm.replace(",", " ").split() if w.rstrip(".").lower() not in ("jr", "sr", "ii", "iii", "iv")]
            sur, first = parts[-1].lower(), parts[0].strip('"').lower()
            # either chamber: members move (a 2025 delegate can be a 2026 senator). Two people sharing a surname
            # are told apart by first initial ("Michael J. Jones" is Mike Jones, not S. Chris Jones).
            hits = [v for k, v in people.items() if k.split()[-1].lower() == sur]
            if len(hits) > 1:
                hits = [v for k, v in people.items() if k.split()[-1].lower() == sur and k[0].lower() == first[0]]
            if len(hits) == 1 and hits[0].get("party") in PARTY:
                pmap[mid] = PARTY[hits[0]["party"]]
            else:
                unmatched[code] += 1
        stats = {}
        sessions.append(VH.closed_session(code, label, read, committee_names(code), pmap, stats))
        print(code, len(sessions[-1]["bills"]), "bills,", len(sessions[-1]["rollcalls"]), "roll calls,", {k: (len(v) if isinstance(v, set) else v) for k, v in stats.items()})
    print("party not matched (left out of party comparisons):", dict(unmatched))
    tab = csv_grid(os.path.join(tabs_dir, "j_VA_Bill_Tracker.csv"))
    open27 = VH.open_session("20271", "2027", tab, party, {**sessions[-1]["chamber_of"], **chamber_now}, VA.chambers)
    y26, y27 = VH.split_years(sessions[-1], open27)
    # carry: 2025 is the benchmark only (no earlier authorized session); 2026 and 2027 are the rows shown
    shown = sessions[:-1] + [y26, y27]
    rates = P.expected_rates(shown)
    carry = P.carry(member, shown, rates)
    for x in L:
        names[x["Member ID"]] = x["Name"]
    me = by_id[member]
    ch = chamber_now[member]
    chamber = "lower" if ch == "H" else "upper"
    dnum = me["District"].zfill(3)
    det_raw = json.load(open(os.path.join(ROOT, "web", "districts", "va", "detail", chamber, f"{dnum}.json")))
    cf = json.load(open(os.path.join(ROOT, "web", "districts", "va", f"{chamber}.json")))
    keys = det_raw["keys"]
    dm = det_raw["district"]["m"]
    measures = {m["k"]: m for m in cf["measures"]}
    facts = []
    for i, k in enumerate(keys):
        count, moe, of = dm["v"][i]
        sc, so = cf["statewide"]["m"][k]
        share, st = (count / of if of else None), (sc / so if so else None)
        facts.append({"k": k, "label": measures[k]["label"], "of": measures[k]["of"], "count": count,
                      "share": round(share, 4) if share is not None else None, "moe": moe,
                      "state": round(st, 4) if st else None,
                      "ratio": round(share / st, 2) if st and share else None})
    facts.sort(key=lambda x: -abs(math.log(x["ratio"])) if x["ratio"] else 0)
    roster = [dict(zip(csv_grid(os.path.join(tabs_dir, "j_VA_Committee_Roster.csv"))[0], r))
              for r in csv_grid(os.path.join(tabs_dir, "j_VA_Committee_Roster.csv"))[1:]]
    seats = sorted({r["CommitteeKey"] for r in roster if r["MemberId"] == member})
    chairs = sorted({r["CommitteeKey"] for r in roster if r["MemberId"] == member and r["Role"] == "Chair"})
    t = P.ties(member, shown, names)
    other = "S" if ch == "H" else "H"
    senators = {x["District"].zfill(3): {"name": x["Name"], "party": x["Party"], "id": x["Member ID"]}
                for x in L if chamber_now[x["Member ID"]] == other}
    same = {x["District"].zfill(3): x["Name"] for x in L if chamber_now[x["Member ID"]] == ch}
    nb = [n["d"] for n in det_raw["neighbors"]]
    first = P.first_session(member, sessions)
    first_year = first[:4] if first else None
    data = {
        "member": {"name": me["Name"], "party": me["Party"]}, "body": ch, "district": dnum,
        "first_session_in_data": first, "seats": seats, "chairs": chairs, "facts": facts,
        "places": det_raw["district"]["places"], "local": det_raw["district"]["local"],
        "senate_overlap": det_raw["district"]["senate_overlap"], "senators": senators,
        "people": dm["p"], "median_income": {"value": dm["mi"][0], "moe": dm["mi"][1]},
        "map": {"state": cf["map"]["paths"], "dims": {"w": cf["map"]["w"], "h": cf["map"]["h"]}},
        "carry": carry, "focus": [], "work": t["work"], "memos": [],
        "votes": P.votes(member, sessions), "names": {d: same[d] for d in nb if d in same},
        "v5": {"legislator": t["legislator"], "first_session": {dnum: first_year}},
    }
    bills = P.bill_rows(member, [y26, y27], [c["session"] for c in carry])
    words = {
        "chamber": "House", "district_label": "House District", "district_abbr": "HD", "state": "Virginia",
        "state_abbr": "VA", "town": "county or city", "towns": "counties and cities", "Town": "County or city",
        "town_head": "By county or city", "span": "2025–27", "votes_source": "LIS roll calls (VOTE.CSV)",
        "towns_info": "Census ACS 2020–24 for each county and independent city. Where one is only partly in the district, its numbers are for the whole county or city, and the share of its land inside the district is shown under its name.",
        "carry_info": "Usual for bills like theirs: how many would have got out of committee if their bills did as well as 2025 bills sent to the same committees by members of the same party standing. The 2026–27 term counts a bill continued from 2026 once. Bill names: LIS's short title.",
        "newest_info": "Their bills this term, newest bill number first. Names are LIS's short titles.",
        "seats_info": "From the House roster (LIS). Chairs are marked.",
        "el_races": "every House race since they took office", "el_need": "needs VA results",
        "el_results_info": "Each bar is that race's share of the vote, 0–100%, with the tick at 50%; one scale for every race. Primary and general sit together under their year. Needs Virginia election results, which are not loaded yet.",
        "el_district_info": "Next election: Virginia House members serve two-year terms, elected in odd years; the general is the first Tuesday after the first Monday in November.",
        "next_election": "Primary June 2027 · general Nov 2, 2027", "data_start": "2025", "el_years": "2025,2023,2021",
        "other_title": "Sen.", "other_district": "Senate District", "other_abbr": "SD", "overlap_label": "Senate overlap",
    }
    port = json.load(open(os.path.join(ROOT, "web", "approved_designs", "legislator_page", "port.json")))
    missing = sorted(set(port["words"]) - set(words))
    if missing:
        raise SystemExit(f"preview words missing: {missing}")
    page = {"DATA": data, "BILLS": bills, "DETAIL": unpack_detail(det_raw), "LINKS": {}, "PA_MEDIAN_INCOME": cf["statewide"]["median_income"],
            "text": {"foot": "Virginia site, preview. Every number in the body is public record: Census ACS 2020–24, Census 2024 maps, NCES, CMS; LIS bills, co-patrons and floor roll calls (2025–27). Elections and the team contact log are not loaded yet.",
                     "where": "Where it is in Virginia"},
            "words": words}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(page, f, ensure_ascii=False)
    print(json.dumps({"member": data["member"], "carry": carry, "votes": data["votes"], "seats": seats, "first": first,
                      "signers": [(x["name"], x["n"], x["times"]) for x in t["legislator"]["signers_pattern"][:5]],
                      "i_sign": [(x["name"], x["n"], x["times"]) for x in t["legislator"]["i_sign_pattern"][:5]],
                      "work": t["work"], "bills": len(bills)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:5])
