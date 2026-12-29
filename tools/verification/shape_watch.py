"""
Shape watch — catch breakage nobody has named yet, before a reader trips on it.

Every other check on the Health page tests a failure we already had: the docket column (#152), the outcome the site did
not know (#161), the session read backwards (#163). Each was found AFTER it shipped, by a person. This check does not
know what will break. It learns what each state's published bill tab normally looks like, and fails when the tab stops
looking like itself:

  * INVARIANTS (always on, never learned): the columns the last run saw are still there; every row has a bill number
    and no number repeats; every JSON cell parses; the session never goes backwards; the site can show every value it
    will be handed (the site's own enum types, read from web/src/data/types.ts at run time — not a copied list).
  * NEVER SHRINK within a session: a bill does not leave a session's list. Fewer rows than the session's high mark
    fails until they are back or the session ends (the bill job keeps a bill its source stops listing).
  * NOTHING IS ACCEPTED BECAUSE IT REPEATS (2026-12-29, open_anti_patterns #28): a real loss repeats too. A missing column is accepted
    only when no writer names it any more (we took it out ourselves). A shorter committee or member list is accepted only when it is
    explained: a new session's list, or the people gone no longer serve while nearly every seat has a serving member. A person
    who still serves and lost their seats, or a member list with too few people, keeps failing, by name.
  * LEARNED, per column, from the state's own history (no table a person keeps up — Standard #8, and the same code
    for a 50th state): a column that was never empty in this session going empty (the "read as empty" class: #147,
    #152, #164, #171); a column's filled count falling more than 5% (and 5 cells) below its recent high,
    with no excuse for a column that fell before; a value never seen before in a short-list column is
    reported (INFO, not a failure: a session's first "signed" is news, not a bug).

  * JOINS between tabs (2026-12-19): each id the bill tab points with (sponsor and co-sponsor member ids, the Last
    Committee) must resolve in the tab the site looks it up in (Legislators, Committee_Roster). A join that resolved
    90%+ and collapses under 50% fails at once (the id-format class: #114, #119, #127, #132); a learned rise in the
    unresolved share fails once LEARN_MIN publishes have taught it the state's normal.

History lives in the state's own sheet, tab `Shape_History`, one row per run, newest last, capped at HISTORY_KEEP rows.
The learned rules wait for LEARN_MIN publishes in the current session before they can fail; until then they report
what they would have said. Nothing here writes to the bill tab: it reads it.

Measured before it was written (2026-12-19, docs/architecture/shape_watch.md): the VA, PA and CA tabs as published,
and every bill-job cycle in Metrics_History since November. The one in-session row drop in that history (VA
2026-12-10, 3,645 -> 3,512) was the session-backwards bug, audit #163 — the session rule catches it the same day.
"""
from __future__ import annotations

import ast
import collections
import datetime as _dt
import json
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

HISTORY_TAB = "Shape_History"
HISTORY_HEADER = ["CheckedUTC", "Session", "AsOf", "Rows", "Profile (JSON)", "Findings", "Tab"]
HISTORY_KEEP = 800            # ~100 days for two watched tabs at the guard's 6-hour cadence; ~5,600 cells
LEARN_MIN = 8                 # distinct publishes in this session before a learned rule may fail
VOCAB_MAX = 25                # a column with more distinct values than this is not a short list
VOCAB_LEN = 40                # nor is one whose values run longer than this (titles, status prose)
DROP_PCT = 5                  # filled-count drop that fails a non-volatile column...
DROP_MIN = 5                  # ...when it is also at least this many cells
UNSTICK = 3                   # publishes a column must stand still beside an accepted shorter list to be measured against it
PROFILE_MAX_CHARS = 40_000    # a Sheets cell holds 50,000; the vocab of the widest columns is dropped first
SITE_VALS_MAX = 50            # distinct values recorded per site-read column; any past this are counted, never dropped
SITE_VAL_LEN = 80             # a value longer than this is cut (no value the site can show is anywhere near it)
JOIN_PTS = 5                  # unresolved share (points) above the session's best that fails a learned join...
JOIN_MIN = 5                  # ...when it is also at least this many more unresolved references
COLLAPSE_FROM, COLLAPSE_TO = 90, 50   # a join that resolved >= 90% for 3 publishes and now resolves < 50%: fails at once

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TYPES_TS = os.path.join(ROOT, "web", "src", "data", "types.ts")
# Published column -> the site's TypeScript type that column is read into. The column NAME is the join (the site reads
# by position, and the stability check already pins the positions); the allowed values come from the site's own code.
SITE_ENUM_COLUMNS = {"Outcome": "Outcome", "Chamber": "Chamber", "House Floor": "FloorEvent",
                     "Senate Floor": "FloorEvent"}
