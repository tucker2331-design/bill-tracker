#!/usr/bin/env python3
"""Who gets heard in Virginia's committees, from meeting captions. Results: docs/testing/committee_behaviour.md. Internal research, no AI, nothing on the site.

  python3 tools/calibration/committee_hearings.py rows CAPTION_DIR IA_ROWS.json HEARINGS.json   every bill a committee acted on, killed ones too
  python3 tools/calibration/committee_hearings.py show HEARINGS.json                             the tables
  python3 tools/calibration/committee_hearings.py sample HEARINGS.json N                         N random hearings with what was detected, to check by hand

HEARINGS.json holds caption text, so it stays out of the repo. transcript_predict.py's rows are only the bills that got through that day's vote, so they cannot say who gets heard."""
from __future__ import annotations

import collections
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import transcript_predict as T  # noqa: E402
from committee_behaviour import RENAMED  # noqa: E402

FEW = 20
LIMIT = re.compile(r"\b(?:ONE|TWO|THREE|1|2|3)[ -]MINUTES?\b(?! AGO)|\b(?:30|THIRTY|60|SIXTY|90|NINETY)[ -]SECONDS\b|YOUR TIME (?:IS|HAS)|TIME(?:'S| IS) UP|WRAP (?:IT )?UP|\b(?:BE|KEEP IT|VERY) BRIEF\b")
NAME_ONLY = re.compile(r"(?:JUST|ONLY|STATE|GIVE US|SIMPLY)(?: \w+){0,4} (?:YOUR )?NAMES?(?: \w+){0,3} (?:AND|WITH) (?:\w+ ){0,3}(?:ORGANIZATION|AFFILIATION|WHO|POSITION|SUPPORT|OPPO)|\bME[ -]TOO|\bDITTO")
ASK = re.compile(r"\b(?:ANY|ARE THERE|OTHER|FURTHER)(?: \w+){0,3} QUESTIONS\b|QUESTIONS (?:FROM|FOR|BY|OF) (?:THE )?(?:MEMBERS|COMMITTEE|SUBCOMMITTEE|PATRON)")
MEMBER = re.compile(r"\b(?:SENATOR|DELEGATE) ([A-Z][A-Z'-]{2,})")
REMOTE = re.compile(r"\bONLINE\b|\bVIRTUAL|\bREMOTE(?:LY)?\b|\bUNMUTE\b|\bZOOM\b|\bWEBEX\b")


PUBLIC = re.compile(r"\b[Mm]y name is|\b[Oo]n behalf of (?:the |our )?[A-Z]|\b[Rr]epresenting (?:the )?[A-Z]|\bI'm with (?:the )?[A-Z]")


def read(r: dict) -> dict:
    t = r["text"].upper().replace("&GT;", ">")
    marks = sorted(T.invites(t) + [(m.start(), "") for m in T.CALL_END.finditer(t)] + [(len(t), "")])
    words, people = collections.Counter(), collections.Counter()
    for (a, side), (b, _) in zip(marks, marks[1:]):
        part = t[a:b]
        k = len(part.split())
        words[side] += k if k > 25 else 0
        people[side] += len(T.WITNESS.findall(part))
    rate = r["seconds"] / max(1, len(t.split()))
    n = max(0, len(T.SAYS_AGAINST.findall(t)) - len(T.NOT_AGAINST.findall(t)))
    return {"asked": sorted({s for _, s in marks if s}), "asked_for": any(s in ("for", "either") for _, s in marks), "asked_against": any(s in ("against", "either") for _, s in marks), "sec_for": words["for"] * rate, "sec_against": words["against"] * rate,
            "people_for": people["for"], "people_against": people["against"], "witnesses": len(PUBLIC.findall(r["text"])), "says_against": n > 0, "limit": bool(LIMIT.search(t)), "name_only": bool(NAME_ONLY.search(t)),
            "asked_questions": bool(ASK.search(t)), "members_named": len(MEMBER.findall(t)), "remote": bool(REMOTE.search(t))}


