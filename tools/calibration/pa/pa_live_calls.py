#!/usr/bin/env python3
"""Pennsylvania's Members lists: how each member of the committee that has a bill would vote on it, redone each day.

NOT SCHEDULED. "PA · War Room · Member calls" runs by hand until the owner turns it on, and the site shows Pennsylvania
no member calls (web/src/states/pa.ts features.predictions).

WHICH BILLS GET A LIST. An open House or Senate bill, of the live regular session, that PA's export says is in a
committee, when that chamber has not reported it or voted on it yet, and PA's own feed lists that committee's members for THIS
session. Every other bill is counted under its reason. Pennsylvania hears bills in the full committee, so there is no
subcommittee step, and a bill that crosses gets a second list in the other chamber.

WHAT STAYS PUT. A list is redone daily until the committee votes; then the last list made BEFORE the vote is kept and
each recorded vote is written beside it. When the bill later gets a list in the other chamber, the finished one moves
to the Past tab, where the running record is counted.

ASSUMPTIONS -> what notices (all in the tab's summary cell, under "live")
  * a committee votes with the members PA lists -> `voters_not_listed` of `voters`; over 10% on 200+ fails the run
  * the model stays as right as it was tested (97.0% of calls in 2025-26, 95.7% in 2023-24, after a chamber changed
    hands) -> `calls_right` of `calls_scored`; under CALLS_FLOOR on 1,000+ fails the run
  * votes keep arriving (pa_member_votes.py) -> `waiting_for_votes`: reported by the committee, no votes stored
  * a chamber that changed hands votes unlike its past -> no call on another party's bill there until that chamber has
    MM.NEW_HANDS_VOTES committee votes this session (`other_party_calls_wait_in`)
  * the other party votes a package of spending bills one way -> never called on a bill PA codes as spending (MM.spending_bills)
  * the party in charge of a chamber is its committee chairs' party -> chairs of two parties stop the run

  python3 tools/calibration/pa/pa_live_calls.py --backtest 2026-02-01   # last session as it stood that day, scored
  python3 tools/calibration/pa/pa_live_calls.py --out FILE              # today's lists to a file (never commit or print them)
  python3 tools/calibration/pa/pa_live_calls.py                         # write the tabs
"""
from __future__ import annotations

