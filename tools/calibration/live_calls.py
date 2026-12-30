#!/usr/bin/env python3
"""War Room member calls for votes that have NOT happened yet: this session's bills, refreshed by a daily job.

serve_calls.py replays a finished session. This file answers the question a lobbyist has in January: the bill is in a
room, the room has not voted, how will each member vote? Same frozen model (booster_2027.predict_boosted, arm C), same
call rule, same tab and row shape; only the inputs are live.

WHICH BILLS GET A LIST. Only one whose next room is known from LIS's own codes, and whose members are known:
  * the committee is the last committee code in the bill's history (HISTORY refid "H14", or a vote id "H14V...");
  * a chamber whose first votes happen in subcommittee (measured from the last session's votes, not typed in: 95% of
    House first votes, 0% of Senate ones) waits for LIS's assignment code ("003" -> subcommittee H14003). Until LIS
    assigns the bill, its page stays blank: the full committee would be the wrong list of people.
  * the members are LIS's roster of that room. "Ex-Officio" members are left out: they do not vote there (Price sat on
    H18003 in 2026 and cast 0 votes in its 12 recorded roll calls). Any role LIS has not used before refuses the room.
Every other bill is counted under its reason. Nothing is filled in with a guess.

WHAT STAYS PUT. A bill's calls are redone daily only until its first vote. Then the last list made BEFORE the vote is
kept as it was and each member's recorded vote is written beside it. A bill that voted before any list was made gets
none, and is counted.

ASSUMPTIONS, how each breaks, and what notices (published in the tab's summary cell under "live"):
  * a room votes with the members LIS lists: `voters_not_listed` of `voters`; over 10% on 200+ ballots fails the run.
  * the model is as right as its record: `calls_right` of `calls_scored`; the job fails under CALLS_FLOOR.
  * recorded votes join to bills by LIS's vote number. HISTORY.CSV, which carried it, froze on 2026-07-30; the per-bill
    events that fill it carry it too (2026-12-29: all 829 recorded votes on the live tab, every one in LIS's 2026 vote file,
    828 with the same count). A vote whose names are not in that file yet is `waiting`, and after 3 days `late` (list_status).
  * every member resolves to one person with a voting record; a new member has none and is called from party and room.
Measured 2026-12-28 on the 2026 files: LIS's codes named the right subcommittee for 984 of 1,009 assigned bills, and
its vote file gave 2,011 of 2,022 first votes ballot for ballot as the training source has them.

  python3 tools/calibration/live_calls.py --dry            # today's bills, print counts, write nothing
  python3 tools/calibration/live_calls.py --out FILE       # same, and save the rows to FILE (never commit or print them)
  python3 tools/calibration/live_calls.py --backtest 2026-01-25   # pretend it is that day; score against what happened
  python3 tools/calibration/live_calls.py --preview        # write to a tab no page reads, to look at before going live
  python3 tools/calibration/live_calls.py                  # write the tab (needs GCP_CREDENTIALS)
"""
from __future__ import annotations

import collections
import csv
import datetime
import gzip
import hashlib
import inspect
import io
import json
import os
import pickle
import re
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo

os.environ["VENUE_FIX"] = "1"                      # before content_votes is imported (venue_fix asserts it took)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
for _p in (os.path.join(ROOT, "tools", "roster"), ROOT, HERE):
    sys.path.insert(0, _p)
import list_status as LS                           # noqa: E402  why a bill has no list, for the page
import serve_calls as SC                           # noqa: E402  the tab, the call rule, the pinned-code check
import first_vote as FV                            # noqa: E402
import content_votes as CVT                        # noqa: E402
import booster_2027 as BC                          # noqa: E402
import corpus as CORPUS                            # noqa: E402
import even_inputs as EI                            # noqa: E402
import summary_memory as SM                        # noqa: E402
import bill_events_fill                            # noqa: E402

COMMITTEE = re.compile(r"^([HS])(\d{1,2})$")                      # referral: "H14", "S2"
ROOM_VOTE = re.compile(r"^([HS])(\d{1,2})(\d{3})?V\d+$")          # a room's vote id: "H14V2610034", "H14003V2610048"
ASSIGNED = re.compile(r"^\d{3}$")                                 # the subcommittee's number inside its committee
ACTION_CODE = re.compile(r"^([HS]\d\d)(\d\d)$")                  # LIS's action code: "S0594" = Senate committee 05, action 94
REFER_ONWARD = "14"                                # its action number for "referred from one committee to another"
TALLY = re.compile(r"\(\d+-Y \d+-N")                              # LIS prints the count on every recorded vote
VOTING_ROLES = {"Chair", "Vice-Chair", "Vice Chair", "Member", ""}   # "" = a plain member on the Committee_Roster tab
NOT_VOTING = {"Ex-Officio"}
PARTY = {"D": "Democratic", "R": "Republican"}
SKIP_TRAIN = {2017, 2018, 2023}                    # as everywhere in this model: no member-level first votes
SUB_SHARE = 0.5                                    # a chamber hears bills in subcommittee first when over half do
MISMATCH_MAX, MISMATCH_MIN_N = 0.10, 200
CALLS_FLOOR, CALLS_FLOOR_MIN_N = 0.85, 1000
LIVE_OUTCOME = "in_progress"
PREVIEW_TAB = SC.TAB + "_Preview"                  # nothing on the site reads it


# ── reading the bill's place from LIS's codes ─────────────────────────────────────────────────────────────────────
def iso(d):
    """'1/20/2026' -> '2026-01-20'; '' when unreadable."""
    try:
        m, day, y = (int(x) for x in (d or "").strip().split("/"))
        return datetime.date(y, m, day).isoformat()
    except ValueError:
        return ""