KILLED = re.compile(r"indefinitely|tabl(?:ed|ing)|fail|defeat|strik|stricken|continu|passing by|passed by(?! for the day)|no action", re.I)
VOICE = re.compile(r"voice vote", re.I)
MOVES = re.compile(r"^(?:Reported|Passed by (?:indefinitely|in )|Continued|Tabled|Failed to report|Stricken|Laid on the table|Rereferred|Incorporated|Subcommittee (?:recommends|failed)|Committee substitute|Left)", re.I)


COMMITTEE = re.compile(r"(?:Reported from|indefinitely in|Continued to .*? in|Tabled in|\(defeated\) in|Laid on the table in|Left in) (.+?)(?: with | and re| \(|$)", re.I)


def rows(cap_dir: str, ia_rows: str, out: str) -> None:
    """One row per bill, chamber and day that a committee or subcommittee acted on, with the talk between its number being called and the next bill's."""
    import committee_votes as CV
    from committee_behaviour import SENT
    from corpus import _party_lookup, load
    party, _ = _party_lookup()
    votes = collections.defaultdict(lambda: {"Democratic": [0, 0], "Republican": [0, 0]})
    d = CV.load()
    side = {n: party(n) for n in {v["name"] for v in d["votes"]}}
    for v in d["votes"]:
        if v["venue"] != "floor" and v["opt"] in ("yes", "no") and side[v["name"]] in ("Democratic", "Republican"):
            t = votes[(v["session"], v["vote_id"])][side[v["name"]]]
            t[0] += v["opt"] == "yes"
            t[1] += 1
    took = collections.defaultdict(list)
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        if m and e["venue"] != "floor" and e.get("date"):
            took[(ses, f"{m[1]} {int(m[2])}", T.iso(e["date"]), e["chamber"])].append((e["venue"], e["desc"], votes[(ses, vid)]))
    acted, bills = collections.defaultdict(set), {}
    for b in load()["bills"]:
        if b["bill"][:3] not in ("HB ", "SB ") or b["chief_party"] not in ("Democratic", "Republican"):
            continue
        held, here = "", b["bill"][0]
        for day, t, _ in b["actions"]:
            m = SENT.search(t) or re.search(r"re-?referred to (?:Committee on )?(.+?)(?: \(|$)", t, re.I)
            if MOVES.match(t):
                acted[(day, here)].add(b["bill"])
                m2 = re.match(r"(?:Reported from|Passed by indefinitely in|Continued to .*? in|Tabled in|Failed to report \(defeated\) in|Laid on the table in|Left in) (.+?)(?: with | and re| \(|$)", t, re.I)
                bills[(b["session"], b["bill"], day, here)] = (b, (m2[1].strip() if m2 else held), t)
            if m:
                held = m[1].strip()
            if re.search(r"\bpassed (?:house|senate)\b", t, re.I):      # from here on the other chamber's committees have it
                here = "S" if re.search(r"passed house", t, re.I) else "H"
    lost, keep = collections.Counter(), {}
    with open(ia_rows, encoding="utf-8") as fh:
        items = json.load(fh)
    for date, ident, title, _ in items:
        path = os.path.join(cap_dir, f"{ident}.vtt")
        if not os.path.exists(path) or "session" in ident or " Session" in title:
            continue
        ch = "H" if "-house-" in ident else "S"
        docket = acted.get((date, ch), set())
        if not docket:
            lost["meetings with no committee action that day"] += 1
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            segs = T.segments(fh.read(), docket)
        # which body met: its name says so, or else most of its bills had only that body's vote that day
        only = [{v for v, _, _ in took.get((date[:4], b, date, ch), [])} for b in segs]
        met_sub = "subcommittee" in f"{ident} {title}".lower() or only.count({"subcommittee"}) > only.count({"committee"})
        for bill, seg in segs.items():
            got = bills.get((date[:4], bill, date, ch))
            if not got or not got[1]:
                lost["committee not known"] += 1
                continue
            if len(seg["text"].split()) < 40:
                lost["under 40 words"] += 1
                continue
            b, held, act = got
            rolls = took.get((date[:4], bill, date, ch), [])
            venues = {v for v, _, _ in rolls}
            sub = met_sub if len(venues) > 1 else venues == {"subcommittee"} if venues else bool(re.match("Subcommittee", act, re.I))
            lost["(kept) heard by both bodies that day"] += len(venues) > 1
            rolls = [x for x in rolls if (x[0] == "subcommittee") == sub] or rolls
            venue, desc, t = rolls[-1] if rolls else ("", act, {"Democratic": [0, 0], "Republican": [0, 0]})
            m = COMMITTEE.search(desc) if not sub else None      # the vote itself names the room; the bill may have moved on the same day
            held = m[1].strip() if m else held
            name = RENAMED.get(held, held)
            r = {"session": date[:4], "bill": bill, "date": date, "meeting": ident, "ch": ch, "room": f"{'House' if ch == 'H' else 'Senate'} {name}" + (" subcommittees" if sub else ""), "desc": desc,
                 "killed": bool(KILLED.search(desc)), "roll": bool(rolls), "D": t["Democratic"], "R": t["Republican"], "party": b["chief_party"], "minority": b["standing"] == "minority", "visitor": bill[0] != ch,
                 "chief": b["chief_key"], "title": b["title"], "seconds": seg["seconds"], "text": seg["text"],
                 "place": list(segs).index(bill) / max(1, len(segs) - 1), "bills": len(segs)}
            k = (date, bill, ch, sub)
            if k not in keep or len(r["text"]) > len(keep[k]["text"]):
                lost["same bill, same day, shorter copy"] += k in keep
                keep[k] = r
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(list(keep.values()), fh)
    v = list(keep.values())
    print(len(v), "hearings;", sum(r["killed"] for r in v), "stopped or put off;", len({r["meeting"] for r in v}), "meetings; left out:", dict(lost))