# Columns the site reads as a yes/no flag (gviz.ts: `=== "yes"`; anything else reads as "no").
SITE_FLAG_COLUMNS = {"Crossed Over": {"yes", "no"}}
# The joins the site makes between published tabs (2026-12-19). Each id the bill tab points at must resolve in the tab
# it points to: a sponsor's member id opens a Legislators row, a bill's Last Committee opens a Committee_Roster
# committee. The same contract in every state (the tabs are shared formats), so one list serves all of them.
# (name, bill-tab column, JSON key inside that column or None for a plain cell, target tab, target key columns)
JOINS = (
    ("sponsor -> Legislators", "Patron ID", None, "Legislators", ("Member ID", "Other IDs (JSON)")),
    ("co-sponsor -> Legislators", "Co-Patrons (JSON)", "member_id", "Legislators", ("Member ID", "Other IDs (JSON)")),
    ("committee -> Committee_Roster", "Last Committee", None, "Committee_Roster", ("CommitteeKey",)),
)
JOIN_TABS = tuple(sorted({j[3] for j in JOINS}))

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$")
# A date or timestamp value is new every day by nature: never reported as "first time seen" (CA's Last Action column
# holds the action's date, so it would otherwise report every publish).
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATEISH = re.compile(r"^\d{4}-\d{2}-\d{2}([T ][\d:.]+Z?)?$|^\d{1,2}/\d{1,2}/\d{2,4}$")


# ── the site's vocabulary, from its own source ─────────────────────────────────────────────────────────────────────
def site_enums(ts_text: str) -> Dict[str, set]:
    """`export type X = "a" | "b" | ...;` -> {"X": {"a", "b"}}. Comments are stripped first (a commented-out value must
    not count). Pure."""
    clean = re.sub(r"/\*[\s\S]*?\*/", "", ts_text)
    clean = re.sub(r"//[^\n]*", "", clean)
    out = {}
    for m in re.finditer(r"export\s+type\s+(\w+)\s*=\s*([^;]+);", clean):
        body = m.group(2)
        if re.search(r"[{}<>()\[\]]", body):
            continue   # an object or generic type, not a string union
        vals = re.findall(r'"([^"]*)"', body)
        if vals and re.fullmatch(r'[\s|]*("[^"]*"[\s|]*)+', body):
            out[m.group(1)] = set(vals)
    return out


def load_site_enums(path: str = TYPES_TS) -> Dict[str, set]:
    """The site's enums, or raise: a check that cannot read the site's vocabulary must say unknown, not pass."""
    with open(path, encoding="utf-8") as f:
        enums = site_enums(f.read())
    missing = sorted({t for t in SITE_ENUM_COLUMNS.values()} - set(enums))
    if missing:
        raise ValueError(f"web/src/data/types.ts no longer declares {', '.join(missing)} as a string union")
    return enums


# ── profile: what the tab looks like right now ─────────────────────────────────────────────────────────────────────
def meaningful(cell: str, is_json: bool) -> Optional[bool]:
    """True = carries information; False = empty (blank, [], {}, or an object whose every value is blank — CA writes
    {"tally": "", ...} for "no vote"); None = a JSON column cell that does not parse."""
    v = (cell or "").strip()
    if not v:
        return False
    if not is_json:
        return True
    try:
        obj = json.loads(v)
    except ValueError:
        return None
    if isinstance(obj, (list, str)):
        return len(obj) > 0
    if isinstance(obj, dict):
        return any(x not in ("", None, [], {}) for x in obj.values())
    return obj is not None


def _json_or_none(text: str) -> Any:
    """Parsed JSON, or None when the text is not JSON. A header cell that is not the payload is simply not it."""
    try:
        return json.loads(text)
    except ValueError:
        return None


def _payload(header: List[str]) -> dict:
    """The run's JSON payload cell in the header row (session code, as-of), or {} when the header has none."""
    for c in header:
        c = (c or "").strip()
        obj = _json_or_none(c) if c.startswith("{") else None
        if isinstance(obj, dict) and ("universe_count" in obj or "records_written" in obj):
            return obj
    return {}


def _columns(header: List[str]) -> List[Tuple[int, str]]:
    """The named data columns: header cells that are not the payload, a timestamp, or blank."""
    out = []
    for i, c in enumerate(header):
        c = (c or "").strip()
        if c and not c.startswith("{") and not _ISO.match(c):
            out.append((i, c))
    return out