def corpus_bill(b):
    """'HB12' -> 'HB 12' for a House or Senate bill, else None (resolutions are not modelled)."""
    m = re.match(r"^([HS]B)\s?(\d+)$", (b or "").strip())
    return f"{m[1]} {m[2]}" if m else None


def action_committee(r, codes):
    """The committee LIS's action code names ("S05"), or "" when LIS does not list it or it is the other chamber's."""
    m = ACTION_CODE.match(str(r.get("event_code") or ""))
    return m[1] if m and m[1] in codes.values() and m[1][0] == r.get("code") else ""


def committee_ref(r, codes):
    """The row's committee reference. LIS's committee field, unless LIS's own action code or number says otherwise.

    Rows from LIS's per-bill list carry both. The field is sometimes blank on a referral ("Rereferred to Finance": the row
    points at LIS's number for the committee instead) and sometimes wrong, where the action code was right in all
    1,671 rows we could check (knowledge/lis_api_reference). Measured 2026-12-28 on the 513 carried and new 2027 bills: the field
    alone put 9 in the wrong room for some days before their first vote. codes: {LIS's committee number: "S05"}, from
    LIS's list. A code not on that list, or of the other chamber, changes nothing; HISTORY.CSV rows have neither."""
    ref, to = r["refid"], str(r.get("to") or "")
    code = ACTION_CODE.match(str(r.get("event_code") or ""))
    if not ref and (to.startswith("Committee:") or (code and code[2] == REFER_ONWARD)):
        return codes.get(to.rpartition(":")[2], "")
    return action_committee(r, codes) or ref if COMMITTEE.match(ref) else ref


def place_of(rows, year, codes=None):
    """A bill's history rows (oldest first) -> where it is. Codes only; no wording decides anything here."""
    com = sub = None
    voted = ""                                     # the date of this session's first vote on it
    for r in rows:
        ref = committee_ref(r, codes or {})
        m = COMMITTEE.match(ref)
        v = ROOM_VOTE.match(ref)
        if m or v:
            now = (m or v)[1] + (m or v)[2].zfill(2)
            if now != com or m:                    # a new referral clears the old assignment
                com, sub = now, None
        elif ASSIGNED.match(ref) and (com or action_committee(r, codes or {})):
            com = action_committee(r, codes or {}) or com      # the assignment's own code names its committee
            sub = com + ref
        if r["date"][:4] == str(year) and (v or TALLY.search(r["action"])):
            voted = voted or r["date"]
    return {"committee": com, "sub": sub, "voted": voted}


def sub_first_chambers(rolls, year):
    """Chambers whose bills get their first vote in a subcommittee, measured on the latest full year before `year`."""
    first = {}
    for s, b, vid, date, ven, _bal in rolls:
        if s.isdigit() and int(s) < year and (date or "9999") < first.get((s, b), ("9999",))[0]:
            first[(s, b)] = (date, ven)
    last = max(int(s) for s, _b in first)
    n = collections.Counter((b[0], v == "sub") for (s, b), (_d, v) in first.items() if int(s) == last)
    return {c for c in "HS" if n[(c, True)] > SUB_SHARE * (n[(c, True)] + n[(c, False)])}


def seats(roster):
    """[(member number, role)] -> voting member numbers, or None when a role is unknown (the room is refused)."""
    out = []
    for num, role in roster:
        if role in NOT_VOTING:
            continue
        if role not in VOTING_ROLES:
            return None
        out.append(num)
    return out


def plan(places, sub_first, rooms, roster_of, people, in_directory=()):
    """Which bills get a list, and why each other one does not: ({bill: list}, {bill: reason}, left-out seats). places: {bill: place_of + 'chamber'}; rooms: {code: {'name', 'subs': bool}}.
    roster_of(code) -> [(member number, role)]. A list is {code, venue, room, members}.
    in_directory: every member number our directory has; one that is there but not in `people` has no party on file."""
    out, why, missing = {}, {}, set()
    for bill, p in sorted(places.items()):
        com = p["committee"]
        if p["voted"]:
            why[bill] = "voted"
        elif not com:
            why[bill] = "no_committee_yet"
        elif com[0] != bill[0]:
            why[bill] = "in_the_other_chamber"     # its first vote was last year; the model has no such case
        elif com not in rooms:
            why[bill] = "committee_not_listed"
        elif com[0] in sub_first and rooms[com]["subs"] and not p["sub"]:
            why[bill] = "no_subcommittee_yet"
        else:
            code = p["sub"] if com[0] in sub_first and p["sub"] else com
            roster = seats(roster_of(code))
            if not roster:
                why[bill] = "role_not_recognised" if roster is None else "room_without_members"
                continue
            members = [people[n] for n in roster if n in people]
            unknown = [n for n in roster if n not in people]
            missing.update(unknown)
            if unknown:                                # a short list would show a wrong "needs N"
                why[bill] = "member_without_a_party" if all(n in in_directory for n in unknown) else "member_not_in_directory"
                continue
            out[bill] = {"code": code, "venue": "sub" if code == p["sub"] else "com",
                         "room": f"{com[0]}:{rooms[com]['name']}", "members": members}
    return out, why, sorted(missing)


