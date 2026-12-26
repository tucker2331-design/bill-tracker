#!/usr/bin/env python3
"""Do committee transcripts improve the forecast of what happens to a bill next? Plan, tries and result:
docs/testing/transcript_prediction.md (the plan was written before any result).

  python3 tools/calibration/transcript_predict.py rows <captions dir> <ia_rows.json> <rows.json>
  python3 tools/calibration/transcript_predict.py test <rows.json>            two thirds only
  python3 tools/calibration/transcript_predict.py locked <rows.json> <target> <try>    the locked third: once, for one chosen try

Needs scikit-learn 1.10 or newer (`alpha`, the strength setting, replaced `C` in that version).

Research only: caption text is read here to measure, never shown to a user, and never saved in the repo.
"""
from __future__ import annotations

import collections
import datetime as dt
import hashlib
import json
import os
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "transcripts"))
from corpus import CONTROL, load  # noqa: E402
from meeting_demo import caption_lines  # noqa: E402

NAMED = re.compile(r"\b(?:(HOUSE|SENATE) BILL(?: NUMBER)?|([HS])\.? ?B\.?)[ ?,.]{0,3}(\d{1,4})(?:[ ,-](\d{1,3}))?\b")
REPORT = re.compile(r"report", re.I)
STOPPED = re.compile(r"fail|defeat|indefinitely|laid on|laying on|strik|continu|incorporat|pass(?:ed|ing) by", re.I)
PASSED = {"H": re.compile(r"\bpassed (?:the )?house\b|^H?\s*VOTE: *(?:block vote )?passage", re.I),
          "S": re.compile(r"\bpassed (?:the )?senate\b", re.I)}
BOTH = re.compile(r"\benrolled\b|signed by (?:the )?(?:president|speaker)|approved by governor|chapter \d|vetoed", re.I)
MONEY = re.compile(r"appropriations|finance", re.I)


def iso(d: str) -> str:
    m, x, y = d.split("/")
    return f"{int(y) + 2000 if len(y) == 2 else int(y)}-{int(m):02d}-{int(x):02d}"


def locked(session: str, bill: str) -> bool:
    return int(hashlib.sha256(f"{session} {bill}".encode()).hexdigest(), 16) % 3 == 0


def segments(vtt: str, docket: set) -> dict:
    """{bill: {seconds, text}}. A line belongs to the last bill named that really had a vote in that chamber that day, so a
    misheard number or a passing mention of another bill does not cut the debate."""
    out: dict = collections.defaultdict(lambda: {"seconds": 0.0, "text": []})
    cur, prev_t, prev = None, None, ""
    for t, line in caption_lines(vtt):
        for m in NAMED.finditer((prev[-24:] + " " + line).upper()):
            ch = (m[1] or m[2])[0]
            # captions split long numbers ("SENATE BILL 11 65"): take the joined number when it was voted on that day
            for num in ([m[3] + m[4]] if m[4] else []) + [m[3]]:
                if f"{ch}B {int(num)}" in docket:
                    cur = f"{ch}B {int(num)}"
                    break
        prev = line
        if cur:
            if prev_t is not None and 0 <= t - prev_t <= 120:
                out[cur]["seconds"] += t - prev_t
            out[cur]["text"].append(line)
        prev_t = t
    return {b: {"seconds": s["seconds"], "text": " ".join(s["text"])} for b, s in out.items()}