def load_rows(path: str) -> list:
    with open(path, encoding="utf-8") as fh:
        return [r | read(r) for r in json.load(fh)]


def show(rs: list, name: str, val, keep=lambda r: True, pct=True) -> None:
    """Each committee's figure, and whether it repeats between every other meeting day."""
    g = collections.defaultdict(list)
    for r in rs:
        if keep(r):
            g[r["room"]].append((r["date"], float(val(r))))
    a, b = [], []
    for v in g.values():
        days = {d: i % 2 for i, d in enumerate(sorted({d for d, _ in v}))}
        x, y = [z for d, z in v if days[d] == 0], [z for d, z in v if days[d] == 1]
        if min(len(x), len(y)) >= FEW:
            a.append(np.mean(x))
            b.append(np.mean(y))
    r = np.corrcoef(a, b)[0, 1] if len(a) > 4 else float("nan")
    print(f"\n{name}: half the meeting days against the other half, r {r:+.2f} over {len(a)} committees")
    for room, v in sorted(g.items(), key=lambda z: -np.mean([q for _, q in z[1]])):
        z = np.array([q for _, q in v])
        if len(z) >= FEW:
            se = 1.96 * z.std(ddof=1) / len(z) ** .5
            print(f"   {z.mean():5.0%} ±{se:4.0%} of {len(z):4d}  {room}" if pct else f"   {z.mean():6.1f} ±{se:4.1f} over {len(z):4d}  {room}")


QUIET_ROOMS = {"Senate Finance and Appropriations", "Senate Education and Health"}     # Senate rooms that take almost no public comment at the full committee


def compare(rs: list, a: tuple, b: tuple) -> None:
    for name, q in (a, b):
        v = [r for r in rs if q(r)]
        print(f"   {name}: public heard on {sum(r['heard'] for r in v)} of {len(v)} ({np.mean([r['heard'] for r in v]):.0%}); median {np.median([r['seconds'] for r in v]) / 60:.1f} min; stopped or put off {np.mean([r['killed'] for r in v]):.0%}")


def order(rs: list) -> None:
    """The second half of a meeting against the first, meetings of six bills or more, in rooms that hear the public."""
    g = collections.defaultdict(lambda: ([], []))
    for r in rs:
        if r["bills"] >= 6 and ("subcommittees" in r["room"] or (r["ch"] == "S" and r["room"] not in QUIET_ROOMS)):
            g[r["meeting"]][r["place"] > .5].append((min(60, r["seconds"] / 60), r["heard"]))
    both = [(np.mean(a, axis=0), np.mean(b, axis=0)) for a, b in g.values() if a and b]
    for i, name in enumerate(("minutes on a bill", "public heard")):
        d = np.array([b[i] - a[i] for a, b in both])
        print(f"   {name}: first half {np.mean([a[i] for a, _ in both]):.2f}, second half {np.mean([b[i] for _, b in both]):.2f}, z {d.mean() / (d.std(ddof=1) / len(d) ** .5):+.1f} over {len(d)} meetings")


