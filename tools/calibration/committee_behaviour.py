#!/usr/bin/env python3
"""How Virginia's committees differ, from their votes and bill histories. Results: docs/testing/committee_behaviour.md. Internal research.

  python3 tools/calibration/committee_behaviour.py

One row per bill sent to a committee in its own chamber (first referral). A committee needs 20 cases in a year to be counted that year."""
from __future__ import annotations

import collections
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_party as P  # noqa: E402
import transcript_predict as T  # noqa: E402
from corpus import _party_lookup, load  # noqa: E402

D, R = "Democratic", "Republican"
YEARS = ["2022", "2023", "2024", "2025", "2026"]
SENT = re.compile(r"^(?:Prefiled.*; )?Referred to Committee (?:on|for) (.+?)(?: \(.*)?$", re.I)
RENAMED = {"Health, Welfare and Institutions": "Health and Human Services", "Commerce and Labor": "Labor and Commerce", "Commerce and Energy": "Labor and Commerce",
           "Communications, Technology and Innovation": "Communications, Technology and Innovation"}
FLOOR_CASES = 20


def ending(acts: list) -> str:
    """What the committee did with the bill, reading its own actions in order. The last decisive one before it leaves counts."""
    last = ""
    for _, t, _ in acts:
        if re.match(r"(?:House |Senate )?(?:sub)?committee.*(?:substitute|amendment).* (?:printed|offered)|Fiscal|Bill text|Assigned|Placed|Committee substitute", t, re.I) or re.match(r"(?:House )?Subcommittee (?:recommends|failed)", t, re.I):
            if re.search(r"laying on the table|passing by|striking|continu|incorporat|failed", t, re.I) and re.search("subcommittee", t, re.I):
                last = "stopped by its subcommittee"
            continue
        if re.match(r"Reported from|Discharged|Committee on .* discharged", t, re.I):
            return "reported"
        if re.match(r"Rereferred|Referred from", t, re.I):
            return "sent on"
        if re.search(r"incorporated by|incorporates? into|^Incorporated", t, re.I) and not re.search(r"^Incorporates", t, re.I):
            return "merged into another bill"
        if re.search(r"stricken", t, re.I):
            return "withdrawn"
        if re.match(r"Left in", t, re.I):
            return last or "left with no vote"
        if re.search(r"passed by indefinitely|tabled|failed to report|defeated|no action taken", t, re.I):
            return "stopped by a vote"
        if re.search(r"continued to (?:next session|20\d\d)", t, re.I):
            return "put off to next year"
        if re.search(r"read (?:first|second|third)|passed (?:house|senate)", t, re.I):
            return "reported"
    return last or "unknown"


def referrals() -> list:
    out = []
    for b in load()["bills"]:
        if b["session"] not in YEARS or b["bill"][:2] not in ("HB", "SB") or b["chief_party"] not in (D, R):
            continue
        acts = b["actions"]
        i = next((i for i, a in enumerate(acts) if SENT.search(a[1])), None)
        if i is None or any(re.match("Continued from last session", a[1], re.I) for a in acts[:i + 3]):
            continue
        name = SENT.search(acts[i][1])[1].strip()
        name = RENAMED.get(name, name)
        out.append({"session": b["session"], "bill": b["bill"], "room": f"{'House' if b['bill'][0] == 'H' else 'Senate'} {name}", "minority": b["standing"] == "minority",
                    "party": b["chief_party"], "end": ending(acts[i + 1:]), "chief": b["chief_key"]})
    return out


def half(x: dict, y: dict) -> str:
    k = [c for c in x if c in y]
    return f"r {np.corrcoef([x[c] for c in k], [y[c] for c in k])[0, 1]:+.2f} over {len(k)}" if len(k) > 4 else f"only {len(k)}"


def repeats(name: str, cells: dict) -> None:
    """cells: {(room, year): (hits, cases)}. One year against the next, committees with enough cases in both."""
    v = {k: h / n for k, (h, n) in cells.items() if n >= FLOOR_CASES}
    a, b = [], []
    for (room, y), x in v.items():
        nxt = v.get((room, str(int(y) + 1)))
        if nxt is not None:
            a.append(x)
            b.append(nxt)
    r = np.corrcoef(a, b)[0, 1] if len(a) > 4 else float("nan")
    print(f"\n{name}: one year against the next, r {r:+.2f} over {len(a)} pairs of years")


def table(cells: dict, years=("2024", "2025", "2026")) -> None:
    t = collections.defaultdict(lambda: [0, 0])
    for (room, y), (h, n) in cells.items():
        if y in years:
            t[room][0] += h
            t[room][1] += n
    for room, (h, n) in sorted(t.items(), key=lambda z: -z[1][0] / max(1, z[1][1])):
        if n >= FLOOR_CASES:
            print(f"   {h / n:5.0%} of {n:5d}  ±{1.96 * (h / n * (1 - h / n) / n) ** .5:4.0%}  {room}")


def tally(rows, hit, keep=lambda r: True) -> dict:
    c = collections.defaultdict(lambda: [0, 0])
    for r in rows:
        if keep(r):
            c[(r["room"], r["session"])][0] += bool(hit(r))
            c[(r["room"], r["session"])][1] += 1
    return {k: tuple(v) for k, v in c.items()}