def build(cap_dir: str, ia_rows: str, out: str) -> None:
    import committee_votes as CV
    from corpus import _party_lookup
    party, _ = _party_lookup()
    corpus = {(b["session"], b["bill"]): b for b in load()["bills"]}
    d = CV.load()
    ballots = collections.defaultdict(list)
    for v in d["votes"]:
        if v["venue"] != "floor":
            ballots[(v["session"], v["vote_id"])].append((v["name"], v["opt"]))
    day = collections.defaultdict(list)
    for (ses, vid), e in d["events"].items():
        m = re.match(r"^([HS]B)\s*0*(\d+)$", e.get("bill") or "")
        if m and e["venue"] != "floor" and e.get("date") and iso(e["date"])[:4] == ses:
            day[(iso(e["date"]), e["chamber"])].append((f"{m[1]} {int(m[2])}", vid, e))
    lost: collections.Counter = collections.Counter()
    rows = []
    with open(ia_rows, encoding="utf-8") as fh:
        items = json.load(fh)
    for date, ident, title, _added in items:
        path = os.path.join(cap_dir, f"{ident}.vtt")
        if not os.path.exists(path):
            continue
        ch = "H" if "-house-" in ident else "S"
        if "session" in ident or " Session" in title:
            lost["floor session"] += 1
            continue
        events = day.get((date, ch), [])
        if not events:
            lost["no recorded committee vote that day"] += 1
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            segs = segments(fh.read(), {b for b, _, _ in events})
        if not segs:
            lost["no voted bill named"] += 1
        for bill, seg in segs.items():
            ses = date[:4]
            b = corpus.get((ses, bill))
            mine = [(v, e) for x, v, e in events if x == bill]
            good = [(v, e) for v, e in mine if REPORT.search(e["desc"]) and not STOPPED.search(e["desc"])]
            if not b or b["chief_party"] not in ("Democratic", "Republican"):
                lost["bill or patron's party not known"] += 1
                continue
            if not good or len(seg["text"].split()) < 40:
                lost["did not survive that day" if not good else "under 40 words"] += 1
                continue
            vid, e = good[-1]
            tally: dict = {"Democratic": [0, 0], "Republican": [0, 0]}
            for name, opt in ballots[(ses, vid)]:
                p = party(name)
                if p in tally and opt in ("yes", "no"):
                    tally[p][0] += opt == "yes"
                    tally[p][1] += 1
            own, opp = b["chief_party"], "Republican" if b["chief_party"] == "Democratic" else "Democratic"
            later = [(x, t) for x, t, *_ in b["actions"] if x >= date]
            n = max(1, e["yes"] + e["no"])
            # the next recorded vote anywhere after today: does it get harder?
            nxt = [t for x, t, *_ in b["actions"] if x > date and re.search(r"\(\d+-Y \d+-N", t)
                   and not re.search(r"reconsider|waived|dispensed|block vote|suspend", t, re.I)]
            m2 = re.search(r"\((\d+)-Y (\d+)-N", nxt[0]) if nxt else None
            next_no = int(m2[2]) / max(1, int(m2[1]) + int(m2[2])) if m2 else None
            rows.append({
                "session": ses, "bill": bill, "date": date, "meeting": ident, "ch": ch, "locked": locked(ses, bill),
                "passed_ch": int(any(PASSED[ch].search(t) for _x, t in later)),
                "passed_both": int(any(BOTH.search(t) for _x, t in later)),
                "next_no": next_no, "law": int(any(re.search(r"approved by governor|chapter \d", t, re.I) for _x, t in later)),
                "yes": e["yes"] / n, "n": n, "sub": int(e["venue"] == "subcommittee"),
                "own_yes": tally[own][0] / tally[own][1] if tally[own][1] else 1.0,
                "opp_yes": tally[opp][0] / tally[opp][1] if tally[opp][1] else e["yes"] / n,
                "second": int(bill[0] != ch), "house": int(ch == "H"),
                "runs_ch": int(CONTROL[int(ses)][0 if ch == "H" else 1] == own),
                "runs_other": int(CONTROL[int(ses)][1 if ch == "H" else 0] == own),
                "to_money": int(bool(re.search(r"refer", e["desc"], re.I) and MONEY.search(e["desc"]))),
                "changed": int(bool(re.search(r"substitute|amendment", e["desc"], re.I))),
                "cop_own": sum(p == own for p in b["cop_parties"]), "cop_opp": sum(p == opp for p in b["cop_parties"]),
                "companion": int(bool(b.get("companion"))),
                "day": (dt.date.fromisoformat(date) - dt.date(int(ses), 1, 8)).days,
                "title": b["title"], "desc": e["desc"], "seconds": seg["seconds"], "text": seg["text"]})
    # some meetings are in the archive twice, and a bill voted in one room can be named in another that day: keep one row per
    # bill, chamber and day, the longest talk
    best: dict = {}
    for r in rows:
        k = (r["session"], r["bill"], r["ch"], r["date"])
        if k not in best or len(r["text"]) > len(best[k]["text"]):
            best[k] = r
    lost["same bill, same day, shorter copy"] = len(rows) - len(best)
    rows = list(best.values())
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh)
    by = collections.Counter((r["session"], r["ch"]) for r in rows)
    print(f"{len(rows)} rows, {len({(r['session'], r['bill']) for r in rows})} bills, "
          f"{len({r['meeting'] for r in rows})} meetings; {dict(sorted(by.items()))}")
    for y in ("passed_ch", "passed_both"):
        print(f"  {y}: {np.mean([r[y] for r in rows]):.1%}; by session",
              {s: f"{np.mean([r[y] for r in rows if r['session'] == s]):.0%}" for s in sorted({r['session'] for r in rows})})
    print("  left out, counted:", dict(lost))