# ── this session's votes and bills in the model's own shapes ──────────────────────────────────────────────────────
def people_of(directory):
    """{member number: (the person the voting record knows, party)} from [(number, name, party letter)]."""
    resolve = CVT._party_resolver()
    out, stats, used = {}, collections.Counter(), {}
    for num, name, letter in directory:
        party, who = resolve(name)
        lis = PARTY.get(letter)
        if party not in CVT.PARTIES:
            stats["members_without_a_record"] += 1
            who = name
        elif lis and party != lis:
            stats["party_differs"] += 1            # LIS's current party wins; the person is the same
        party = lis or party
        if party not in CVT.PARTIES:
            stats["members_no_party"] += 1         # an independent: the model has no side for them, so the room is refused
            continue
        if used.get(who, num) != num:
            stats["members_same_person"] += 1      # two numbers, one name: keep LIS's own spelling apart
            who = name
        used[who] = num
        out[num] = (who, party)
    return out, stats


def rolls_of(session, year, hist, votes, people):
    """This session's roll calls exactly as content_votes.floor_votes builds them, from LIS's history and vote files."""
    out, stats = [], collections.Counter()
    for b, rows in hist.items():
        bill = corpus_bill(b)
        if not bill:
            continue
        for r in rows:
            t, when = r["action"], r["date"]
            if when[:4] != str(year):
                continue
            row = votes.get(r["refid"])
            if row is None:
                stats["votes_without_ballots"] += bool(TALLY.search(t))
                continue
            if CVT.PROCEDURAL.search(t):
                continue
            anti = bool(CVT.ANTI.search(t))
            if not anti and not CVT.PRO.search(t):
                continue
            ballots = []
            for num, x in zip(row[::2], row[1::2]):
                if x.strip() not in ("Y", "N"):
                    continue
                if num.strip() not in people:
                    stats["ballots_unknown_member"] += 1
                    continue
                who, party = people[num.strip()]
                ballots.append((who, party, (x.strip() == "Y") != anti))
            if len(ballots) >= 5:
                out.append((session, bill, r["refid"], when, CVT.venue(t, len(ballots)), ballots))
    return out, stats


def records(session, year, bills, hist, people, base):
    """corpus.build's per-bill record for the live session. bills: {'HB12': {title, chief, chief_id, cops:[(id, name)]}}."""
    maj = {"H": CORPUS.CONTROL[year][0], "S": CORPUS.CONTROL[year][1]}
    named = {corpus_bill(b): x for b, x in bills.items() if corpus_bill(b)}
    comp = CORPUS.pair_companions({b: x["title"] for b, x in named.items()}, list(named))
    party, person = CORPUS._party_lookup()

    def who(num, name):
        if num in people:
            return people[num]
        return person(name) or name, party(name)
    out = []
    for bill, x in named.items():
        chief, cp = who(x["chief_id"], x["chief"])
        cops = [who(i, n) for i, n in x["cops"]]
        out.append({"session": session, "year": year, "bill": bill, "chamber": bill[0], "title": x["title"],
                    "passed": False, "chief": chief, "chief_party": cp, "chief_key": chief, "majority": maj[bill[0]],
                    "cops": [c for c, _p in cops], "cop_parties": [p for _c, p in cops], "companion": comp.get(bill),
                    "actions": [(r["date"], r["action"], "") for r in hist.get(bill.replace(" ", ""), [])],
                    "chief_first_year": base["first_seen"].get(chief, year),
                    "standing": None if not cp else "majority" if cp == maj[bill[0]] else "minority"})
    return out


# ── running the frozen model on them ──────────────────────────────────────────────────────────────────────────────
def _ideal_points_through(year):
    """first_vote.ideal_points names its target years in the code and stops at 2026. The file is pinned, so the same
    code is run with this year added, and refused if that line ever reads differently."""
    line = "for Y in (2018, 2019, 2020, 2021, 2022, 2024, 2025, 2026):"
    src = inspect.getsource(FV.ideal_points)
    if src.count(line) != 1:
        raise RuntimeError("DATA_ANOMALY: first_vote.ideal_points no longer names its years as expected")
    if f" {year}" in line:
        return FV.ideal_points
    space: dict = {}
    exec(compile(src.replace(line, line.replace("2026)", f"2026, {year})")), FV.__file__, "exec"), FV.__dict__, space)
    return space["ideal_points"]


def _subjects(session, committed, base_abstracts, live_summaries):
    """Subject labels for the live bills, from the same labeller at its recorded cut-off. Unsure = no label."""
    import subjects as S
    import subject_label as L
    S._abstracts = lambda: {**{k: v for k, v in base_abstracts.items() if k[0] != session}, **live_summaries}
    d = S.build()
    idx = {(r["session"], r["bill"]): r for r in d["bills"]}
    known = {tuple(k.split("|", 1)): set(v) for k, v in committed["labels_coarse"].items() if not k.startswith(session + "|")}
    model = L.Model(idx, known, d["vocab"])
    cut = committed["measured"]["coarse"]["accept_conf"]
    out = {f"{s}|{b}": v for (s, b), v in ((k, sorted(v)) for k, v in known.items())}
    n = 0
    for k, r in idx.items():
        if k[0] == session:
            label, conf, _routes = model.predict(r)
            if label is not None and conf >= cut:
                out[f"{k[0]}|{k[1]}"] = [label]
                n += 1
    return {"labels_coarse": out}, n