def second_chamber() -> None:
    """How the other chamber's committee ends the bills that already passed one chamber, by year."""
    c = collections.defaultdict(collections.Counter)
    for b in load()["bills"]:
        if b["session"] in YEARS and b["bill"][:2] in ("HB", "SB"):
            acts = b["actions"]
            i = next((k for k, x in enumerate(acts) if re.search(r"\bpassed (?:house|senate)\b", x[1], re.I)), None)
            j = None if i is None else next((k for k in range(i + 1, len(acts)) if SENT.search(acts[k][1])), None)
            if j is not None:
                c[(b["session"], "Senate" if b["bill"][0] == "H" else "House")][ending(acts[j + 1:])] += 1
    print("\nSecond chamber's committee stopped the bill or put it off:")
    for (y, ch), v in sorted(c.items()):
        d = sum(v[x] for x in ("stopped by a vote", "stopped by its subcommittee", "left with no vote", "put off to next year"))
        print(f"   {y} {ch}: {d} of {sum(v.values())} ({d / sum(v.values()):.0%})")


def subcommittee_stands() -> None:
    """House bills: what the full committee did after its subcommittee voted to stop or to report."""
    c = collections.Counter()
    for b in load()["bills"]:
        if b["session"] not in YEARS or b["bill"][:2] != "HB":
            continue
        rec = ""
        for _, t, _ in b["actions"]:
            if re.match("Subcommittee (?:recommends|failed)", t, re.I):
                rec = ("" if re.search(r"continu|strik|incorporat", t, re.I) else "stop" if re.search(r"laying on the table|passing by|failed", t, re.I) else "report")
            elif rec and re.match(r"Reported from", t, re.I):
                c[(rec, "reported")] += 1
                rec = ""
            elif rec and re.match(r"Left in|Tabled in|Passed by indefinitely|Failed to report|Laid on the table|No action|Continued to", t, re.I):
                c[(rec, "not reported")] += 1
                rec = ""
    print("\nHouse subcommittee's vote, then what its full committee did:", dict(c))


def rolls() -> list:
    """Every recorded committee vote on a bill, with each party's side."""
    import committee_votes as CV
    party, _ = _party_lookup()
    d = CV.load()
    side = {n: party(n) for n in {v["name"] for v in d["votes"]}}
    b = collections.defaultdict(lambda: {D: [0, 0], R: [0, 0]})
    for v in d["votes"]:
        if v["opt"] in ("yes", "no") and side[v["name"]] in (D, R):
            b[(v["session"], v["vote_id"])][side[v["name"]]][v["opt"] == "yes"] += 1
    out = []
    for k, e in d["events"].items():
        m = re.search(r"(?:Reported from|Passed by indefinitely in|Continued to .*? in|Tabled in|Failed to report \(defeated\) in|Laid on the table in|recommitted to) (.+?)(?: with | and re| \(|$)", e["desc"])
        if not m or e["venue"] != "committee" or T.iso(e["date"])[:4] != k[0]:
            continue
        v = b[k]
        if min(sum(v[D]), sum(v[R])) < 2:
            continue
        name = RENAMED.get(m[1].strip(), m[1].strip())
        dy, ry = v[D][1] / sum(v[D]), v[R][1] / sum(v[R])
        out.append({"session": k[0], "room": f"{'House' if e['chamber'] == 'H' else 'Senate'} {name}", "both": min(dy, ry) > .5, "line": abs(dy - ry) >= .8, "one_no": 0 < min(v[D][0] + v[R][0], v[D][1] + v[R][1]),
                    "kills": bool(P.STOPS.search(e["desc"])), "bill": e["bill"]})
    return out


def main() -> None:
    rs = referrals()
    print(len(rs), "first referrals;", collections.Counter(r["end"] for r in rs).most_common())
    live = lambda r: r["end"] not in ("sent on", "merged into another bill", "withdrawn", "unknown")  # noqa: E731
    for nm, hit, keep in (("Bills reported", lambda r: r["end"] == "reported", live),
                          ("Minority party's bills reported", lambda r: r["end"] == "reported", lambda r: live(r) and r["minority"]),
                          ("Majority party's bills reported", lambda r: r["end"] == "reported", lambda r: live(r) and not r["minority"]),
                          ("Of the bills that died, left with no recorded vote", lambda r: r["end"] == "left with no vote", lambda r: live(r) and r["end"] != "reported"),
                          ("Of the bills that died, put off to next year", lambda r: r["end"] == "put off to next year", lambda r: live(r) and r["end"] != "reported")):
        c = tally(rs, hit, keep)
        repeats(nm, c)
        table(c)
    v = rolls()
    second_chamber()
    subcommittee_stands()
    print(len(v), "committee roll calls")
    for nm, hit, keep in (("Most of both parties voted yes, on votes to report", lambda r: r["both"], lambda r: not r["kills"]), ("Split on party lines", lambda r: r["line"], lambda r: True)):
        c = tally(v, hit, keep)
        repeats(nm, c)
        table(c)


if __name__ == "__main__":
    main()