# ── scoring ──────────────────────────────────────────────────────────────────────────────────────────────────
BASE = ["yes", "sub", "own_yes", "opp_yes", "second", "house", "runs_ch", "runs_other", "to_money", "changed", "cop_own",
        "cop_opp", "companion", "day"]
COUNTS = {
    "public": r"MY NAME IS|I(?:'M| AM) HERE (?:ON BEHALF|REPRESENTING)|ON BEHALF OF",
    "oppose": r"IN OPPOSITION|\bOPPOSE|SPEAK(?:ING)? AGAINST|URGE YOU TO (?:VOTE NO|OPPOSE)|RESPECTFULLY OPPOSE",
    "support": r"IN SUPPORT|SUPPORT (?:OF )?(?:THE|THIS) BILL|STRONGLY SUPPORT|URGE (?:YOU TO|YOUR) SUPPORT",
    "worry": r"\bCONCERN|\bWORR(?:Y|IED)|\bPROBLEM|UNINTENDED",
    "cost": r"FISCAL|\bCOSTS?\b|\bBUDGET|APPROPRIAT|\bFUNDING",
    "work": r"WORK(?:ING)? (?:WITH|ON)|STAKEHOLDER|CONTINUE (?:TO )?WORK|NEGOTIAT|COMPROMISE",
    "agree": r"NO OPPOSITION|UNCONTESTED|SAME AS|IDENTICAL|HOUSEKEEPING|TECHNICAL|CLEAN ?UP",
    "last_year": r"LAST YEAR|LAST SESSION|YEAR BEFORE|VETO",
}


def spoken(r: dict) -> list:
    t = r["text"].upper()
    w = max(1, len(t.split()))
    f = [np.log1p(r["seconds"]), np.log1p(w), np.log1p(t.count(">>")), np.log1p(t.count("?")), 1000 * t.count("?") / w]
    for pat in COUNTS.values():
        k = len(re.findall(pat, t))
        f += [np.log1p(k), float(k > 0)]
    return f


# The chair calls for each side on nearly every bill ("anyone in opposition?"), so those words alone are ritual. Read by hand
# on unlocked bills, 2026-12-26: what tells is who speaks after the call, and what people say for themselves.
WHO = r"\b(?:ANYONE|ANYBODY|SOMEONE|SOMEBODY|ANY|THOSE|OTHERS?|FOLKS|SPEAKERS?|WITNESSES|PERSONS?|PEOPLE|TESTIMONY|AUDIENCE|MEMBERS OF THE PUBLIC)\b"
PRO, CON = r"\b(?:IN SUPPORT|IN FAVOR|SUPPORT OF|FOR THE BILL|WHO SUPPORTS?)\b", r"\b(?:OPPOSITION|OPPOSED TO|OPPOSED|OPPOSES?|AGAINST)\b"
INVITE = re.compile(WHO + r"(?P<mid>[^.?!>]{0,90}?)(?:(?P<pro>" + PRO + r")|(?P<con>" + CON + r")|(?P<any>\b(?:SPEAK|TESTIFY|COMMENTS?) (?:TO|ON|ABOUT|REGARDING) (?:THE |THIS |THAT |IT|HOUSE |SENATE |[HS]B)))")
BOTH_SIDES = re.compile(r"^[^.?!>]{0,40}\b(?:OR|AND)\b[^.?!>]{0,25}" + CON)
ROLL = re.compile(r"\b(?:AYES?|SIGNIFY|SAY(?:ING)?|ADOPT(?:ING|ED)?|HEARING NONE|MOTION (?:HAS|IS|CARRIES|PASSES))\b|\bI\. ")