def predict(session, year, recs, rolls, summaries, chosen, today):
    """Train on every earlier year, then P(backs the bill) for each listed member and each ballot already cast.
    Returns (rows, p, stats). Everything the model reads goes to a temporary folder; committed caches are not touched."""
    base, old = CORPUS.load(), CVT.build()
    old_summaries = SM.summaries()
    import subjects as S
    base_abstracts = S._abstracts()
    with open(os.path.join(HERE, "subject_labels.json"), encoding="utf-8") as fh:
        committed = json.load(fh)
    tmp = tempfile.mkdtemp(prefix="live_calls_")
    saved = (CORPUS.CACHE, CVT.CACHE, FV.CACHE, CVT.YEARS, SM.summaries, FV.ideal_points, FV.HERE)
    import text_party as TP
    saved_labels, saved_abs = TP.labels, S._abstracts
    try:
        CORPUS.CACHE, CVT.CACHE, FV.CACHE = (os.path.join(tmp, f) for f in ("corpus.pkl", "votes.pkl", "first.pkl"))
        with open(CORPUS.CACHE, "wb") as fh:
            pickle.dump({**base, "bills": [b for b in base["bills"] if b["session"] != session] + recs}, fh)
        with open(CVT.CACHE, "wb") as fh:
            pickle.dump({**old, "rolls": [r for r in old["rolls"] if r[0] != session] + rolls}, fh)
        CVT.YEARS = tuple(dict.fromkeys(CVT.YEARS + (session,)))
        SM.summaries = lambda: {**{k: v for k, v in old_summaries.items() if k[0] != session}, **summaries}
        FV.ideal_points = _ideal_points_through(year)
        labels, labelled = _subjects(session, committed, base_abstracts, summaries)
        with open(os.path.join(tmp, "subject_labels.json"), "w", encoding="utf-8") as fh:
            json.dump(labels, fh)
        keys = {(session, corpus_bill(b)) for b in chosen}
        TP.labels = lambda: {**{k: {} for k in keys}, **saved_labels()}   # score the words of bills not voted on yet
        jan = datetime.date(year, 1, 1)
        opens = (jan + datetime.timedelta(days=(2 - jan.weekday()) % 7 + 7)).isoformat()   # first_vote's own day zero
        day = max(today, opens)
        future = [(session, corpus_bill(b), c["venue"], c["members"], day) for b, c in chosen.items()]
        FV.HERE = tmp                                     # features() reads only the subject labels from here
        rows = FV.features(future=future)
        FV.HERE = saved[6]
        rows = FV.add_room_aggregates(FV.add_districts(FV.add_ideal(FV.add_text(rows))))
        rc = FV.assemble()["rc"]
    finally:
        (CORPUS.CACHE, CVT.CACHE, FV.CACHE, CVT.YEARS, SM.summaries, FV.ideal_points, FV.HERE) = saved
        TP.labels, S._abstracts = saved_labels, saved_abs
        shutil.rmtree(tmp, ignore_errors=True)
    # does any input know how a bill ended? (docs/testing/first_vote.md, "Two missing inputs gave 2025 and 2026 away")
    leans, unjudged = EI.hints(rows, sorted({r["yr"] for r in rows if r["y"] >= 0 and r["yr"] >= 2021}))   # summaries start in 2021
    tr = [r for r in rows if r["y"] >= 0 and r["yr"] < year and r["yr"] not in SKIP_TRAIN]
    te = [r for r in rows if r["yr"] == year]
    when = lambda r: day if r["y"] < 0 else rc[r["bill"]][0][0]   # noqa: E731
    for r in te:
        r["date"] = "" if r["y"] < 0 else when(r)
        if r["y"] < 0:
            r["room"] = chosen[r["bill"][1].replace(" ", "")]["room"]
    p = BC.predict_boosted(tr, te, when) if te else []
    got = {r["bill"][1] for r in te if r["y"] < 0}
    return te, p, {"train_years": sorted({r["yr"] for r in tr}), "train_ballots": len(tr), "bills_with_a_subject": labelled,
                   "inputs_that_hint": [f"{k} {s} {far}" for far, k, s in leans if far > EI.LIMIT], "sessions_too_early_to_judge": unjudged,
                   "model_gave_no_row": sorted(b for b in chosen if corpus_bill(b) not in got)}


# ── keeping what was said before a vote ───────────────────────────────────────────────────────────────────────────
def _row(bill, session, room, date, members):
    n = len(members)
    c = collections.Counter(m["call"] for m in members)
    return [bill, session, room, date, n, n // 2 + 1, c["yes"], c["no"], c["cant_call"],
            sum(m["actual"] == "yes" for m in members), json.dumps(members, ensure_ascii=False, separators=(",", ":"))]


def merge(prev, fresh, voted_bills, session):
    """prev/fresh: {bill: tab row}; fresh holds the open lists (VoteDate "") and the replayed rows of voted bills.
    Returns ({bill: row}, counts)."""
    out, n = {}, collections.Counter()
    for bill, row in fresh.items():
        if not row[3]:
            out[bill] = row
    for bill in voted_bills:
        old, new = prev.get(bill), fresh.get(bill)
        if old is None:
            n["voted_before_listed"] += 1
        elif old[3]:
            out[bill] = old                        # finished on an earlier run
        elif new is None:
            out[bill] = old                        # LIS shows a vote but not who cast it (yet)
            n["waiting_for_ballots"] += 1
        else:
            members = json.loads(old[10])
            cast = {m["who"]: m for m in json.loads(new[10])}
            listed = {m["who"] for m in members}
            for m in members:
                m["actual"] = cast[m["who"]]["actual"] if m["who"] in cast else ""
            extra = [{**m, "added": 1} for w, m in cast.items() if w not in listed]    # a stand-in: their call is from the same model
            out[bill] = _row(bill, session, old[2], new[3], sorted(members + extra, key=lambda m: m["who"]))
            n["finished_now"] += 1
    for row in out.values():                       # the running record, over every finished list
        if row[3]:
            for m in json.loads(row[10]):
                if m["actual"]:
                    n["voters"] += 1
                    n["voters_not_listed"] += bool(m.get("added"))
                    if m["call"] != "cant_call" and not m.get("added"):   # only calls made before the vote are scored
                        n["calls_scored"] += 1
                        n["calls_right"] += m["call"] == m["actual"]
    n["dropped_no_longer_open"] = sum(1 for b, r in prev.items() if not r[3] and b not in out)
    return out, n