def profile(values: List[List[str]], unique_key: bool = True) -> dict:
    """The tab (header + rows, as gspread get_all_values returns it) -> a small JSON-able profile. Pure.
    unique_key: the first column identifies a row (a bill tab); a roster's first column (Chamber) repeats by design."""
    header = values[0] if values else []
    pay = _payload(header)
    session = str(pay.get("session_code") or pay.get("session_year") or "")
    rows = [r for r in values[1:] if any((x or "").strip() for x in r)]
    keys = [(r[0] if r else "").strip() for r in rows]
    seen, dups = set(), 0
    for k in keys:
        if unique_key and k and k in seen:
            dups += 1
        seen.add(k)
    asof = ""
    for i, name in _columns(header):
        if name.startswith("Data As Of"):
            stamps = {(r[i] if i < len(r) else "").strip() for r in rows} - {""}
            asof = max(stamps) if stamps else ""
    asof = asof or str(pay.get("as_of") or "")
    today = asof[:10]
    cols = {}
    for i, name in _columns(header):
        is_json = "(JSON)" in name
        filled = bad = future = 0
        counts: Dict[str, int] = {}
        longest = 0
        for r in rows:
            cell = (r[i] if i < len(r) else "").strip()
            m = meaningful(cell, is_json)
            if m is None:
                bad += 1
            elif m:
                filled += 1
                if is_json and today and any(d >= today for d in _DATE.findall(cell)):
                    future += 1
                if not is_json:
                    longest = max(longest, len(cell))
                    if len(counts) <= VOCAB_MAX:
                        counts[cell] = counts.get(cell, 0) + 1
        col: Dict[str, Any] = {"filled": filled}
        if is_json:
            col["json_bad"] = bad
            if future:
                col["future"] = future
        elif counts and len(counts) <= VOCAB_MAX and longest <= VOCAB_LEN:
            col["vocab"] = counts
        cols[name] = col
    prof = {"key": (header[0] if header else "").strip(), "rows": len(rows),
            "blank_keys": sum(1 for k in keys if not k), "dup_keys": dups,
            "session": session, "asof": asof, "cols": cols, "site_vals": _site_vals(header, rows)}
    who = next((i for i, name in _columns(header) if name in ("MemberId", "Member ID")), None)
    if not unique_key and who is not None:   # a list of people: how many rows each has, so a shorter list can say whose are gone
        prof["who"] = dict(collections.Counter(r[who].strip() for r in rows if who < len(r) and r[who].strip()))
        for i, name in _columns(header):         # and whose rows hold a value, for a column that is not full
            if 0 < cols[name]["filled"] < len(rows):
                cols[name]["by"] = dict(collections.Counter(r[who].strip() for r in rows if max(i, who) < len(r) and meaningful(r[i].strip(), "(JSON)" in name)))
    marks = [_json_or_none(c) for c in header if (c or "").strip().startswith("{")] if not unique_key else []
    said = next((m["list_session"] for m in marks if isinstance(m, dict) and m.get("list_session")), "")
    if said:
        prof["list_session"] = str(said)
    _fit(prof)
    return prof


def _keys_of(values: Optional[List[List[str]]], cols: Tuple[str, ...]) -> Optional[set]:
    """Every key a target tab answers to (a plain column, or a JSON list column of more ids), or None when the tab is
    absent or lacks the key column (the join cannot be judged; the tab's own shape row says why)."""
    if not values:
        return None
    head = [(c or "").strip() for c in values[0]]
    if cols[0] not in head:
        return None
    idx = [(head.index(c), "(JSON)" in c) for c in cols if c in head]
    out: set = set()
    for r in values[1:]:
        for i, is_json in idx:
            cell = (r[i] if i < len(r) else "").strip()
            if not cell:
                continue
            if not is_json:
                out.add(cell)
                continue
            obj = _json_or_none(cell)
            for v in obj if isinstance(obj, list) else []:
                if isinstance(v, (str, int)) and str(v).strip():
                    out.add(str(v).strip())
    return out


def join_stats(values: List[List[str]], targets: Dict[str, Optional[List[List[str]]]]) -> Dict[str, dict]:
    """{join name: {"refs", "unresolved", "sample"}} for every JOINS entry whose column and target tab exist. Pure.
    A reference is a non-blank id; resolving is exact equality (the site's own join). "sample" names up to 5 ids that
    do not resolve, for the failure message; judge() drops it before the profile is saved."""
    header = [(c or "").strip() for c in (values[0] if values else [])]
    rows = [r for r in values[1:] if any((x or "").strip() for x in r)]
    out: Dict[str, dict] = {}
    for name, col, key, tab, tcols in JOINS:
        if col not in header:
            continue
        keys = _keys_of(targets.get(tab), tcols)
        if keys is None:
            continue
        i = header.index(col)
        refs: List[str] = []
        for r in rows:
            cell = (r[i] if i < len(r) else "").strip()
            if not cell:
                continue
            if key is None:
                refs.append(cell)
                continue
            obj = _json_or_none(cell)
            for x in obj if isinstance(obj, list) else []:
                v = str(x.get(key) or "").strip() if isinstance(x, dict) else ""
                if v:
                    refs.append(v)
        miss = [v for v in refs if v not in keys]
        out[name] = {"refs": len(refs), "unresolved": len(miss), "sample": sorted(set(miss))[:5]}
    return out


def judge_joins(cur: dict, base: List[dict], learned: bool) -> Tuple[List[str], List[str], List[str]]:
    """(failures, notes, held) for cur["joins"] against this session's earlier publishes. Two rules, both on the
    unresolved SHARE so growth never trips them:
      * COLLAPSE (not gated on learning): resolved >= COLLAPSE_FROM% in each of the last 3 publishes, now < COLLAPSE_TO%.
        Both rules' baselines skip publishes where the join failed, so a break keeps failing until it recovers.
        The id-format break (#114, #119, #127, #132: "H0285" written, "H285" looked up) takes a join to ~0% at once.
      * RISE (learned): unresolved share more than JOIN_PTS points, and JOIN_MIN references, above the best of the
        last LEARN_MIN publishes. A join that rose before gets no excuse.
    A join judged now but absent from the history (a new tab) is learned from here, never failed."""
    fails: List[str] = []
    notes: List[str] = []
    held: List[str] = []
    flagged: List[str] = []
    for name, j in (cur.get("joins") or {}).items():
        refs, un = j["refs"], j["unresolved"]
        if not refs:
            continue
        share = _share(j)
        # baselines come only from publishes where this join did NOT fail: a failed publish must never become the
        # thing the next one is compared with, or a break fails once and then passes while still broken (Codex #319)
        series = [p["joins"][name] for p in base if name in (p.get("joins") or {}) and p["joins"][name]["refs"]
                  and name not in p.get("join_flags", [])]
        sample = f" (e.g. {', '.join(j.get('sample') or [])})" if j.get("sample") else ""
        last3 = series[-3:]
        if (len(last3) == 3 and all((1 - x["unresolved"] / x["refs"]) * 100 >= COLLAPSE_FROM for x in last3)
                and 100 - share < COLLAPSE_TO):
            fails.append(f"{name}: {refs - un:,} of {refs:,} ids resolve ({100 - share:.0f}%), after "
                         f"{len(last3)} publishes at {COLLAPSE_FROM}%+{sample}")
            flagged.append(name)
            continue
        wseries = series[-LEARN_MIN:]
        if not wseries:
            continue
        best = min(_share(x) for x in wseries)
        best_un = min(x["unresolved"] for x in wseries)
        if share - best > JOIN_PTS and un - best_un >= JOIN_MIN:
            msg = (f"{name}: {un:,} of {refs:,} ids do not resolve ({share:.1f}%), up from {best:.1f}% in the last "
                   f"{len(wseries)} publishes{sample}")
            if learned:
                fails.append(msg)
                flagged.append(name)
            else:
                held.append(msg)
    if flagged:
        cur["join_flags"] = flagged
    return fails, notes, held