def invites(t: str) -> list:
    """[(where, "for" | "against" | "either")]: the chair asking the public to speak. "All those in favor, say aye" and "any opposed?" are votes on a motion, not invitations."""
    out = []
    for m in INVITE.finditer(t):
        side = "for" if m["pro"] else "against" if m["con"] else "either"
        head, tail = t[max(0, m.start() - 45):m.start()], t[m.end():m.end() + 45]
        if side == "either" and (not re.search(r"WISH|WANT|LIKE|HERE|ONLINE|WAITING|TESTI", m["mid"]) or re.search(r"\b(?:CAN|COULD|MAY BE|MIGHT BE|QUESTIONS?|HAVE (?:SOME|A))\b", head[-25:] + m["mid"])):
            continue
        if m["con"] == "AGAINST" and not re.search(r"SPEAK|TESTI|HERE|ONLINE|ROOM", m["mid"]):
            continue
        if side == "against" and re.search(r"\b(?:WERE|WAS|HEARD|APPEAR|SAID|FROM THE SAME)\b", head[-20:] + m["mid"]):
            continue
        if side != "either":
            asks = re.search(r"SPEAK|TESTI|HERE|ROOM|ONLINE|AUDIENCE|WISH|LIKE|WANT|COME", m["mid"] + tail)
            if re.search(r"\bALL (?:OF )?$", head) or ROLL.search(tail) or (not asks and ROLL.search(head)) or (m[0].startswith("THOSE") and not asks) or re.match(r"ANY OPPOSED", m[0]):
                continue
            if side == "for" and BOTH_SIDES.match(tail):
                side = "either"
        out.append((m.end(), side))
    return out


CALL_END = re.compile(r"BACK (?:TO|BEFORE) THE COMMITTEE|BEFORE THE COMMITTEE|IS THERE A MOTION|WHAT'?S? (?:IS )?THE (?:WILL|PLEASURE)|MOVE (?:TO|THAT WE) REPORT|MOTION")
SAYS_FOR = re.compile(r"\b(?:I|WE|WE'RE|I'M|ASSOCIATION|COALITION|CHAMBER|LEAGUE|COUNTY|CITY)\b(?: \w+'?\w*){0,4} (?:SUPPORTS?|IN (?:STRONG |FULL )?SUPPORT|IN FAVOR)\b|(?:ASK|URGE)(?: \w+){0,3} (?:YOUR |TO )?SUPPORT|VOTE YES")
SAYS_AGAINST = re.compile(r"\b(?:I|WE|WE'RE|I'M|ASSOCIATION|COALITION|CHAMBER|LEAGUE|COUNTY|CITY)\b(?: \w+'?\w*){0,4} (?:OPPOSE|OPPOSES|IN (?:STRONG |RESPECTFUL )?OPPOSITION|OPPOSED TO THIS)\b|(?:ASK|URGE)(?: \w+){0,3} (?:TO )?(?:OPPOSE|VOTE NO|REJECT)|VOTE NO\b")
NOT_AGAINST = re.compile(r"\b(?:NOT|NO|DON'T|WITHDR\w+|REMOVED?)\b(?: \w+){0,3} (?:OPPOSE\w*|OPPOSITION)")
WITNESS = re.compile(r"MY NAME IS|ON BEHALF OF|REPRESENTING\b|\bI'M WITH THE\b|\bI AM WITH THE\b")
DOUBT = re.compile(r"\bCONCERNS?\b|\bRELUCTAN|\bHESITA|\bSTRUGGL|UNINTENDED|\bUNFUNDED|STILL (?:HAVE|HAS|WORKING)|KEEP WORKING|CONTINUE (?:TO )?WORK|MOVE(?:D|S)? (?:IT|THE BILL) (?:ALONG|FORWARD)")
FUND = re.compile(r"\bFISCAL|BUDGET AMENDMENT|IN THE BUDGET|TO FUND|FUNDING|GENERAL FUND|COST")
EASY = re.compile(r"NO KNOWN OPPOSITION|NO OPPOSITION|UNCONTESTED|IDENTICAL|SAME BILL|TECHNICAL|CLEAN ?UP|AGENCY BILL|UNANIMOUS")