def against(rs: list) -> None:
    """Bills someone spoke against, next to bills in the same room no one did."""
    g = collections.defaultdict(lambda: ([], []))
    for r in rs:
        if r["heard"]:
            g[r["room"]][r["says_against"]].append(r["killed"])
    d, w = [], []
    for x, y in g.values():
        if min(len(x), len(y)) >= 5:
            d.append(np.mean(y) - np.mean(x))
            w.append(1 / (1 / len(x) + 1 / len(y)))
    d, w = np.array(d), np.array(w)
    p = np.mean([r["killed"] for r in rs if r["heard"]])
    n = [[r["killed"] for r in rs if r["heard"] and r["says_against"] == q] for q in (True, False)]
    print(f"\nSomeone said they oppose it: stopped or put off {np.mean(n[0]):.0%} of {len(n[0])}; nobody did: {np.mean(n[1]):.0%} of {len(n[1])}. Same room: {(d * w).sum() / w.sum():+.0%}, "
          f"z {(d * w).sum() / w.sum() / (p * (1 - p) / w.sum()) ** .5:+.1f} over {len(d)} rooms")


def main(what: str, path: str, *rest: str) -> None:
    if what == "rows":
        return rows(path, *rest)
    rs = load_rows(path)
    if what == "sample":
        n = rest[0] if rest else "40"
        rng = np.random.default_rng(1)
        for i in rng.choice(len(rs), int(n), replace=False):
            r = rs[i]
            print(f"\n### {i} {r['bill']} {r['date']} {r['room']} | " + ", ".join(f"{k}={round(r[k]) if isinstance(r[k], float) else r[k]}" for k in ("asked_for", "asked_against", "sec_for", "sec_against", "people_for", "people_against", "limit", "name_only", "asked_questions")) + f"\n{r['text'][:int(3500)]}")
        return
    print(len(rs), "hearings", collections.Counter(r["session"] for r in rs))
    for r in rs:
        r["heard"] = r["witnesses"] > 0 or r["asked_for"] or r["asked_against"]
    heard = lambda r: r["heard"]  # noqa: E731
    sub = lambda r: "subcommittees" in r["room"]  # noqa: E731
    print("\nWhere the public is heard")
    compare(rs, ("House subcommittees", sub), ("House full committees", lambda r: r["ch"] == "H" and not sub(r)))
    compare(rs, ("Senate Finance, and Education and Health", lambda r: r["room"] in QUIET_ROOMS), ("Senate, every other committee", lambda r: r["ch"] == "S" and r["room"] not in QUIET_ROOMS))
    print("\nSenate committees other than those two: a bill's first chamber against its second")
    compare(rs, ("Senate bills", lambda r: r["ch"] == "S" and r["room"] not in QUIET_ROOMS and not r["visitor"]), ("House bills", lambda r: r["ch"] == "S" and r["room"] not in QUIET_ROOMS and r["visitor"]))
    print("\nPlace on the agenda")
    order(rs)
    against(rs)
    show(rs, "Public comment is taken on the bill (someone is asked to speak, or gives a name or group)", heard)
    show(rs, "Where comment is taken: the chair asks for opponents", lambda r: r["asked_against"], heard)
    show(rs, "Where comment is taken: the chair asks for supporters", lambda r: r["asked_for"], heard)
    show(rs, "Where comment is taken: a time limit is mentioned", lambda r: r["limit"], heard)
    show(rs, "Where comment is taken: name and group only", lambda r: r["name_only"], heard)
    show(rs, "Seconds after the call for opponents, when someone answered", lambda r: r["sec_against"], lambda r: r["sec_against"] > 0, False)
    show(rs, "Seconds after the call for supporters, when someone answered", lambda r: r["sec_for"], lambda r: r["sec_for"] > 0, False)
    show(rs, "Members are asked for questions", lambda r: r["asked_questions"])
    show(rs, "Times a member is called by title and name", lambda r: r["members_named"], pct=False)
    show(rs, "Minutes on a bill", lambda r: r["seconds"] / 60, pct=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