def _share(j: dict) -> float:
    return j["unresolved"] * 100 / j["refs"]


def _site_vals(header: List[str], rows: List[List[str]]) -> Dict[str, dict]:
    """Every distinct value of each column the site maps to a fixed set (Outcome, Chamber, the floor columns, the
    yes/no flags), with counts — recorded apart from the INFO vocab, so no vocab cap (25 values, 40 characters, the
    cell-size trim) can ever hide a value the site cannot show. Past SITE_VALS_MAX distinct values the rest are
    counted in "more", never dropped silently."""
    watched = set(SITE_ENUM_COLUMNS) | set(SITE_FLAG_COLUMNS)
    out: Dict[str, dict] = {}
    for i, name in _columns(header):
        if name not in watched:
            continue
        vals: Dict[str, int] = {}
        more = 0
        for r in rows:
            cell = (r[i] if i < len(r) else "").strip()
            if not cell:
                continue
            cell = cell if len(cell) <= SITE_VAL_LEN else cell[:SITE_VAL_LEN] + "…"
            if cell in vals or len(vals) < SITE_VALS_MAX:
                vals[cell] = vals.get(cell, 0) + 1
            else:
                more += 1
        out[name] = {"vals": vals, "more": more}
    return out


def _fit(prof: dict) -> None:
    """Keep the profile under one cell: drop the vocab of the widest columns first (they lose only INFO novelty)."""
    while len(json.dumps(prof, separators=(",", ":"))) > PROFILE_MAX_CHARS:
        with_vocab = [(len(json.dumps(c.get("vocab"))), n) for n, c in prof["cols"].items() if "vocab" in c]
        if not with_vocab:
            return
        prof["cols"][max(with_vocab)[1]].pop("vocab")


# ── judge: does it still look like itself? ─────────────────────────────────────────────────────────────────────────
def _session_key(s: str) -> Optional[Tuple[int, ...]]:
    """'20271' -> (20271,); PA's '2025_0' -> (2025, 0). None when there are no digits. Compared only within one
    state's own history, so the shapes always match."""
    parts = re.findall(r"\d+", s or "")
    return tuple(int(x) for x in parts) if parts else None


def _publishes(history: List[dict], session: str) -> List[dict]:
    """This session's profiles, one per distinct publish (as-of stamp), oldest first. A guard run that saw the same
    publish again adds nothing: three runs of one publish are one observation, not three."""
    out: List[dict] = []
    last: Optional[str] = None
    for p in history:
        if p.get("session") != session:
            continue
        key = p.get("asof") or None
        if key is not None and key == last:
            out[-1] = p
            continue
        out.append(p)
        last = key
    return out


def written_columns(root: str = ROOT) -> set:
    """Every column name our own tab writers spell out: the strings in the Python at the top level and under states/ (tests left out).
    A published column none of them names was taken out on purpose; one they do name must be on the tab."""
    out: set = set()
    for folder in (root, os.path.join(root, "states")):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py") and not name.startswith("test_"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    out |= {n.value for n in ast.walk(ast.parse(f.read())) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return out


def why_shorter(cur: dict, was: dict, people: Optional[dict]) -> Tuple[bool, str]:
    """(explained?, why) for a list of people that got shorter. `people` = {"serving": ids with a seat today, "seats": how many seats the
    legislature has}, or None when that list could not be read. The two lists can come from one source and fall short together
    (California's do), and then each would excuse the other: the number of seats is what neither can change."""
    a, b = was.get("list_session") or "", cur.get("list_session") or ""
    if not people or not people.get("seats"):
        return False, "who still serves could not be read, so nothing explains it"
    n, seats = people.get("people", len(people["serving"])), people["seats"]
    if (seats - n) * 100 > seats * DROP_PCT:
        return False, f"only {n} of {seats} seats have a serving member, so the source itself is short"
    if "who" not in cur or "who" not in was:
        return False, "the earlier list has no names to compare"
    if a and b and b > a:   # a new session names its committees afresh: as large a share of the members must have a place as before
        now, then = (sum(m in p["who"] for m in people["serving"]) for p in (cur, was))
        if (then - now) * 100 > then * DROP_PCT and then - now >= DROP_MIN:
            return False, f"the new list for session {b} names {now} serving members, the last one named {then}"
        return True, f"a new list for session {b}"
    lost = {m: k - cur["who"].get(m, 0) for m, k in was["who"].items() if m in people["serving"] and cur["who"].get(m, 0) < k}
    if sum(lost.values()) >= DROP_MIN and sum(lost.values()) * 100 > was["rows"] * DROP_PCT:
        return False, f"{sum(lost.values())} row(s) of {len(lost)} people who still serve are gone (e.g. {', '.join(sorted(lost)[:5])})"
    return True, f"those gone no longer serve, and {n} of {seats} seats are filled"