def sides(r: dict) -> list:
    """How the room felt: people for and against by their own words, and how much was said after each call."""
    t = r["text"].upper().replace("&GT;", ">")
    marks = sorted(invites(t) + [(m.start(), "") for m in CALL_END.finditer(t)] + [(len(t), "")])
    words = {"for": 0, "against": 0, "either": 0, "": 0}
    people = {"for": 0, "against": 0, "either": 0, "": 0}
    for (a, side), (b, _) in zip(marks, marks[1:]):
        part = t[a:b]
        k = len(part.split())
        words[side] += k if k > 25 else 0          # a call nobody answers is followed at once by the next
        people[side] += len(WITNESS.findall(part))
    pro, con = len(SAYS_FOR.findall(t)), len(SAYS_AGAINST.findall(t))
    con = max(0, con - len(NOT_AGAINST.findall(t)))
    lg = np.log1p
    return [lg(pro), lg(con), con / (pro + con + 1.0), float(con > 0), lg(words["for"]), lg(words["against"]),
            words["against"] / (words["for"] + words["against"] + 50.0), lg(people["for"]), lg(people["against"]),
            lg(len(DOUBT.findall(t))), lg(len(FUND.findall(t))), float(bool(EASY.search(t))), lg(len(t.split()))]


def _xy(rows: list, y: str):
    ses = sorted({r["session"] for r in rows})
    b = np.array([[float(r[k]) if not k.startswith("cop") else np.log1p(r[k]) for k in BASE]
                  + [float(r["session"] == s) for s in ses[1:]]
                  + [r["runs_ch"] * r["opp_yes"], r["runs_other"] * r["opp_yes"], r["runs_other"] * r["second"],
                     float(r["yes"] == 1.0), r["house"] * r["second"]] for r in rows])
    return b, np.array([spoken(r) for r in rows]), np.array([r[y] for r in rows])