def alarms(live):
    """The reasons the whole set of lists can't be trusted: nothing is written and Slack is told. Plain, counted, no names. One
    bill's own trouble (list_status.TROUBLE) does not hold back everyone else's lists: that bill says so on its page."""
    bad = []
    if live["voters"] >= MISMATCH_MIN_N and live["voters_not_listed"] > MISMATCH_MAX * live["voters"]:
        bad.append(f"DATA_ANOMALY: {live['voters_not_listed']} of {live['voters']} recorded votes came from members not on the list")
    if live["calls_scored"] >= CALLS_FLOOR_MIN_N and live["calls_right"] < CALLS_FLOOR * live["calls_scored"]:
        bad.append(f"DATA_ANOMALY: only {live['calls_right']} of {live['calls_scored']} calls were right this session")
    if live["inputs_that_hint"]:
        bad.append(f"DATA_ANOMALY: {len(live['inputs_that_hint'])} input(s) of the forecast give results away ({', '.join(live['inputs_that_hint'][:3])}); calls would look surer than they are")
    earlier = [s for s in live["sessions_too_early_to_judge"] if str(s) != live["session"]]
    if earlier:                                    # this session is judged once 100 bills have passed and 100 have failed
        bad.append(f"DATA_ANOMALY: finished session(s) {earlier} hold too few decided bills to check the forecast's inputs")
    return bad


def status_of(bills, why, merged, voted, no_row, session, today, names_out=()):
    """Every open bill without a list, under its reason, and the lists still waiting for the votes themselves.
    names_out: voted bills with a vote of this session in LIS's vote file."""
    none = {b: w for b, w in why.items() if b not in merged and w != "voted"}
    none.update({b: "model_gave_no_row" for b in no_row if b not in merged})
    none.update({b: "voted_before_listed" for b in voted if b not in merged and bills[b]["open"]})
    none.update({b: "not_modelled" for b, x in bills.items() if x["open"] and not corpus_bill(b)})
    unscored = [b for b, r in merged.items() if not r[3] and b in voted]
    waiting = [b for b in unscored if b not in names_out]
    late = [b for b in waiting if (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(voted[b])).days > LS.LATE_DAYS]
    return LS.make(session, none, waiting, late, [b for b in unscored if b in names_out])


# ── inputs ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tab(name, creds_sheet=None):
    if creds_sheet is not None:
        return creds_sheet.worksheet(name).get_all_values()
    import urllib.request
    url = f"https://docs.google.com/spreadsheets/d/{SC.SHEET}/gviz/tq?tqx=out:csv&headers=0&sheet={name}"
    with urllib.request.urlopen(url, timeout=60) as r:
        return list(csv.reader(io.StringIO(r.read().decode("utf-8"))))


def _dicts(grid, need, tab):
    missing = [c for c in need if c not in (grid[0] if grid else [])]
    if missing:
        raise RuntimeError(f"DATA_ANOMALY: the {tab} tab has no column {missing}")
    head = grid[0]
    return [dict(zip(head, list(r) + [""] * (len(head) - len(r)))) for r in grid[1:] if any(r)]


def _lis_file(code, name):
    """One of LIS's bulk files, whole or not at all (a short body is a cut-off download, never a smaller session)."""
    import requests
    from legislators.va_job import BLOB
    r = requests.get(BLOB.format(code=code, file=name), timeout=90)
    if r.status_code != 200:
        raise RuntimeError(f"API_FAILURE: LIS answered {r.status_code} for {code}/{name}")
    size = r.headers.get("Content-Length")
    if size and size.isdigit() and len(r.content) < int(size):
        raise RuntimeError(f"API_FAILURE: {len(r.content)} of {size} bytes of {code}/{name} arrived")
    return r.content.decode("latin-1")


def history_rows(text):
    """HISTORY.CSV -> {bill: [{action, date M/D/YYYY, refid}]}, oldest first, the chamber letter LIS prefixes removed."""
    out = collections.defaultdict(list)
    for h in csv.DictReader(io.StringIO(text)):
        out[h["Bill_id"].strip()].append({"action": re.sub(r"^[HSG] ", "", h["History_description"].strip()),
                                          "date": h["History_date"].strip(), "refid": h["History_refid"].strip().upper()})
    return dict(out)


def _dated(hist):
    return {b: [{**r, "date": iso(r["date"])} for r in rows] for b, rows in hist.items()}


def votes_of(text):
    return {r[0].strip(): r[1:] for r in csv.reader(io.StringIO(text)) if r}