def _expect(cur: dict, was: dict) -> Dict[str, int]:
    """What each column should hold in an accepted shorter list: what the people still on it held before. A new session's list names its
    chairs afresh, so there a column that was not full starts from what it holds now."""
    fresh = (cur.get("list_session") or "") > (was.get("list_session") or "")
    out = {}
    for name, c in cur["cols"].items():
        held = was["cols"].get(name, {}).get("by")
        if held is None:                              # it was full: every row should still have a value
            out[name] = cur["rows"] if was["cols"].get(name, {}).get("filled") == was["rows"] else c["filled"]
        else:
            out[name] = c["filled"] if fresh else sum(min(k, cur["who"].get(m, 0)) for m, k in held.items())
    return out


def judge(cur: dict, history: List[dict], enums: Optional[Dict[str, set]] = None,
          has_site: bool = True, begun: Optional[Callable[[str], bool]] = None, written: Optional[set] = None,
          people: Optional[dict] = None) -> Tuple[List[str], List[str]]:
    """(failures, notes) — failures fail the check; notes are reported with it (INFO). Unit-tested. Its one side
    effect: it sets cur["flags"] (the columns it failed), which the history row carries forward. `begun` says whether a session
    can have started (session_gate.py): one that cannot was a wrong reading, so it is a failure while it shows and no
    baseline afterwards (#24)."""
    fails: List[str] = []
    notes: List[str] = []
    # The baseline is the last HEALTHY profile, never simply the last one: a run that failed an invariant is saved
    # too, and comparing against it would pass the very next run of the same break (a column gone, a session gone
    # backwards) — one failing run, then silence. Profiles that broke an invariant carry "bad".
    healthy = [p for p in history if not p.get("bad")]
    last = healthy[-1] if healthy else None
    bad: List[str] = []

    # invariants
    key = cur.get("key") or "first column"
    if cur["rows"] == 0:
        fails.append("the tab has no rows")
    if cur["blank_keys"]:
        fails.append(f"{cur['blank_keys']} row(s) have no {key}")
    if cur["dup_keys"]:
        fails.append(f"{cur['dup_keys']} {key} value(s) appear more than once")
    for name, c in cur["cols"].items():
        if c.get("json_bad"):
            fails.append(f"{c['json_bad']} cell(s) in {name} are not readable JSON")
    if last:
        gone = [n for n in last["cols"] if n not in cur["cols"]]
        if gone:
            ours = [n for n in gone if written is None or n in written]
            if ours:   # our own code still writes it, so it was lost, however long it stays away
                fails.append(f"column(s) gone since the last healthy run: {', '.join(ours)}")
                bad.append("columns")
            if len(ours) < len(gone):
                notes.append(f"column(s) taken out: {', '.join(n for n in gone if n not in ours)}; no job writes them any more")
        new = [n for n in cur["cols"] if n not in last["cols"]]
        if new:
            notes.append(f"new column(s): {', '.join(new)}")
        b = _session_key(cur.get("session", ""))
        keys = [(k, p.get("session", "")) for p in healthy for k in [_session_key(p.get("session", ""))]
                if k is not None and (begun is None or begun(p["session"]))]
        early = b is not None and begun is not None and not begun(cur["session"])
        if early:
            fails.append(f"session {cur['session']} cannot have begun yet")
            bad.append("session")
        if b is not None and keys and not early:
            top_key, top = max(keys)
            if b < top_key:
                # No un-stick: a session code never legitimately goes back (#163). It fails until the bill job
                # publishes the right session again (or a person clears the Shape_History rows).
                fails.append(f"the session went backwards: {top} -> {cur['session']}")
                bad.append("session")
            elif b > top_key and _session_key(last.get("session", "")) == top_key:
                notes.append(f"new session {cur['session']} (was {top}): learning starts again")
    site_fails: List[str] = []
    if enums is not None:
        sv = cur.get("site_vals", {})
        for col, allowed, what in ([(c, enums.get(t, set()), "the site cannot show") for c, t in SITE_ENUM_COLUMNS.items()]
                                   + [(c, a, "the site reads as 'no'") for c, a in SITE_FLAG_COLUMNS.items()]):
            rec = sv.get(col)
            if rec is None:
                continue
            vals = rec.get("vals", {})
            unknown = sorted(v for v in vals if v not in allowed)
            extra = f" and {rec['more']:,} more cell(s) past {SITE_VALS_MAX} distinct values" if rec.get("more") else ""
            if unknown or extra:
                site_fails.append(f"{col} has value(s) {what}: "
                                  + ", ".join(f"{v!r} ({vals[v]})" for v in unknown[:5]) + extra)
        for col, typ in SITE_ENUM_COLUMNS.items():
            # A blank is a value too: where the site's type has no "" (Outcome, Chamber), a blank cell is shown as
            # something it is not — "In progress", or a chamber guessed from the bill number (#155, #161).
            c = cur["cols"].get(col)
            if c is not None and "" not in enums.get(typ, set()) and c["filled"] < cur["rows"]:
                site_fails.append(f"{cur['rows'] - c['filled']:,} row(s) have no {col}; the site has no way to show that")

    if has_site:
        fails.extend(site_fails)
    else:
        # A state with no site yet (NY): nothing reads these values, so they are not a failure — but they are exactly
        # what its site would have to map first, so they are reported.
        notes.extend(f"no site yet, so not failed: {x}" for x in site_fails)

    if cur["rows"] == 0:
        bad.append("rows")
    cur["bad"] = bad

    # Never shrink within a session, however long it lasts: the bill job keeps the last row of a bill its source stops listing
    # (publish_breaker.keep_rows), so a shorter list means bills were lost on our side.
    pubs = _publishes(history + [cur], cur.get("session", ""))
    if cur.get("session") and len(pubs) >= 2:
        high = max(p["rows"] for p in pubs[:-1])
        if cur["rows"] < high:
            fails.append(f"the bill list shrank within session {cur['session']}: {cur['rows']:,} rows, "
                         f"down from {high:,}")

    # A list with no session (a roster, a directory) is judged on its SIZE here and on how full its columns are below.
    # Without this split a real shorter list failed every column for ever: on 2026-12-22 Open States dropped 108
    # departed members from CA's rosters (580 -> 472, "members we cannot match" 119 -> 0) and nothing could accept it.
    # A big fall fails, and opens an incident, until the people gone are explained (why_shorter) or are back.
    if not cur.get("session") and cur["rows"] and len(pubs) > LEARN_MIN:
        since = max((i for i, p in enumerate(pubs[:-1]) if p.get("rows_accepted")), default=0)
        okays = [p for p in pubs[since:-1] if p.get("rows_accepted") or not (p.get("rows_flagged") or p.get("flags"))][-LEARN_MIN:]
        was = max(okays, key=lambda p: p["rows"], default={"rows": 0})
        high = was["rows"]
        if high - cur["rows"] >= DROP_MIN and (high - cur["rows"]) * 100 > high * DROP_PCT:
            explained, why = why_shorter(cur, was, people)
            if explained:
                cur["rows_accepted"] = True
                cur["expect"] = _expect(cur, was)
                notes.append(f"the list is {cur['rows']:,} rows (was {high:,}): {why}")
            else:
                cur["rows_flagged"] = True
                fails.append(f"the list shrank: {cur['rows']:,} rows, down from {high:,}; {why}")

    # learned, per column. A failing column is recorded in the profile's "flags" (the caller saves it), so the
    # transitions INTO a failure are never later learned as "this column drops sometimes" — otherwise a real break
    # would become the level later publishes are measured against.
    base = pubs[:-1]
    learned = len(base) >= LEARN_MIN
    held: List[str] = []
    flags: List[str] = []
    for name, c in cur["cols"].items():
        series = [(p["cols"][name]["filled"], name in p.get("flags", []), bool(p["cols"][name].get("future")))
                  for p in base if name in p["cols"]]
        if not series:
            continue
        if any(f for _, _, f in series[-1:]):
            continue   # it lists things still to come (meetings, hearings): they pass, and the count falls by nature
        # "read as empty" (#147, #152, #164, #171): empty now, after >= 3 publishes that all had values. Not gated on
        # LEARN_MIN — no healthy column empties every row at once — and it keeps failing while the column stays
        # empty: a field the source stopped sending is a contract break a person must see.
        if c["filled"] == 0:
            k = len(series)
            while k and series[k - 1][0] == 0:
                k -= 1
            before = [v for v, _, _ in series[:k]]
            if len(before) >= 3 and all(v > 0 for v in before):
                fails.append(f"{name} is empty in every row (it had values in all {len(before)} earlier publishes "
                             f"this session)")
                flags.append(name)
            continue
        # the reference skips publishes where this column failed (the rule the joins follow): after LEARN_MIN broken
        # publishes the broken level would otherwise become the reference and the break would pass while still there
        okpubs = [p for p in base if name in p["cols"] and name not in p.get("flags", [])][-LEARN_MIN:]
        # with no session, a shorter list is judged above, so here a column is held to the share it used to fill
        ref = max((p["cols"][name]["filled"] if cur.get("session") or p["rows"] <= cur["rows"]
                   else p["cols"][name]["filled"] * cur["rows"] // p["rows"] for p in okpubs), default=0)
        # An accepted shorter list is a different set of people, so its columns are measured against that list, not the
        # old one (CA, 2026-12-26: the departed held 29 of 113 titles, and Role failed for ever at 84). Only a column
        # that stood still for the same UNSTICK checks is taken, and a later fall from that level still fails.
        acc = max((i for i, p in enumerate(pubs) if p.get("rows_accepted")), default=None)
        if not cur.get("session") and acc is not None and name in pubs[acc].get("expect", {}):
            after = [p for p in pubs[acc + 1:-1] if name in p["cols"] and name not in p.get("flags", [])]
            ref = max([pubs[acc]["expect"][name] * min(cur["rows"], pubs[acc]["rows"]) // max(pubs[acc]["rows"], 1)]
                      + [p["cols"][name]["filled"] * min(cur["rows"], p["rows"]) // max(p["rows"], 1) for p in after[-LEARN_MIN:]])
        elif not cur.get("session") and acc is not None:   # accepted before 2026-12-29, when three checks alike were enough
            stood = [p["cols"].get(name, {}).get("filled") for p in pubs[max(0, acc - UNSTICK + 1):acc + 1]]
            if len(stood) == UNSTICK and len(set(stood)) == 1 and stood[0]:
                after = [p for p in pubs[acc + 1:-1] if name in p["cols"] and name not in p.get("flags", [])]
                ref = max(p["cols"][name]["filled"] if p["rows"] <= cur["rows"]       # scaled to this list's size
                          else p["cols"][name]["filled"] * cur["rows"] // p["rows"]
                          for p in [pubs[acc]] + after[-LEARN_MIN:])
        drop = ref - c["filled"]
        if drop >= DROP_MIN and drop * 100 > ref * DROP_PCT:
            msg = f"{name} filled in {c['filled']:,} rows, down from {ref:,} in the last {len(okpubs)} publishes"
            if learned:   # a column that fell before gets no excuse: a real loss would use it too (measured: none ever fell)
                fails.append(msg)
                flags.append(name)
            else:
                held.append(msg)
    cur["flags"] = flags
    jf, jn, jh = judge_joins(cur, base, learned)
    fails.extend(jf)
    notes.extend(jn)
    held.extend(jh)
    for j in (cur.get("joins") or {}).values():
        j.pop("sample", None)          # for the message only; the saved profile stays small
    # novelty: INFO only
    for name, c in cur["cols"].items():
        vocab = c.get("vocab")
        if not vocab:
            continue
        seen = set()
        for p in history:
            seen |= set(p.get("cols", {}).get(name, {}).get("vocab", {}) or {})
        if not seen:
            continue
        new = sorted(v for v in vocab if v not in seen and not _DATEISH.match(v))
        if new:
            notes.append(f"first time seen in {name}: " + ", ".join(f"{v!r} ({vocab[v]})" for v in new[:5]))
    if held:
        notes.append(f"learning ({len(base)} of {LEARN_MIN} publishes this session) — would flag: " + "; ".join(held))
    elif not learned and cur.get("session"):
        notes.append(f"learning ({len(base)} of {LEARN_MIN} publishes this session)")
    return fails, notes


# ── history rows ───────────────────────────────────────────────────────────────────────────────────────────────────
def history_row(now: _dt.datetime, prof: dict, fails: List[str], notes: List[str], tab: str) -> List[Any]:
    return [now.strftime("%Y-%m-%dT%H:%M:%SZ"), prof.get("session", ""), prof.get("asof", ""), prof["rows"],
            json.dumps(prof, separators=(",", ":")), " | ".join(["FAIL: " + f for f in fails] + notes)[:4000], tab]


def read_history(values: List[List[str]], tab: str) -> Tuple[List[dict], int]:
    """Shape_History values -> (this tab's profiles oldest first, unreadable row count). An unreadable row is counted
    and skipped (it costs one observation, never the whole history); the caller reports the count."""
    out: List[dict] = []
    bad = 0
    if not values or [c.strip() for c in values[0][:len(HISTORY_HEADER)]] != HISTORY_HEADER:
        return out, (len(values) if values else 0)
    for r in values[1:]:
        if (r[6] if len(r) > 6 else "").strip() != tab:
            continue
        try:
            p = json.loads(r[4])
            if not isinstance(p, dict) or "cols" not in p or "rows" not in p:
                raise ValueError("not a profile")
            out.append(p)
        except (ValueError, IndexError):
            bad += 1
    return out, bad


def guard_row(fails: List[str], notes: List[str], history_bad: int = 0, tab: str = "", bill_tab: bool = True) -> dict:
    """The Guard_Status row this check contributes: `check:shape` for the bill tab, `check:shape:<tab>` for any other
    watched tab (its own row, so one tab's failure never hides behind another's pass). Pure."""
    detail = "; ".join(fails + notes)
    if history_bad:
        detail = f"{history_bad} unreadable Shape_History row(s) skipped; " + detail
    check, label = ("check:shape", LABEL) if bill_tab else (f"check:shape:{tab}", f"Shape watch, {tab} tab — it still "
                                                            f"looks like itself (columns, rows, how full)")
    return {"check": check, "label": label, "every": "every guard run", "last_success": None, "fails": 0,
            "url": "", "last_run": None, "recent": "", "since": None,
            "state": "failing" if fails else "ok",
            "detail": (detail or "the published tab looks like itself: columns, keys, JSON, session, size, fill, joins")[:300]}


def _waiting(row: dict, why: str) -> dict:
    """An empty tab whose source is provably empty is not due yet: never a pass, never an incident."""
    return {**row, "state": "not_yet_due"} if why and row["state"] == "ok" else row


LABEL = ("Shape watch — the published bills still look like themselves (columns, keys, session, size, how full, "
         "links to other tabs)")


def unknown_row(why: str, tab: str = "", bill_tab: bool = True) -> dict:
    r = guard_row([], [], 0, tab, bill_tab)
    return {**r, "state": "unknown", "detail": f"could not run: {why}"[:300]}


# ── I/O (CI): one read of the bill tab, one of the history, one append ─────────────────────────────────────────────
def run(open_sheet, sheet_id: str, tab: str, now: _dt.datetime, io_errors, write: bool = True,
        has_site: bool = True, bill_tab: bool = True, why_empty: Optional[Callable[[], str]] = None,
        begun: Optional[Callable[[str], bool]] = None, people: Optional[Callable[[], Optional[dict]]] = None) -> dict:
    """Read, judge, append (write=False: read and judge only — the guard's --dry). Returns the Guard_Status row. Only
    the reads and writes a Sheets call can EXPECT to fail are caught (io_errors), and they make the row unknown — never
    a pass; a bug in the pure code fails loudly (#105). bill_tab=False: another tab the site reads (a roster) — no
    site-vocabulary rules, and its first column may repeat. why_empty: asked only when the tab has no rows; the state
    job's own proof that its source lists nothing yet ("" = no proof, so an empty tab fails as before)."""
    import gspread
    try:
        sh = open_sheet(sheet_id)
        values = sh.worksheet(tab).get_all_values()
    except gspread.exceptions.WorksheetNotFound:
        return guard_row([f"the {tab} tab does not exist"], [], 0, tab, bill_tab)
    except io_errors as e:
        return unknown_row(f"the {tab} tab is unreadable ({type(e).__name__}: {e})", tab, bill_tab)
    try:
        ws = sh.worksheet(HISTORY_TAB)
        hist_values = ws.get_all_values()
    except gspread.exceptions.WorksheetNotFound:
        ws, hist_values = None, []
    except io_errors as e:
        return unknown_row(f"{HISTORY_TAB} is unreadable ({type(e).__name__}: {e})", tab, bill_tab)
    history, bad = read_history(hist_values, tab)
    enums = None
    if bill_tab:   # the site's vocabulary governs the bill tab's columns only
        try:
            enums = load_site_enums()
        except (OSError, ValueError) as e:
            return unknown_row(f"the site's vocabulary is unreadable ({e})", tab, bill_tab)
    prof = profile(values, unique_key=bill_tab)
    join_notes: List[str] = []
    if bill_tab:
        targets: Dict[str, Optional[List[List[str]]]] = {}
        for t in JOIN_TABS:
            try:
                targets[t] = sh.worksheet(t).get_all_values()
            except gspread.exceptions.WorksheetNotFound:
                targets[t] = None                     # a state without this tab: its joins are simply not judged
            except io_errors as e:
                targets[t] = None
                join_notes.append(f"joins to {t} not judged: unreadable ({type(e).__name__})")
        prof["joins"] = join_stats(values, targets)
    who = people() if people else None
    if who and who.get("list_session"):        # the bill tab's word, where the list's own tab does not say
        prof["list_session"] = prof.get("list_session") or who["list_session"]
    fails, notes = judge(prof, history, enums, has_site, begun, written_columns(), who)
    notes = notes + join_notes
    waiting = why_empty() if why_empty and prof["rows"] == 0 else ""
    if waiting and fails == ["the tab has no rows"]:
        fails, notes = [], [f"empty, as its source is: {waiting}"] + notes
    if not write:
        return _waiting(guard_row(fails, notes + ["dry run: profile not saved"], bad, tab, bill_tab), waiting)
    try:
        if ws is None:
            ws = sh.add_worksheet(title=HISTORY_TAB, rows=HISTORY_KEEP + 10, cols=len(HISTORY_HEADER))
            ws.update(values=[HISTORY_HEADER], range_name="A1", value_input_option="RAW")
            print(f"🆕 [shape_watch] created the {HISTORY_TAB} tab")
        elif not hist_values:
            # The tab exists but is empty (made by hand, or cleared to reset): nothing of anyone's to lose. Start it.
            ws.update(values=[HISTORY_HEADER], range_name="A1", value_input_option="RAW")
            hist_values = [HISTORY_HEADER]
            print(f"🆕 [shape_watch] {HISTORY_TAB} was empty: wrote its header")
        elif [c.strip() for c in hist_values[0][:len(HISTORY_HEADER)]] != HISTORY_HEADER:
            # A tab by that name that is not ours: never overwrite what we did not write. Say so, keep judging.
            return guard_row(fails, notes + [f"{HISTORY_TAB} exists but is not this check's history; not written"], bad,
                             tab, bill_tab)
        ws.append_row(history_row(now, prof, fails, notes, tab), value_input_option="RAW")
        n = len(hist_values) - 1 + 1           # rows of history now, excluding the header
        if n > HISTORY_KEEP:
            ws.delete_rows(2, 1 + n - HISTORY_KEEP)
    except io_errors as e:
        # The verdict stands (it was computed from a good read); losing one history row is counted, not hidden.
        print(f"⚠️ [API_FAILURE] [shape_watch] could not append to {HISTORY_TAB}: {type(e).__name__}: {e}")
        notes = notes + [f"this run's profile was not saved ({type(e).__name__})"]
    return _waiting(guard_row(fails, notes, bad, tab, bill_tab), waiting)
