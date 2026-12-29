#!/usr/bin/env python3
"""Pennsylvania intake — goldens on a REAL download, plus the polite-fetch rules.

INPUT: tools/historical_cache/pa/2025_0/ — the real files fetched 2026-10-31 from www.palegis.us (MANIFEST.json has
the URLs, sizes and SHA-256): the hourly Bill History export (5,269 documents), the House and Senate
committee-schedule RSS (7 meetings, none listing bills yet), and the data index page. No hand-made fixture.

GOLDEN (goldens/pa_bill_records_2025_0.json): a SHA-256 of every record + the completeness payload + every URL the
intake asked for, with spot records that can be checked by eye against the export's own <fullAction> lines.

INVARIANTS (independent of the golden, from the export itself):
  * records == the export's own totalDocuments; 0 unclassified verbs; 0 unreadable dates
  * signed == the number of "Act No." actions (200); every signed bill is at stage `law`
  * nothing is declared dead (a two-year session still open) and there is no crossover stage
  * governor-end verbs on two REAL closed sessions (2021_0, 2009_0): vetoed == the bills PA gave a "Veto No."
  * every bill that passed both floors is at concurrence or beyond
  * next meetings come only from the schedule's own Bills field (empty today -> no upcoming anywhere)

FETCH RULES (owner 2026-10-31): bulk feeds only (a /legislation/bills/ page is refused before any request), at most
once an hour per URL, one request at a time, an honest User-Agent with a contact address, and a 403 STOPS the intake
with no retry and no header change.

Re-capture ONLY for an intended output change:  python3 test_pa_intake.py --write
Run: python3 test_pa_intake.py
"""
import collections
import datetime
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import xml.etree.ElementTree as ET
import zipfile

from states import get_state
from states import pa_adapter as A
from states import pa_fetch as F

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "tools", "historical_cache", "pa", "2025_0")
GOLDEN = os.path.join(HERE, "goldens", "pa_bill_records_2025_0.json")
TODAY = datetime.date(2026, 10, 31)          # the day the sample was downloaded
NOW = "2026-10-31T23:36:00Z"
PA = get_state("PA")
FILES = {
    "https://www.palegis.us/data": "data_index.html",
    "https://www.palegis.us/data/file?documentType=BillHistoryData&session=2025_0":
        "PA-Bill-History-2025-RegularSession-202610311932.zip",
    "https://www.palegis.us/house/rss/committee/schedule": "house_committee_schedule.xml",
    "https://www.palegis.us/senate/rss/committee/schedule": "senate_committee_schedule.xml",
    # committee rosters (fetched 2026-11-01, MANIFEST.json later_fetches) — read by states/pa_roster.py
    "https://www.palegis.us/house/rss/committee/assignments": "house_committee_assignments.xml",
    "https://www.palegis.us/senate/rss/committee/assignments": "senate_committee_assignments.xml",
    "https://www.palegis.us/house/rss/session/members": "house_session_members.xml",
    "https://www.palegis.us/senate/rss/session/members": "senate_session_members.xml",
}
FAILS = 0


def check(name, ok, detail=""):
    global FAILS
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    FAILS += 0 if ok else 1


class SampleFetcher:
    """Serves the committed real files by URL; records what was asked for. No network."""
    def __init__(self):
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        with open(os.path.join(CACHE, FILES[url]), "rb") as f:
            return f.read()


def run():
    fx = SampleFetcher()
    records, comp = A.run_intake(fx, None, TODAY, NOW)
    return {"records": records, "completeness": comp, "asked": fx.asked}


def summary(out):
    recs = out["records"]
    by = {r["bill"]: r for r in recs}
    blob = json.dumps(out, sort_keys=True, ensure_ascii=False).encode()

    def spot(b):
        r = dict(by[b])
        r["history"] = r["history"][-3:]
        r["copatrons"] = len(r["copatrons"])
        return r
    return {
        "sha256": hashlib.sha256(blob).hexdigest(),
        "records": len(recs),
        "asked": out["asked"],
        "completeness": out["completeness"],
        "outcomes": dict(sorted(collections.Counter(r["outcome"] for r in recs).items())),
        "stages": dict(sorted(collections.Counter(r["stage"] for r in recs).items())),
        "spot": {b: spot(b) for b in ("HB17", "HB1099", "HB257", "HR1", "SB160")},
    }