def live_inputs(sheet):
    """Today's inputs. LIS: the session list and its gate, the committee list, two bulk files (already public, whole
    session each), and one roster per subcommittee that has an open bill in it: no open bills, no roster calls."""
    import roster as lis_roster
    from states import va_lis, va_roster
    http = va_lis.get_armored_session()
    info, ok, _auth = va_lis.get_active_session_info(http)
    if not ok or not info or not info.get("code"):
        raise RuntimeError("API_FAILURE: could not derive the active session")
    code = str(info["code"])
    proceed, reason = va_lis.session_follow_gate(code, http)
    if not proceed:
        raise RuntimeError(f"API_FAILURE: LIS authorization halt for {code}: {reason}")
    if not re.match(r"^\d{4}1$", code):
        return None                                # a special session: the model has never been trained on one
    year = int(code[:4])
    tracker = _dicts(_tab("Bill_Tracker", sheet), ("Bill", "Title", "Outcome", "Patron", "Patron ID", "Co-Patrons (JSON)"), "Bill_Tracker")
    directory = [(r["Member ID"], r["Name"], r["Party"]) for r in _dicts(_tab("Legislators", sheet), ("Member ID", "Name", "Party"), "Legislators")]
    people, pstats = people_of(directory)
    bills = {}
    for r in tracker:
        cops = json.loads(r["Co-Patrons (JSON)"] or "[]")
        bills[r["Bill"]] = {"title": r["Title"], "chief": r["Patron"], "chief_id": r["Patron ID"], "open": r["Outcome"] == LIVE_OUTCOME,
                            "cops": [(c.get("member_id") or "", c.get("name") or "") for c in cops]}
    summaries = {}
    for r in _tab("Bill_Summaries", sheet)[1:]:
        if len(r) > 3 and "INTRODUCED" in r[1].upper() and corpus_bill(r[0]):
            summaries.setdefault((str(year), corpus_bill(r[0])), r[3])
    hist = history_rows(_lis_file(code, "HISTORY.CSV"))
    parse = lambda s: datetime.date.fromisoformat(iso(s)) if iso(s) else None   # noqa: E731
    cache, unreadable = bill_events_fill.load_cache(_tab("Bill_Events", sheet), code)
    bill_events_fill.merge(hist, cache, set(bills), parse)
    votes = votes_of(_lis_file(code, "VOTE.CSV"))
    fetcher = lis_roster.RosterFetcher(code, http.get, headers=va_lis.HEADERS, active_session=code)
    standing = [c for c in fetcher.committees() if c["parent_id"] is None]
    if not standing:
        raise RuntimeError(f"API_FAILURE: LIS listed no committees for {code}")
    by_key = collections.defaultdict(list)
    for r in _dicts(_tab("Committee_Roster", sheet), ("CommitteeKey", "MemberId", "Role"), "Committee_Roster"):
        by_key[r["CommitteeKey"]].append((r["MemberId"], r["Role"]))
    by_code = {c["number"]: c for c in standing}
    subs: dict = {}

    def children(com):
        if com not in subs:
            subs[com] = {c["number"]: c for c in fetcher.subcommittees(by_code[com]["committee_id"])}
        return subs[com]
    memo: dict = {}

    def roster_of(room):
        if room not in memo:
            if len(room) == 3:
                memo[room] = by_key.get(va_roster.committee_key(room[0], by_code[room]["name"]), [])
            else:
                cid = children(room[:3]).get(room, {}).get("committee_id")
                memo[room] = [(m["member_number"], m["role"]) for m in fetcher.roster_for(cid)] if cid else []
        return memo[room]

    def title_of(room):
        """The room as the page names it: the bill page's own words for the committee, then LIS's name for the subcommittee."""
        whole = va_roster.committee_key(room[0], by_code[room[:3]]["name"])
        return whole if len(room) == 3 else f"{whole} · {children(room[:3])[room]['name']}"

    class Rooms(dict):
        """{'H14': {'name', 'subs'}}; whether it has subcommittees is asked of LIS only when a bill needs it."""
        def __missing__(self, com):
            self[com] = {"name": by_code[com]["name"], "subs": bool(children(com))}
            return self[com]

        def __contains__(self, com):
            return com in by_code
    return {"session": str(year), "year": year, "bills": bills, "hist": _dated(hist), "votes": votes, "people": people, "directory": {n for n, _w, _p in directory},
            "summaries": summaries, "rooms": Rooms(), "roster_of": roster_of, "title_of": title_of,
            "codes": {str(c["committee_id"]): c["number"] for c in standing},
            "stats": {**pstats, "events_unreadable": unreadable},
            "fetcher": fetcher}