def predict(kind: str, tr: list, te: list, y: str):
    """P(outcome) for `te`. Every choice (strength, words kept) is made inside `tr` only."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    both = tr + te
    B, H, Y = _xy(both, y)
    n = len(tr)
    ytr = Y[:n]

    def lin(X):
        sc = StandardScaler().fit(X[:n])
        m = LogisticRegression(alpha=10.0, max_iter=3000).fit(sc.transform(X[:n]), ytr)
        return m.predict_proba(sc.transform(X[n:]))[:, 1]

    def blend(X):
        """The strongest simple model we have: half straight-line, half trees. The baseline gets the same one."""
        m = HistGradientBoostingClassifier(max_depth=3, max_iter=120, learning_rate=0.05, min_samples_leaf=25,
                                           l2_regularization=5.0, random_state=0).fit(X[:n], ytr)
        return (m.predict_proba(X[n:])[:, 1] + lin(X)) / 2

    def from_words(docs, min_df, chars=False):
        """The words as one number: their own model, scored out of fold inside `tr`, so it cannot leak."""
        g = np.array([hash_group(r) for r in tr]) % 5
        oof = np.zeros(n)

        def fit(ix_tr, ix_te):
            v = TfidfVectorizer(min_df=min_df, max_df=0.6, ngram_range=(1, 2), sublinear_tf=True, max_features=20000)
            A = v.fit_transform([docs[i] for i in ix_tr])
            m = LogisticRegression(alpha=1.0, max_iter=2000).fit(A, ytr[ix_tr])
            return m.decision_function(v.transform([docs[i] for i in ix_te]))
        for k in range(5):
            a, b = np.where(g != k)[0], np.where(g == k)[0]
            if len(b):
                oof[b] = fit(a, b)
        return np.concatenate([oof, fit(np.arange(n), np.arange(n, len(both)))])[:, None]
    clean = lambda k: [re.sub(r"\d+", " ", r[k]) for r in both]  # noqa: E731
    if kind == "base":
        return blend(B)
    if kind == "talk":
        return blend(np.hstack([B, H]))
    if kind.startswith("few"):
        # the finished baseline as one number (out of fold inside `tr`), then a handful of signals on top of it
        g = np.array([hash_group(r) for r in tr]) % 5
        oof = np.zeros(n)
        for k in range(5):
            a, b = [i for i in range(n) if g[i] != k], [i for i in range(n) if g[i] == k]
            if b:
                oof[b] = predict("base", [tr[i] for i in a], [tr[i] for i in b], y)
        p0 = np.clip(np.concatenate([oof, blend(B)]), 0.005, 0.995)
        S = np.array([sides(r) for r in both])
        cols = {"few": [3, 10], "few-against": [3], "few-money": [10], "few-most": [1, 2, 9, 10, 11, 12]}[kind]
        X = np.hstack([np.log(p0 / (1 - p0))[:, None], S[:, cols]])
        mu, sd = X[:n].mean(0), X[:n].std(0) + 1e-9
        sd[0], mu[0] = 1.0, 0.0
        m = LogisticRegression(alpha=3.0, max_iter=2000).fit((X[:n] - mu) / sd, ytr)
        return m.predict_proba((X[n:] - mu) / sd)[:, 1]
    if kind == "sides":
        return blend(np.hstack([B, np.array([sides(r) for r in both])]))
    if kind == "sides+words":
        return blend(np.hstack([B, np.array([sides(r) for r in both]), from_words(clean("text"), 8)]))
    if kind == "sides-line":
        return lin(np.hstack([B, np.array([sides(r) for r in both])]))
    if kind == "title":
        return blend(np.hstack([B, from_words(clean("title"), 3)]))
    if kind == "words":
        return blend(np.hstack([B, from_words(clean("text"), 8)]))
    if kind == "words+title":
        return blend(np.hstack([B, from_words(clean("title"), 3), from_words(clean("text"), 8)]))
    if kind == "all":
        return blend(np.hstack([B, H, from_words(clean("title"), 3), from_words(clean("text"), 8)]))
    raise SystemExit(f"no such try: {kind}")


def hash_group(r: dict) -> int:
    return int(hashlib.md5(f"g{r['session']}{r['bill']}".encode()).hexdigest(), 16)


def auc(p, y) -> float:
    o = np.argsort(p, kind="stable")
    rk = np.empty(len(p))
    rk[o] = np.arange(1, len(p) + 1)
    for v in np.unique(p):
        i = p == v
        if i.sum() > 1:
            rk[i] = rk[i].mean()
    a = y == 1
    return (rk[a].sum() - a.sum() * (a.sum() + 1) / 2) / (a.sum() * (~a).sum())


def losses(p, y):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def compare(rows, pb, pt, y, label):
    """One line: gain per row and its z, counted per BILL (a bill's hearings are not independent)."""
    Y = np.array([r[y] for r in rows])
    d = losses(pb, Y) - losses(pt, Y)
    g = collections.defaultdict(list)
    for r, x in zip(rows, d):
        g[(r["session"], r["bill"])].append(x)
    m = np.array([np.mean(v) for v in g.values()])
    z = m.mean() / (m.std(ddof=1) / np.sqrt(len(m)))
    print(f"    {label:12s} loss {losses(pt, Y).mean():.4f} (base {losses(pb, Y).mean():.4f})  AUC {auc(pt, Y):.3f} "
          f"(base {auc(pb, Y):.3f})  gain per bill {m.mean():+.4f}  z {z:+.1f}   [{len(m)} bills]")
    return z


KINDS = ["title", "talk", "words", "sides", "sides+words"]


TARGETS = {
    "own": ("passed_ch", "own chamber: goes on to pass it", lambda r: not r["second"]),
    "both": ("passed_both", "own chamber: goes on to pass both", lambda r: not r["second"]),
    "second": ("passed_both", "second chamber: gets through it", lambda r: r["second"]),
    "harder": ("harder", "a yes vote today, 10%+ no at the next vote", lambda r: r["next_no"] is not None and r["yes"] >= 0.95),
}


def one(job: tuple):
    """One fold (or the year-ahead split) of one try. Runs in its own process."""
    kind, tr, te, y = job
    return predict(kind, tr, te, y)


def test(path: str, only: str = "", kinds: str = "") -> None:
    from concurrent.futures import ProcessPoolExecutor
    with open(path, encoding="utf-8") as fh:
        rows = [r for r in json.load(fh) if not r["locked"]]
    for r in rows:
        r["harder"] = int((r["next_no"] or 0) >= 0.10)
    ks = kinds.split(",") if kinds else KINDS
    with ProcessPoolExecutor() as pool:
        for name, (y, label, keep) in TARGETS.items():
            if only and name not in only.split(","):
                continue
            sub = [r for r in rows if keep(r)]
            fold = np.array([hash_group(r) for r in sub]) // 7 % 5
            print(f"\n{label}: {len(sub)} rows, happened {np.mean([r[y] for r in sub]):.1%}", flush=True)
            jobs, back = [], []
            for k in ["base"] + ks:
                for f in range(5):
                    jobs.append((k, [r for r, q in zip(sub, fold) if q != f], [r for r, q in zip(sub, fold) if q == f], y))
                    back.append((k, f))
            old, new = [r for r in sub if r["session"] != "2026"], [r for r in sub if r["session"] == "2026"]
            ahead = len(old) > 300
            if ahead:
                jobs += [(k, old, new, y) for k in ["base"] + ks]
                back += [(k, "ahead") for k in ["base"] + ks]
            pred = {k: np.zeros(len(sub)) for k in ["base"] + ks}
            year = {}
            for (k, f), p in zip(back, pool.map(one, jobs)):
                if f == "ahead":
                    year[k] = p
                else:
                    pred[k][fold == f] = p
            for k in ks:
                compare(sub, pred["base"], pred[k], y, k)
            if ahead:
                print(f"   sessions before 2026 ({len(old)} rows) -> 2026 ({len(new)})")
                for k in ks:
                    compare(new, year["base"], year[k], y, k)


def final(path: str, target: str, kind: str) -> None:
    """The one look at the locked third: train on the unlocked bills, score the chosen try and the baseline on the locked."""
    if target not in TARGETS or kind == "base":
        raise SystemExit(f"target is one of {', '.join(TARGETS)}; the try cannot be the baseline itself")
    with open(path, encoding="utf-8") as fh:
        rows = json.load(fh)
    y, label, keep = TARGETS[target]
    for r in rows:
        r["harder"] = int((r["next_no"] or 0) >= 0.10)
    tr = [r for r in rows if keep(r) and not r["locked"]]
    te = [r for r in rows if keep(r) and r["locked"]]
    if not tr or not te:
        raise SystemExit(f"nothing to score: {len(tr)} unlocked rows, {len(te)} locked")
    pt = predict(kind, tr, te, y)
    print(f"LOCKED THIRD, one look. {label}: trained on {len(tr)} rows, scored on {len(te)}")
    compare(te, predict("base", tr, te, y), pt, y, kind)


if __name__ == "__main__":
    MODES = {"rows": build, "test": test, "locked": final}
    if len(sys.argv) < 2 or sys.argv[1] not in MODES:
        raise SystemExit(f"first word must be one of: {', '.join(MODES)}")
    MODES[sys.argv[1]](*sys.argv[2:])