def export_root():
    with zipfile.ZipFile(os.path.join(CACHE, FILES["https://www.palegis.us/data/file?documentType=BillHistoryData&session=2025_0"])) as z:
        return ET.fromstring(z.read(z.namelist()[0]))


def fetch_rules():
    tmp = tempfile.mkdtemp()
    try:
        t = [1000.0]
        calls = []

        class Resp(io.BytesIO):
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def opener(req, timeout):
            calls.append((req.full_url, req.get_header("User-agent")))
            return Resp(b"<rss/>")
        f = F.PoliteFetcher(tmp, opener=opener, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
        url = "https://www.palegis.us/house/rss/committee/schedule"
        f.get(url)
        check("honest User-Agent naming the repo as contact, sent as-is",
              calls[0][1] == F.USER_AGENT and "github.com/tucker2331-design/bill-tracker" in F.USER_AGENT
              and "Mozilla" not in F.USER_AGENT and "@" not in F.USER_AGENT)
        t[0] += 3599
        f.get(url)
        check("same URL inside the hour -> served from cache, no request", len(calls) == 1)
        t[0] += 2
        f.get(url)
        check("after the hour -> one new request", len(calls) == 2)
        for bad in ("https://www.palegis.us/legislation/bills/2025/hb17",
                    "https://www.palegis.us/legislation/bills/text/PDF/2025/0/HB0017/PN0002",
                    "https://example.org/data"):
            try:
                f.get(bad)
                check(f"refuses non-feed {bad}", False, "it fetched")
            except F.NotABulkFeed:
                check(f"refuses non-feed {bad} before any request", len(calls) == 2)
        f2 = F.PoliteFetcher(tmp + "/b", opener=opener, clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
        before = t[0]
        f2.get("https://www.palegis.us/senate/rss/committee/schedule")
        f2.get("https://www.palegis.us/data")
        check("consecutive requests are spaced", t[0] - before >= f2.spacing)

        refusals = []

        def refusing(req, timeout):
            refusals.append(req.get_header("User-agent"))
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
        f3 = F.PoliteFetcher(tmp + "/c", opener=refusing, clock=lambda: t[0], sleep=lambda s: None)
        try:
            f3.get("https://www.palegis.us/data")
            check("403 stops the intake", False, "no exception")
        except F.FeedRefused:
            check("403 stops the intake (FeedRefused)", True)
        check("403: exactly one request, no retry, header unchanged", refusals == [F.USER_AGENT])

        # a timeout is tried again after 60 s and 240 s; the third raises; an HTTP 500 is never retried
        import socket
        calls, slept = [], []

        class _Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"ok"

        def flaky(req, timeout):
            calls.append(1)
            if len(calls) == 1:
                raise urllib.error.URLError(socket.timeout("timed out"))
            return _Resp()
        f4 = F.PoliteFetcher(tmp + "/d", opener=flaky, clock=lambda: t[0], sleep=slept.append)
        check("timeout: retried once and served", f4.get("https://www.palegis.us/data") == b"ok"
              and len(calls) == 2 and f4.retries_made == 1 and f4.requests_made == 2 and 60 in slept)

        def dead(req, timeout):
            calls.append(1)
            raise TimeoutError("timed out")
        calls.clear()
        f5 = F.PoliteFetcher(tmp + "/e", opener=dead, clock=lambda: t[0], sleep=lambda s: None)
        try:
            f5.get("https://www.palegis.us/data")
            check("three timeouts raise", False, "no exception")
        except TimeoutError:
            check("three timeouts raise after exactly three requests", len(calls) == 3 and f5.retries_made == 2)
        calls.clear()
        for u in ("https://www.palegis.us/house/rss/session/members", "https://www.palegis.us/senate/rss/session/members"):
            try:
                f5.get(u)
                check("a dead host never answers", False)
            except TimeoutError as e:
                check("a dead host still raises", str(e) == "timed out")
        check("a run never retries more than MAX_RETRIES times in all (1 left, then 0)",
              f5.retries_made == F.MAX_RETRIES and len(calls) == 3)

        def slow_minute(req, timeout):   # 2026-12-26 03:08 UTC: dead for the first two tries, back for the third
            calls.append(1)
            if len(calls) < 3:
                raise urllib.error.URLError(TimeoutError("timed out"))
            return _Resp()
        calls.clear()
        slept.clear()
        f8 = F.PoliteFetcher(tmp + "/slow", opener=slow_minute, clock=lambda: t[0], sleep=slept.append)
        check("a host dead for a minute is served on the third try, after 60 s and 240 s",
              f8.get("https://www.palegis.us/data") == b"ok" and [x for x in slept if x >= 60] == [60, 240])

        def five_hundred(req, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(req.full_url, 500, "Server Error", {}, None)
        calls.clear()
        f6 = F.PoliteFetcher(tmp + "/f", opener=five_hundred, clock=lambda: t[0], sleep=lambda s: None)
        got = []
        try:
            f6.get("https://www.palegis.us/data")
        except urllib.error.HTTPError as e:
            got.append(e.code)
        check("HTTP 500: raised, one request, not retried", got == [500] and len(calls) == 1 and f6.retries_made == 0)

        def refused_dns(req, timeout):
            calls.append(1)
            raise urllib.error.URLError("Name or service not known")
        calls.clear()
        f7 = F.PoliteFetcher(tmp + "/g", opener=refused_dns, clock=lambda: t[0], sleep=lambda s: None)
        got = []
        try:
            f7.get("https://www.palegis.us/data")
        except urllib.error.URLError as e:
            got.append(str(e.reason))
        check("a non-timeout network error raises and is not retried",
              got == ["Name or service not known"] and len(calls) == 1 and f7.retries_made == 0)

        class _Cut:
            def __init__(self, n): self.n = n
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self):
                if self.n == 1:
                    raise http.client.IncompleteRead(b"partial", 100)
                return b"whole"
        cut = []
        def cut_once(req, timeout):
            cut.append(1)
            return _Cut(len(cut))
        f8 = F.PoliteFetcher(tmp + "/h", opener=cut_once, clock=lambda: t[0], sleep=lambda s: None)
        body = f8.get("https://www.palegis.us/data")
        check("a body cut off mid-transfer is retried once and served (Gemini, #327)",
              body == b"whole" and len(cut) == 2 and f8.retries_made == 1)

        def garbled(req, timeout):
            calls.append(1)
            raise http.client.BadStatusLine("garbage")
        calls.clear()
        f9 = F.PoliteFetcher(tmp + "/i", opener=garbled, clock=lambda: t[0], sleep=lambda s: None)
        got = []
        try:
            f9.get("https://www.palegis.us/data")
        except http.client.HTTPException as e:
            got.append(type(e).__name__)
        check("a garbled answer raises and is not retried", got == ["BadStatusLine"] and len(calls) == 1)
    finally:
        shutil.rmtree(tmp)


def main():
    out = run()
    s = summary(out)
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(GOLDEN), exist_ok=True)
        with open(GOLDEN, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=1, sort_keys=True, ensure_ascii=False)
            f.write("\n")
        print(f"wrote {GOLDEN}: {s['sha256']} ({s['records']} records)")
        return 0

    recs, comp = out["records"], out["completeness"]
    root = export_root()
    acts = [a.findtext("verb") for a in root.iter("action")]
    check("session discovered from the data page = 2025_0", comp["session_code"] == "2025_0")
    check("only bulk feeds requested, each once (the intake's four; rosters are pa_roster's)",
          out["asked"] == [u for u in FILES if "assignments" not in u and "members" not in u])
    check("records == the export's own totalDocuments", len(recs) == int(root.get("totalDocuments")) == 5269)
    check("0 unclassified verbs, 0 unreadable dates", comp["verbs_unclassified"] == 0 and comp["action_dates_unreadable"] == 0)
    check("PA's own 'Undefined Action' rows counted (22)", comp["undefined_actions"] == acts.count("Undefined Action") == 22)
    signed = [r for r in recs if r["outcome"] == "signed"]
    check("signed == 'Act No.' actions (200)", len(signed) == acts.count("Act No.") == 200)
    check("every signed bill is at stage law", all(r["stage"] == "law" for r in signed))
    check("nothing declared dead or carried over (open two-year session)",
          not any(r["outcome"] in ("dead", "carried_over") for r in recs))
    check("no crossover stage exists for PA", not PA.has_crossover and all(r["stage"] in A.STAGE_RANK for r in recs))
    both = [r for r in recs if r["floor_house"] == r["floor_senate"] == "passed" and r["bill"][1] == "B"]
    check("passed both floors -> concurrence or beyond",
          all(A.STAGE_RANK[r["stage"]] >= A.STAGE_RANK["concurrence"] for r in both), f"{len(both)} bills")
    check("schedule read: 7 meetings, none listing bills yet",
          comp["schedule_meetings"] == 7 and comp["schedule_meetings_with_bills"] == 0)
    check("no upcoming meeting invented", not any(r["upcoming"] for r in recs))
    by = {r["bill"]: r for r in recs}
    check("SB49: a reconsidered defeat no longer stands (Codex #254)",
          by["SB49"]["floor_senate"] == "" and by["SB49"]["outcome"] == "in_progress")
    check("SR1: adopted, reconsidered, adopted again -> adopted", by["SR1"]["outcome"] == "adopted")
    concurrent = [by[A.bill_key(b.findtext("body"), b.findtext("type"), b.findtext("number"))]
                  for b in root.iter("bill") if b.findtext("subType") == "C"]
    check("HR25 (concurrent, House only) is NOT final", by["HR25"]["outcome"] == "in_progress" and len(concurrent) == 12)
    check("a concurrent resolution is adopted only with both chambers",
          all(r["floor_house"] == r["floor_senate"] == "passed" for r in concurrent if r["outcome"] == "adopted"))
    big = max(root.iter("bill"), key=lambda b: len(list(b.iter("sponsor"))))
    nums = [int(s.get("sequenceNumber")) for s in big.iter("sponsor")]
    rb = by[A.bill_key(big.findtext("body"), big.findtext("type"), big.findtext("number"))]
    want = [s.text.strip() for s in sorted(big.iter("sponsor"), key=lambda s: int(s.get("sequenceNumber")))]
    check(f"co-sponsors in NUMERIC order past 99 ({rb['bill']}, {max(nums)} sponsors)",
          max(nums) > 99 and [rb["patron"]] + [c["name"] for c in rb["copatrons"]] == want)
    check("history keeps every action", sum(len(r["history"]) for r in recs) == comp["actions_total"] == 19915)
    notes = [h for r in recs for h in r["history"] if h.get("filed_later")]
    check("journal page notes, and only those, are marked as filed later",
          len(notes) == comp["actions_filed_later"] == sum(acts.count(v) for v in A.FILED_LATER_VERBS) > 1000
          and all(h["action"].startswith("(Remarks see") for h in notes))
    shown = [r["title"] for r in recs] + [x["label"] for r in recs for x in r["links"]]
    check("no title or document name shows a web code", not [t for t in shown if re.search(r"&#?\w+;", t)],
          str([t for t in shown if re.search(r"&#?\w+;", t)][:3]))
    check("contract keys match VA's record + stage + pipeline + links", set(recs[0]) == {
        "bill", "title", "status_lis", "stage", "outcome", "outcome_origin", "patron", "patron_id", "chamber",
        "crossed_over", "floor_house", "floor_senate", "last_committee", "referral_count", "latest_vote", "upcoming",
        "last_action_date", "history", "data_as_of_utc", "source", "legislation_class", "copatrons", "pipeline",
        "links"})
    # The bill's own documents (owner 2026-11-19, PA at Virginia's baseline): from structural attributes only
    hb17 = {r["bill"]: r for r in recs}["HB17"]["links"]
    check("HB17 links: current text, the sponsor's memo (its own title), both fiscal notes — the export's own URLs",
          [x["kind"] for x in hb17] == ["text", "memo", "document", "document"]
          and hb17[0]["url"] == "https://www.palegis.us/legislation/bills/text/PDF/2025/0/HB0017/PN0002"
          and hb17[1]["label"] == "Sponsor's memo: Mandating Cursive Handwriting (Formerly HB1934)"
          and [x["label"] for x in hb17[2:]] == ["House Fiscal Note", "Senate Fiscal Note"], str(hb17))
    check("links: 5,267 of 5,269 bills have their text, 4,959 a memo, none refused (palegis.us + the IFO only)",
          (comp["bills_with_text_link"], comp["bills_with_memo_link"], comp["links_rejected"]) == (5267, 4959, 0),
          str({k: comp[k] for k in ("bills_with_text_link", "bills_with_memo_link", "links_rejected")}))
    check("every link is https on the source's own hosts (never a guessed or foreign URL)",
          all(A._PA_DOC_URL.match(x["url"]) for r in recs for x in r["links"]))
    check("a document listed twice is written once and counted (5 on 2025_0: SB160 ×2, HB1189, SB377, SB997)",
          all(len({x["url"] for x in r["links"]}) == len(r["links"]) for r in recs)
          and comp["links_duplicates_dropped"] == 5, str(comp.get("links_duplicates_dropped")))

    # Governor-end verbs (mapped 2026-12-15 from PA's own earlier exports; none occur in the 2025_0 sample, so the
    # golden above is untouched). On REAL closed sessions: "vetoed" == the bills PA gave a "Veto No.", minus any
    # whose veto was overridden into an Act (2009 HB101: vetoed, overridden in both chambers, Act No. -> signed).
    for sess, n_veto in (("2021_0", 15), ("2009_0", 5)):
        path = next(os.path.join(HERE, "tools", "historical_cache", "pa", sess, f)
                    for f in os.listdir(os.path.join(HERE, "tools", "historical_cache", "pa", sess)) if f.endswith(".zip"))
        with open(path, "rb") as fh:
            old = A.read_export(fh.read())
        orecs, _ = A.build_records(old, [], TODAY, NOW)
        vetoed = {r["bill"] for r in orecs if r["outcome"] == "vetoed"}
        verbs_by = {A.bill_key(*((b.findtext(k) or "").strip() for k in ("body", "type", "number"))):
                    [(a.findtext("verb") or "").strip() for a in b.iter("action")] for b in old.iter("bill")}
        want_v = {k for k, vs in verbs_by.items() if "Veto No." in vs and "Act No." not in vs}
        check(f"{sess}: vetoed == PA's own 'Veto No.' bills without an Act ({n_veto}), all at stage governor",
              vetoed == want_v and len(vetoed) == n_veto
              and all(r["stage"] == "governor" for r in orecs if r["outcome"] == "vetoed"), f"{len(vetoed)} vs {len(want_v)}")
        if sess == "2009_0":
            hb101 = next(r for r in orecs if r["bill"] == "HB101")
            check("2009 HB101: a veto overridden into an Act reads signed, at law",
                  hb101["outcome"] == "signed" and hb101["stage"] == "law")

    with open(GOLDEN, encoding="utf-8") as f:
        want = json.load(f)
    for k in ("records", "asked", "completeness", "outcomes", "stages", "spot", "sha256"):
        ok = json.dumps(s[k], sort_keys=True) == json.dumps(want[k], sort_keys=True)
        check(f"golden: {k} matches {os.path.relpath(GOLDEN, HERE)}", ok)

    fetch_rules()
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