import collections
import csv
import datetime
import io
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
for _p in (ROOT, os.path.dirname(HERE), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import pandas as pd                                   # noqa: E402
import list_status as LS                              # noqa: E402  why a bill has no list, for the page
import pa_corpus                                      # noqa: E402
import pa_member_model as MM                          # noqa: E402
import pa_vote_pack                                   # noqa: E402
from legislators import pa_member_votes as V          # noqa: E402
from states import members as M                       # noqa: E402
from states import pa_roster                          # noqa: E402
from states.pa import PA                              # noqa: E402

TAB, PAST, PREVIEW = "War_Room_Calls", "War_Room_Calls_Past", "War_Room_Calls_Preview"
HEADER = ["Bill", "Session", "Room", "VoteDate", "Ballots", "YesNeeded", "CalledYes", "CalledNo", "CantCall", "ActualYes",
          "Members (JSON)"]                           # Virginia's tab, column for column: the page reads both the same way
SUMMARY_CELL = "M1"
MISMATCH_MAX, MISMATCH_MIN_N = 0.10, 200
CALLS_FLOOR, CALLS_FLOOR_MIN_N = 0.90, 1000           # tested 95.7% to 97.1% over three sessions
CHAMBER = {"H": "House", "S": "Senate"}
CHUNK = 400                                           # rows per write; each row stands alone, the summary goes last


# ── where a bill is, from the export's own verbs ──────────────────────────────────────────────────────────────────
def place_of(actions, until=None):
    """{'room': (chamber, committee key) or None, 'reported': chambers whose committee has already sent it on}."""
    room, reported = None, set()
    for date, ch, _verb, cls, committee, _tally in actions:
        if until and date and date > until:
            continue
        if cls == "referral" and committee:
            room = (ch, committee_key(committee))
        elif cls == "reported":
            reported.add(ch)
            room = None
        elif cls in ("passed", "defeated", "adopted", "to_governor", "approved", "act", "vetoed"):
            room = None
    return {"room": room, "reported": reported}


def committee_key(name):
    return pa_roster.committee_key("", name)


def plan(places, voted, roster, people, in_directory=()):
    """places {bill: place_of}; voted {(bill, chamber)}; roster {(chamber, key): [member id]}; people {id: (who, party)};
    in_directory: every member id our directory has; one that is there but not in `people` is of neither party.
    -> ({bill: {'chamber', 'room', 'members': [(id, who, party)]}}, reasons, seats nobody could name)"""
    out, why, lost = {}, {}, set()
    named = {ch for ch, _k in roster}
    for bill, p in sorted(places.items()):
        if p["room"] is None:
            why[bill] = "not_in_a_committee"
            continue
        ch, key = p["room"]
        if ch in p["reported"] or (bill, ch) in voted:
            why[bill] = "already_voted_in_this_chamber"
        elif ch not in named:
            why[bill] = "committees_not_named_yet"
        elif (ch, key) not in roster:
            why[bill] = "committee_not_in_feed"
        elif any(m not in people for m in roster[ch, key]):
            unknown = [m for m in roster[ch, key] if m not in people]
            lost.update(unknown)                      # a short list would show a wrong "needs N"
            why[bill] = "member_without_a_party" if all(m in in_directory for m in unknown) else "member_not_in_directory"
        else:
            out[bill] = {"chamber": ch, "room": key, "members": [(m, *people[m]) for m in roster[ch, key]]}
    return out, why, sorted(lost)


def who_keys(directory, D, code):
    """{member id: (the key past votes use, party)}. Past votes know a member as PA's export prints a sponsor ("H|TJONES").
    The link is the SEAT: the sponsor printed for that chamber and district this session, or last session when they have
    signed nothing yet, if the surname is theirs. Nobody found: a new member, keyed by surname, with no record."""
    printed = {}
    for s in sorted(D)[-2:]:
        for b in D[s]["bills"]:
            for p in [b["prime"]] + b["cosponsors"]:
                if p and p["surname"] and p["district"]:
                    printed.setdefault((p["body"], p["district"].lstrip("0")), {})[M.surname(p["surname"])] = MM.norm(p["surname"])
    names = collections.Counter((c, M.surname(n)) for _i, n, c, _d, _p in directory)
    out, stats, used = {}, collections.Counter(), {}
    for mid, name, ch, district, party in directory:
        sn = M.surname(name)
        key = printed.get((ch, district.lstrip("0")), {}).get(sn)
        if key is None:
            stats["members_without_a_record"] += 1
            key = MM.norm(name if names[ch, sn] > 1 else sn)
        who = f"{ch}|{key}"
        if party not in ("D", "R"):
            stats["members_no_party"] += 1            # an independent: the model has no side for them; the room is refused
            continue
        if used.setdefault(who, mid) != mid:
            stats["members_same_key"] += 1
            who = f"{who}#{mid}"
        out[mid] = (who, party)
    return out, stats


def stored_rolls(rows, people_by_session):
    """Member_Votes rows -> the model's roll calls. A voter with no party or no id is counted, not used."""
    out, n = [], collections.Counter()
    for r in rows:
        r = dict(zip(V.HEADER, r))
        people = people_by_session.get(r["Session"], {})
        if r["Bill"][:2] not in ("HB", "SB"):
            continue                                  # resolutions are not modelled
        side = {"Y": [], "N": []}
        for mid, x in json.loads(r["Votes (JSON)"]).items():
            if x not in side:
                continue                              # absent or not voting
            if mid in people:
                side[x].append(people[mid])
            else:
                n["ballots_not_used"] += 1
        n["ballots_not_used"] += sum(x[1] in side for x in json.loads(r["Unmatched (JSON)"]))
        out.append({"session": r["Session"], "bill": f"{r['Bill'][:2]} {r['Bill'][2:]}", "date": r["Date"], "chamber": r["Roll Call"][2],
                    "room": r["Where"][2:] if r["Roll Call"][0] == "C" else "", "action": r["Motion"], "yes": side["Y"], "no": side["N"]})
    return out, n


# ── the model on the open bills ───────────────────────────────────────────────────────────────────────────────────
def predict(D, rolls, code, chosen, majority, day):
    """Rows (one per listed member) with the chance of a yes and the counts behind it."""
    bills = MM.bill_table(D)
    A, unknown = MM.ballots(rolls, bills, majority)
    A = A[A.date < pd.Timestamp(day)]
    past = MM.first_votes(A)
    future = []
    for i, (bill, c) in enumerate(sorted(chosen.items())):
        b = bills[code, f"{bill[:2]} {bill[2:]}"]
        maj = majority[code, c["chamber"]]
        for _mid, who, party in c["members"]:
            future.append({"eid": -1 - i, "session": code, "bill": f"{bill[:2]} {bill[2:]}", "date": pd.Timestamp(day), "chamber": c["chamber"],
                           "committee": True, "room": c["room"], "who": who, "party": party, "y": -1, "contested": False, "defect": 0,
                           "p_party": b["p_party"], "p_key": b["p_key"], "law": b["law"], "member_maj": int(party == maj),
                           "sponsor_maj_here": int(b["p_party"] == maj), "same_party": int(party == b["p_party"])})
    if not future:
        return None, None, {"votes_on_unknown_bills": unknown}
    T = MM.features(A, pd.concat([past, pd.DataFrame(future)], ignore_index=True), bills)
    te = T[T.y < 0].reset_index(drop=True)
    te["p"] = MM.fit_predict(T[T.y >= 0], te)
    return te, MM.evidence(A, te), {"votes_on_unknown_bills": unknown, "trained_on_votes": int(past.eid.nunique()), "trained_on_ballots": len(past)}


def reported_on(actions, chamber):
    """The day a chamber's committee first sent the bill on."""
    return min(d for d, ch, _verb, cls, _c, _t in actions if cls == "reported" and ch == chamber and d)


def row_of(bill, session, room, date, members):
    n = len(members)
    c = collections.Counter(m["call"] for m in members)
    return [bill, session, room, date, n, n // 2 + 1, c["yes"], c["no"], c["cant_call"], sum(m.get("actual") == "yes" for m in members),
            json.dumps(members, ensure_ascii=False, separators=(",", ":"))]


def held(majority, rolls, D, code):
    """Chambers that changed hands since last session and have not voted enough yet (MM.NEW_HANDS_VOTES)."""
    before = max(s for s in D if s < code)
    n = collections.Counter(r["chamber"] for r in rolls if r["session"] == code and r["room"])
    return {c for c in CHAMBER if majority[code, c] != majority[before, c] and n[c] < MM.NEW_HANDS_VOTES}


def list_rows(te, ev, chosen, names, titles, session, wait=(), spending=()):
    """The tab's rows for the open lists. Empty facts are left out of the JSON; the page reads a missing one as none."""
    by = {}
    for i, (bill, who, p, ch, same) in enumerate(zip(te.bill, te.who, te.p, te.chamber, te.same_party)):
        call = "cant_call" if not same and (ch in wait or bill in spending) else MM.call_of(p)
        by[bill.replace(" ", ""), who] = (round(float(p), 3), call, {k: [y[i], n[i]] for k, (y, n) in ev.items() if n[i]})
    out = {}
    for bill, c in chosen.items():
        members = []
        if any((bill, who) not in by for _mid, who, _party in c["members"]):
            continue                                  # the model left someone out: no list, and the page says so
        for mid, who, party in c["members"]:
            p, call, e = by[bill, who]
            members.append({"id": mid, "who": names[mid], "party": party, "p": p, "call": call, "ev": e})
        members.sort(key=lambda m: (m["who"].split()[-1], m["who"]))
        out[bill] = row_of(bill, session, titles[c["chamber"], c["room"]], "", members)
    return out


def ch_of(row):
    return "H" if row[2].startswith("House") else "S"


# ── keeping what was said before a vote ───────────────────────────────────────────────────────────────────────────
def merge(prev, fresh, places, votes, names, people):
    """prev, fresh {bill: row}; votes {(bill, chamber): (date, {id: 'yes'/'no'})}, the first committee vote.
    -> ({bill: row}, rows for the Past tab, counts)"""
    out, past, n = {}, [], collections.Counter()
    for bill, old in prev.items():
        if old[3]:                                    # finished: stays until the other chamber's list takes its place
            if bill in fresh:
                past.append(old)
            else:
                out[bill] = old
            continue
        ch = ch_of(old)
        cast = votes.get((bill, ch))
        if cast:
            members = json.loads(old[10])
            listed = {m["id"] for m in members}
            for m in members:
                m["actual"] = cast[1].get(m["id"], "")
            extra = [{"id": i, "who": names.get(i, i), "party": people[i][1] if i in people else "", "p": 0.5, "call": "cant_call",
                      "actual": x, "ev": {}, "added": 1} for i, x in cast[1].items() if i not in listed]
            done = row_of(bill, old[1], old[2], cast[0], members + extra)
            n["finished_now"] += 1
            if bill in fresh:
                past.append(done)
            else:
                out[bill] = done
        elif bill in fresh:
            continue                                  # redone below
        elif ch in places.get(bill, {"reported": ()})["reported"]:
            out[bill] = old
            n["waiting_for_votes"] += 1
        else:
            n["dropped_no_longer_in_committee"] += 1
    out.update(fresh)
    return out, past, n


def record(rows):
    """The running record over finished lists: calls made before the vote, against the vote."""
    n = collections.Counter()
    for row in rows:
        if not row[3]:
            continue
        n["votes_scored"] += 1
        for m in json.loads(row[10]):
            if m.get("actual"):
                n["voters"] += 1
                n["voters_not_listed"] += bool(m.get("added"))
                if m["call"] != "cant_call":
                    n["calls_scored"] += 1
                    n["calls_right"] += m["call"] == m["actual"]
    return {k: n[k] for k in ("votes_scored", "voters", "voters_not_listed", "calls_scored", "calls_right")}


def alarms(live):
    """The reasons the whole set of lists can't be trusted: nothing is written. One bill's own trouble (list_status.TROUBLE) is
    said on that bill's page and told to Slack, and does not hold back everyone else's lists."""
    bad = []
    if live["voters"] >= MISMATCH_MIN_N and live["voters_not_listed"] > MISMATCH_MAX * live["voters"]:
        bad.append(f"DATA_ANOMALY: {live['voters_not_listed']} of {live['voters']} recorded votes came from members not on the list")
    if live["calls_scored"] >= CALLS_FLOOR_MIN_N and live["calls_right"] < CALLS_FLOOR * live["calls_scored"]:
        bad.append(f"DATA_ANOMALY: only {live['calls_right']} of {live['calls_scored']} calls were right this session")
    return bad


def in_charge(roster_rows, D, code):
    """{(session, chamber): party}. This session: the party of the chamber's committee chairs, PA's own feed. Before any
    chair is named there are no lists either, so the sponsors' count (as for past sessions) only fills the gap."""
    out = {(s, c): m for s, d in D.items() for c, m in d["majority"].items()}
    for ch, name in CHAMBER.items():
        chairs = collections.Counter(r["party"] for r in roster_rows if r["chamber"] == name and r["role"] == "Chair" and r["party"])
        if chairs:
            (top, k), = chairs.most_common(1)
            if k < 0.9 * sum(chairs.values()):
                raise RuntimeError(f"DATA_ANOMALY: the {name}'s committee chairs are of two parties {dict(chairs)}; who runs it is not clear")
            out[code, ch] = top
        out.setdefault((code, ch), "")
    return out


# ── inputs ────────────────────────────────────────────────────────────────────────────────────────────────────────
def corpus_with(get_export, code):
    """pa_corpus of every committed session, plus any since then, up to the live one, from PA's export."""
    D = pa_corpus.load()
    last = max(int(s[:4]) for s in D)
    for y in range(last + 2, int(code[:4]) + 1, 2):
        D[f"{y}_0"] = pa_corpus.parse_export(get_export(f"{y}_0"), f"{y}_0")
    return D


def _public(sheet_id, tab, first):
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&headers=1&sheet={tab}"
    with urllib.request.urlopen(url, timeout=60) as r:
        rows = list(csv.reader(io.StringIO(r.read().decode("utf-8"))))
    return rows if rows and rows[0] and rows[0][0] == first else []   # a missing tab answers with another tab's rows


def main(argv):
    if "--backtest" in argv:
        import pa_live_backtest
        return pa_live_backtest.main(argv[argv.index("--backtest") + 1])
    from states import pa_adapter, pa_fetch
    out_file = argv[argv.index("--out") + 1] if "--out" in argv else None
    preview, sheet = "--preview" in argv, None
    sheet_id = os.environ.get("PA_SPREADSHEET_ID") or "1ubknsyuzd0Oxl1t9t5FebcNa26zZzCqBnW-N_-sfaAg"
    if os.environ.get("GCP_CREDENTIALS"):
        import sheets_retry
        from google.oauth2.service_account import Credentials
        sheet = sheets_retry.authorize(Credentials.from_service_account_info(
            json.loads(os.environ["GCP_CREDENTIALS"]), scopes=["https://www.googleapis.com/auth/spreadsheets"])).open_by_key(sheet_id)
    elif not out_file:
        print("❌ [CRITICAL/API_FAILURE] [pa_live_calls] GCP_CREDENTIALS unset; nothing written.")
        return 1

    def tab(name, first):
        if sheet is None:
            return _public(sheet_id, name, first)
        import gspread
        try:
            return sheet.worksheet(name).get_all_values()
        except gspread.exceptions.WorksheetNotFound:
            return []
    pa = pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache"))
    code = pa_adapter.current_regular_session(pa.get(PA.urls["data_index"]).decode("utf-8", "replace"))
    D = corpus_with(lambda c: pa.get(PA.urls["bill_history"].format(session=c), **({} if c == code else {"min_interval": 7 * 86400})), code)
    legislators = tab("Legislators", "Member ID")
    if len(legislators) < 2:
        raise RuntimeError("DATA_ANOMALY: the Legislators tab lists nobody; nothing written")
    col = {h: i for i, h in enumerate(legislators[0])}
    directory = [(r[col["Member ID"]], r[col["Name"]], r[col["Chamber"]][:1], r[col["District"]], r[col["Party"]]) for r in legislators[1:] if r[0]]
    feeds = {ch: {"assignments": pa.get(PA.urls["committee_assignments"].format(chamber=ch)), "members": pa.get(PA.urls["members"].format(chamber=ch))}
             for ch in pa_roster.CHAMBERS}
    feeds = {ch: f for ch, f in feeds.items() if pa_roster.feed_term(f["assignments"]) == int(code[:4])}   # last session's seats are not seats
    roster_rows, _st = pa_roster.build_roster(feeds)
    stored = [r[:len(V.HEADER)] for r in tab(V.TAB, V.HEADER[0])[1:] if any(r)]
    tz = ZoneInfo(PA.timezone)
    today = datetime.datetime.now(tz).date()
    grid = tab(TAB, HEADER[0])
    if grid and [c.strip() for c in grid[0][:len(HEADER)]] != HEADER:
        raise RuntimeError(f"DATA_ANOMALY: {TAB} does not have the expected header; nothing written")
    past_grid = tab(PAST, HEADER[0])
    rows, past, live, status, moved = run(D, code, directory, roster_rows, stored, grid[1:], today)
    told = LS.read(grid)
    kept_past = [r[:len(HEADER)] for r in past_grid[1:] if any(r)]
    there = {(r[0], r[1], r[2]) for r in kept_past}
    past = [r for r in past if (r[0], r[1], r[2]) not in there]      # a run that died after writing Past is not counted twice
    live.update(record([r for r in kept_past + past + list(rows.values()) if r[1] == code[:4]]))
    print(json.dumps(live, indent=1, sort_keys=True))     # counts only: this log is public
    wrong = alarms(live) + LS.vanished([r[0] for r in grid[1:] if r and r[0] and r[1] == code[:4] and not r[3]], rows, moved)
    look = LS.new_trouble(status, told)
    for w in wrong + look:
        print(f"::error::❌ [CRITICAL] [pa_live_calls] {w}")
    if out_file:
        with open(out_file, "w", encoding="utf-8") as fh:
            json.dump({"rows": list(rows.values()), "live": live, "status": status}, fh, ensure_ascii=False)
        return 1 if wrong or look else 0
    if wrong:
        print("the tab keeps its last good lists")
        return 1
    write(sheet, rows, past, grid, live, preview, status)
    return 1 if look else 0                            # written, and a person should look at the bills named above


def run(D, code, directory, roster_rows, stored, tab_rows, today):
    """Everything between reading and writing. Pure."""
    session, letter = code[:4], {v: k for k, v in CHAMBER.items()}
    people, pstats = who_keys(directory, D, code)
    names = {i: n for i, n, _c, _d, _p in directory}
    by_session = {code: people}
    for s in {r[0] for r in stored} - {code}:             # an earlier session's voters, by the seats and names of that session's export
        by_session[s] = who_keys(directory, {k: d for k, d in D.items() if k <= s}, s)[0]
    pack = pa_vote_pack.load()
    packed = {r["session"] for r in pack}
    rolls, vstats = stored_rolls([r for r in stored if r[0] not in packed], by_session)
    roster, titles = collections.defaultdict(list), {}
    for r in roster_rows:
        key = (letter[r["chamber"]], committee_key(r["committee"]))
        roster[key].append(r["member_id"])
        titles[key] = r["key"]
    votes = {}
    for r in sorted((r for r in stored if r[0] == code and r[1][0] == "C"), key=lambda r: r[3]):
        votes.setdefault((r[2], r[1][2]), (r[3], {m: {"Y": "yes", "N": "no"}[x] for m, x in json.loads(r[8]).items() if x in "YN"}))
    places = {f"{b['body']}B{b['number']}": place_of(b["actions"]) for b in D[code]["bills"] if not (b["law"] or b["vetoed"])}
    chosen, why, lost = plan(places, set(votes), dict(roster), people, set(names))
    majority = in_charge(roster_rows, D, code)
    wait = held(majority, rolls, D, code)
    te, ev, mstats = predict(D, pack + rolls, code, chosen, majority, today.isoformat())
    fresh = list_rows(te, ev, chosen, names, titles, session, wait, {b for s, b in MM.spending_bills({code: D[code]})}) if te is not None else {}
    prev = {r[0]: kept(r) for r in tab_rows if r and r[0] and r[1] == session}
    rows, past, n = merge(prev, fresh, places, votes, names, people)
    opened = [r for r in rows.values() if not r[3]]
    waiting = [r[0] for r in opened if (r[0], ch_of(r)) not in votes and ch_of(r) in places.get(r[0], {"reported": ()})["reported"]]
    acts = {f"{b['body']}B{b['number']}": b["actions"] for b in D[code]["bills"]}
    late = [b for b in waiting if (today - reported_on(acts[b], ch_of(rows[b]))).days > LS.LATE_DAYS]
    none = {b: w for b, w in why.items() if b not in rows}
    none.update({b: "model_gave_no_row" for b in chosen if b not in rows})
    none.update({b: "not_modelled" for b in D[code].get("resolution_ids", ())})
    status = LS.make(session, none, waiting, late)
    moved = {b for b in prev if b not in places or ch_of(prev[b]) in places[b]["reported"] or (places[b]["room"] or ("",))[0] != ch_of(prev[b])}
    return rows, past, {
        "session": session, "open_bills": len(places), "reasons": dict(collections.Counter(why.values()), listed=len(chosen)), "other_party_calls_wait_in": sorted(wait), "seats_not_in_directory": lost, **pstats, **vstats, **mstats,
        "finished_now": n["finished_now"], "waiting_for_votes": n["waiting_for_votes"],
        "dropped_no_longer_in_committee": n["dropped_no_longer_in_committee"], "lists_open": len(opened),
        "lists_finished": len(rows) - len(opened), "members_listed": sum(r[4] for r in opened), "members_called": sum(r[6] for r in opened),
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, status, moved


def kept(r):
    """A row read back from the tab: Sheets answers in text, the counts go back as numbers."""
    r = list(r[:len(HEADER)])
    return r[:4] + [int(x) if str(x).isdigit() else x for x in r[4:10]] + r[10:]


def tested():
    """What the page quotes: the test on the last whole session (results_member_calls.json)."""
    with open(os.path.join(HERE, "results_member_calls.json"), encoding="utf-8") as fh:
        s, r = max(json.load(fh)["sessions"].items())
    return {"mode": "live", "test_year": int(s[:4]), "test_label": f"{s[:4]}–{str(int(s[:4]) + 1)[2:]}", "call_edge": round(MM.YES_AT - 0.5, 2),
            "ballots": r["members_voting"], "called": r["called_yes"]["of"], "called_right": r["called_yes"]["right"],
            "cant_call": r["members_voting"] - r["called_yes"]["of"], "bills": r["votes"]}


def write(sheet, rows, past, grid, live, preview, status):
    """Rows in place, CHUNK at a time, the summary last. A run that dies half way leaves some lists from today and some
    from yesterday, each whole. The Past rows go first: a finished list must never be lost."""
    import gspread

    def tab(name, n):
        try:
            ws = sheet.worksheet(name)
        except gspread.exceptions.WorksheetNotFound:
            ws = sheet.add_worksheet(title=name, rows=n + 50, cols=14)
        if ws.row_count < n:
            ws.resize(rows=n + 200)
        return ws
    if past and not preview:
        ws = tab(PAST, 2)
        if not ws.get_all_values():
            ws.update(values=[HEADER], range_name="A1")
        ws.append_rows(past, value_input_option="RAW")
    others = [kept(r) for r in grid[1:] if r and r[0] and r[1] != live["session"]]
    table = [HEADER] + others + [rows[b] for b in sorted(rows, key=lambda b: (b[:2], int(b[2:])))]
    ws = tab(PREVIEW if preview else TAB, len(table))
    old = len(ws.col_values(1))
    table += [[""] * len(HEADER)] * max(0, old - len(table))
    for i in range(0, len(table), CHUNK):
        ws.batch_update([{"range": f"A{i + 1}:K{i + len(table[i:i + CHUNK])}", "values": table[i:i + CHUNK]}], value_input_option="RAW")
    ws.batch_update([{"range": SUMMARY_CELL, "values": [[json.dumps({**tested(), "generated_utc": live["generated_utc"], "live": live},
                                                                    separators=(",", ":"))]]},
                     {"range": LS.CELL, "values": [[LS.text(status)]]}], value_input_option="RAW")
    print(f"✅ [pa_live_calls] {live['lists_open']} open lists and {live['lists_finished']} finished ones written")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