def backtest_inputs(day):
    """The 2026 session as it stood at the end of `day`, from committed files. Those hold no dated seat lists, so a
    room's members are whoever had been voting in it. The live job has LIS's own list."""
    year, code = 2026, "20261"
    cache = os.path.join(ROOT, "tools", "historical_cache")

    def text(f):
        with gzip.open(os.path.join(cache, "va", code, f), "rt", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    letter = {v: k for k, v in PARTY.items()}
    resolve = CVT._party_resolver()
    members = [(r["MBR_MBRNO"].strip(), r["MBR_NAME"].strip()) for r in csv.DictReader(io.StringIO(text("Members.csv.gz")))]
    people, pstats = people_of([(n, nm, letter.get(resolve(nm)[0], "")) for n, nm in members])
    full = _dated(history_rows(text("HISTORY.CSV.gz")))
    hist = {b: [r for r in rows if r["date"] and r["date"] <= day] for b, rows in full.items()}
    votes = votes_of(text("VOTE.CSV.gz"))
    person = {w: n for n, (w, _p) in people.items()}
    bills, canon = {}, CORPUS._party_lookup()[1]
    num = lambda nm: person.get(canon(nm) or nm, "")   # noqa: E731
    for b in CORPUS.load()["bills"]:
        k = b["bill"].replace(" ", "")
        if b["session"] == str(year) and hist.get(k):
            bills[k] = {"title": b["title"], "chief": b["chief"] or "", "chief_id": num(b["chief"] or ""), "open": True,
                        "cops": [(num(c), c) for c in b["cops"]]}
    # who sat in each room: whoever voted there in the two weeks up to `day` (all session when it had not met yet)
    rooms, late, seen = {}, collections.defaultdict(set), collections.defaultdict(set)
    with gzip.open(os.path.join(cache, "va_rosters", f"{code}.json.gz"), "rt", encoding="utf-8") as fh:
        for r in json.load(fh)["rows"]:
            rooms[r["committee_no"]] = {"name": r["committee_name"], "subs": False}
    since = (datetime.date.fromisoformat(day) - datetime.timedelta(days=14)).isoformat()
    when = {r["refid"]: r["date"] for rows in full.values() for r in rows if r["refid"] in votes}
    for vid, row in votes.items():
        m = ROOM_VOTE.match(vid)
        if not m or not when.get(vid, "").startswith(str(year)):
            continue
        room, there = m[1] + m[2].zfill(2) + (m[3] or ""), {n.strip() for n, x in zip(row[::2], row[1::2]) if x.strip() in ("Y", "N")}
        late[room] |= there
        if since <= when[vid] <= day:
            seen[room] |= there
        if m[3] and room[:3] in rooms:
            rooms[room[:3]]["subs"] = True
    roster = {room: [(n, "") for n in sorted(seen.get(room) or late[room])] for room in late}
    summaries = {k: v for k, v in SM.summaries().items() if k[0] == str(year)}
    return {"session": str(year), "year": year, "bills": bills, "hist": hist, "full": full, "votes": votes, "people": people,
            "summaries": summaries, "rooms": rooms, "roster_of": lambda c: roster.get(c, []), "stats": dict(pstats)}


# ── the run ───────────────────────────────────────────────────────────────────────────────────────────────────────
def run(inp, today):
    """Inputs -> (te rows, p, chosen, live counts)."""
    s, y = inp["session"], inp["year"]
    rolls, rstats = rolls_of(s, y, inp["hist"], inp["votes"], inp["people"])
    places = {b: place_of(inp["hist"].get(b, []), y, inp.get("codes")) for b, x in inp["bills"].items() if x["open"] and corpus_bill(b)}
    sub_first = sub_first_chambers(CVT.build()["rolls"], y)
    chosen, why, missing = plan(places, sub_first, inp["rooms"], inp["roster_of"], inp["people"], inp.get("directory", ()))
    recs = records(s, y, inp["bills"], inp["hist"], inp["people"], CORPUS.load())
    te, p, mstats = predict(s, y, recs, rolls, inp["summaries"], chosen, today)
    live = {"session": s, "open_bills": len(places), "reasons": dict(collections.Counter(why.values()), listed=len(chosen)), "hears_in_subcommittee_first": sorted(sub_first),
            "seats_not_in_directory": missing, **rstats, **inp["stats"], **mstats}
    return te, p, chosen, live, why


def fingerprint(inp):
    """Everything a list is made from, except the date. Same print = same lists, so the slow half can be skipped."""
    h = hashlib.sha256()
    for f in ("live_calls.py", "serve_calls.py", "corpus.py", "text_party.py", "subject_labels.json", "subject_label.py", "subjects.py", "summary_memory.py", "even_inputs.py"):
        h.update(SC._sha(os.path.join(HERE, f)).encode())
    places = {b: place_of(inp["hist"].get(b, []), inp["year"], inp.get("codes")) for b, x in inp["bills"].items() if x["open"]}
    chosen, _w, _m = plan({b: p for b, p in places.items() if corpus_bill(b)}, sub_first_chambers(CVT.build()["rolls"], inp["year"]),
                          inp["rooms"], inp["roster_of"], inp["people"])
    h.update(json.dumps([inp["bills"], inp["hist"], sorted(inp["votes"].items()), sorted((k[1], v) for k, v in inp["summaries"].items()),
                         chosen, inp["people"]], sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()


def _print(live):
    """Counts only: this repo's logs are public and the calls are behind the team sign-in."""
    print(json.dumps(live, indent=1, sort_keys=True))


def backtest(day):
    inp = backtest_inputs(day)
    te, p, chosen, live, _why = run(inp, day)
    _print(live)
    after, _s = rolls_of(inp["session"], inp["year"], inp["full"], inp["votes"], inp["people"])
    first: dict = {}
    for r in sorted(after, key=lambda r: (r[3], {"sub": 0, "com": 1, "floor": 2}[r[4]], r[2])):
        first.setdefault(r[1], r)
    n = collections.Counter()
    for r, pr in zip(te, p):
        if r["y"] >= 0:
            continue
        ch, act = r["bill"][1][0], first.get(r["bill"][1])
        n[ch, "listed"] += 1
        if not act:
            continue
        cast = {w: s for w, _pp, s in act[5]}
        ahead = (datetime.date.fromisoformat(act[3]) - datetime.date.fromisoformat(day)).days
        soon = "within 3 days" if ahead <= 3 else "within 7 days" if ahead <= 7 else "within 14 days" if ahead <= 14 else "later"
        n[ch, "bill voted, seats"] += 1
        if r["who"] not in cast:
            n[ch, "listed but did not vote"] += 1
            continue
        c = SC.call_of(pr)
        n[ch, "voted"] += 1
        n[ch, "right side of 50"] += (pr >= .5) == cast[r["who"]]
        if c != "cant_call":
            for k in ("", f", vote {soon}"):
                n[ch, "called" + k] += 1
                n[ch, "called right" + k] += (c == "yes") == cast[r["who"]]
    for b in {r["bill"][1] for r in te if r["y"] < 0} & set(first):
        listed = {w for w, _p in chosen[b.replace(" ", "")]["members"]}
        n[b[0], "voters"] += len(first[b][5])
        n[b[0], "voters not listed"] += sum(w not in listed for w, _pp, _s in first[b][5])
        n[b[0], "bills"] += 1
    for (c, k), v in sorted(n.items()):
        print(f"  {c} {k}: {v:,}")
    return 0


def main(argv):
    ok, bad = SC.pinned_code_ok()
    if not ok:
        print(f"❌ [CRITICAL/DATA_ANOMALY] [live_calls] pinned model code changed ({', '.join(bad)}); nothing written.")
        return 1
    if "--backtest" in argv:
        return backtest(argv[argv.index("--backtest") + 1])
    out_file = argv[argv.index("--out") + 1] if "--out" in argv else None
    dry = "--dry" in argv or out_file is not None
    sheet = None
    if os.environ.get("GCP_CREDENTIALS"):
        import sheets_retry
        from google.oauth2.service_account import Credentials
        sheet = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(SC.SHEET)
    elif not dry:
        print("❌ [CRITICAL/API_FAILURE] [live_calls] GCP_CREDENTIALS unset; nothing written.")
        return 1
    inp = live_inputs(sheet)
    if inp is None:
        print("ℹ️ [INFO] [live_calls] a special session is active; there are no lists for one. The tab stays as it is.")
        return 0
    grid = _tab(SC.TAB, sheet)
    # An empty tab stops the run too: a read that came back empty looks the same, and going on would erase the season's
    # finished lists, which cannot be made again. The same for a summary cell that is not JSON: the page quotes it.
    if not grid or [c.strip() for c in grid[0][:len(SC.HEADER)]] != SC.HEADER:
        raise RuntimeError(f"DATA_ANOMALY: {SC.TAB} is empty or does not have the expected header; nothing written")
    summary = json.loads(grid[0][12]) if len(grid[0]) > 12 and grid[0][12] else {}
    told = LS.read(grid)
    s, was = inp["session"], summary.get("live", {})
    others = [SC.kept_row(r) for r in grid[1:] if r and r[0] and r[1] != s]
    prev = {r[0]: SC.kept_row(r) for r in grid[1:] if r and r[0] and r[1] == s}
    mark = fingerprint(inp)
    today = datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    preview = "--preview" in argv
    waits = lambda st: {b for b in st.get("waiting", "").split()}   # noqa: E731
    # a bill waiting for its votes can turn late without anything changing, so that day is worked through in full
    if was.get("fingerprint") == mark and not dry and not preview and told.get("session") == s and waits(told) == set(told["late"].split()):
        sheet.worksheet(SC.TAB).update(values=[[LS.text({**told, "checked_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})]],
                                       range_name=LS.CELL, value_input_option="RAW")
        print(f"✅ [live_calls] nothing the lists are made from has changed since {was.get('generated_utc')}; {len(prev)} lists stay.")
        return 0
    te, p, chosen, live, why = run(inp, today)
    rows, _tot = SC.bill_rows(te, p)
    for r in rows:
        if r[0] in chosen:
            r[2] = inp["title_of"](chosen[r[0]]["code"])
    voted = {b: d for b in inp["bills"] if corpus_bill(b) and (d := place_of(inp["hist"].get(b, []), inp["year"], inp.get("codes"))["voted"])}
    names_out = {b for b in voted if any(r["refid"] in inp["votes"] and r["date"][:4] == s for r in inp["hist"].get(b, []))}
    merged, counts = merge(prev, {r[0]: r for r in rows}, voted, s)
    live.update({k: counts[k] for k in ("voted_before_listed", "waiting_for_ballots", "finished_now", "voters", "voters_not_listed",
                                        "calls_scored", "calls_right", "dropped_no_longer_open")})
    status = status_of(inp["bills"], why, merged, voted, live["model_gave_no_row"], s, today, names_out)
    open_rows = [r for r in merged.values() if not r[3]]
    live.update({"lists_open": len(open_rows), "lists_finished": len(merged) - len(open_rows),
                 "members_listed": sum(r[4] for r in open_rows), "members_called": sum(r[6] + r[7] for r in open_rows),
                 "lis_requests": inp["fetcher"].requests_made + 4, "seats_of_departed_members": inp["fetcher"].stats["seats_left"], "fingerprint": mark,
                 "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    _print(live)
    moved = set(voted) | {b for b in prev if b in inp["bills"] and (not inp["bills"][b]["open"] or why.get(b) == "in_the_other_chamber")}
    wrong = alarms(live) + LS.vanished([b for b, r in prev.items() if not r[3]], merged, moved)
    look = LS.new_trouble(status, told)
    for w in wrong + look:
        print(f"::error::❌ [CRITICAL] [live_calls] {w}")
    table = [merged[b] for b in sorted(merged, key=lambda b: (b[:2], int(b[2:])))]
    if out_file:
        with open(out_file, "w", encoding="utf-8") as fh:
            json.dump({"rows": table, "live": live, "status": status}, fh, ensure_ascii=False)
    if dry:
        return 1 if wrong or look else 0
    if wrong:
        print("the tab keeps its last good lists")
        return 1
    import sheet_replace
    sheet_replace.replace_or_create(sheet, PREVIEW_TAB if preview else SC.TAB, [SC.HEADER] + others + table, width=len(SC.HEADER),
                                    cells={SC.SUMMARY_CELL: json.dumps({**summary, "live": live}, separators=(",", ":")), LS.CELL: LS.text(status)})
    print(f"✅ [live_calls] {len(open_rows)} open lists and {len(merged) - len(open_rows)} finished ones written for {s}"
          + (f" to {PREVIEW_TAB}, which no page reads" if preview else ""))
    return 1 if look else 0                            # written, and a person should look at the bills named above


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
