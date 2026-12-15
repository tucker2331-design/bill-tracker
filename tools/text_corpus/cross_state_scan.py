#!/usr/bin/env python3
"""Cross-state scan for ONE bill: which states had a bill on the same subject, and how much of the TEXT is the same.

WHY (owner 2026-12-15, on the HB 1515 War Room draft): "swap the state comparisons of similar bills from diction to
percentages similar and make sure it's actually scanning all 50 states or clarify which ones it's cross referencing."
The draft showed placeholder states A–E labelled "near-identical / substantially similar" — words, not numbers, and
no statement of coverage. This tool produces the real rows, with the coverage stated as a count.

WHAT IT DOES (read-only, budgeted, manual dispatch only — .github/workflows/cross_state_scan.yml):
  1. Lists every Open States jurisdiction classified `state` (50 states + DC + PR). The denominator is that list, so
     "scanned N of N" is a fact the run proves, not a claim.
  2. Per jurisdiction, runs each search phrase through Open States' bill search (`q`, their full-text search),
     newest first, one page each. A state whose page was full says so ("more matched than were checked").
  3. For each candidate, fetches the newest version's text FROM THE STATE'S OWN SITE (the link Open States lists),
     never from Open States' API, so the API budget pays only for search.
  4. Scores it against the target bill: `% same text` = 100 − textdiff.difference_pct (word-sequence match, the
     sanctioned percentage under P26 — text is continuous, there is nothing to count). Also records shingle
     containment (how much of the target's 8-word phrases appear in the candidate) for the analyst, not the page.

TRUST CLASS: everything here is sourced-at-one-remove (`via Open States`) — see openstates.py. A search hit is a
CANDIDATE, not a finding: the % is the finding, and it is arithmetic on two texts.

BUDGET: ~2 requests per jurisdiction per phrase + a handful; RequestBudget (400/day, 1.2 s spacing) is the hard cap.
Bill-text fetches go to state sites at ≥1 s per host, a polite crawl, never in parallel.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
from urllib.parse import urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from normalize import containment, normalize, shingles  # noqa: E402
from openstates import OpenStates, OpenStatesError, redact  # noqa: E402
from textdiff import difference_pct  # noqa: E402

MAX_WORDS = 30000          # an omnibus is not "a similar bill"; comparing it would only say "mostly different"
TEXT_TIMEOUT_S = 40
HOST_SPACING_S = 1.0
UA = "bill-tracker-research/1.0 (read-only; one request per second per host)"

# Hosts we must NOT fetch bill text from, by standing owner rule. A row from one of these is kept (the state WAS
# searched; the bill exists) and scored "not fetched", with the rule named — never silently dropped, never estimated.
#   CA: bulk files only, never the interactive leginfo site.   PA: bulk feeds only, never per-bill pages.
#   VA: pre-2025 data never via LIS; the LIS API's text endpoint is personal/non-commercial (text_similarity.md).
#       The ONE approved VA text host is the keyless blob, 2025/2026 only (blob_text.py).
NO_FETCH_HOSTS = {
    "leginfo.legislature.ca.gov": "California: bulk files only (owner rule), text not fetched",
    "palegis.us": "Pennsylvania: bulk feeds only, never per-bill pages (owner rule), text not fetched",
    "www.palegis.us": "Pennsylvania: bulk feeds only, never per-bill pages (owner rule), text not fetched",
    "www.legis.state.pa.us": "Pennsylvania: bulk feeds only, never per-bill pages (owner rule), text not fetched",
    "lis.virginia.gov": "Virginia: LIS site/API not used for text (owner rule), text not fetched",
    "legacylis.virginia.gov": "Virginia: pre-2025 text not fetched (owner rule)",
}
VA_BLOB_HOST = "lis.blob.core.windows.net"
VA_BLOB_SESSIONS = ("2025", "2026")


def fetch_refusal(url, session):
    """Why we will not fetch this URL, or None if we may. Pure — unit-tested."""
    host = urlparse(url).netloc.lower()
    if host in NO_FETCH_HOSTS:
        return NO_FETCH_HOSTS[host]
    if host == VA_BLOB_HOST and not str(session or "").startswith(VA_BLOB_SESSIONS):
        return "Virginia: blob text approved for 2025/2026 only (owner rule), text not fetched"
    return None


def pick_version(bill: dict) -> dict | None:
    """The newest version's best link: prefer HTML/text over PDF (cleaner extraction). None if the bill lists none."""
    versions = bill.get("versions") or []
    if not versions:
        return None
    v = max(versions, key=lambda x: str(x.get("date") or ""))   # newest by date; list order is not a contract
    links = [lk for lk in (v.get("links") or []) if lk.get("url")]   # a link with no url is no link (Gemini #287)
    def rank(l):
        mt = (l.get("media_type") or "").lower()
        return 0 if "html" in mt else 1 if "text/plain" in mt else 2 if "pdf" in mt else 3
    links = sorted(links, key=rank)
    return {"note": v.get("note"), "date": v.get("date"), "url": links[0]["url"], "media_type": links[0].get("media_type")} if links else None


_last_hit: dict[str, float] = {}


def fetch_text(url, media_type, http):
    """Plain text of one bill version from the state's site. Returns (text, error) — exactly one is None."""
    host = urlparse(url).netloc
    wait = HOST_SPACING_S - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()
    try:
        r = http.get(url, timeout=TEXT_TIMEOUT_S, headers={"User-Agent": UA})
    except Exception as e:   # network failure on ONE candidate: recorded on that row, never fatal to the scan
        return None, f"fetch failed: {type(e).__name__}"
    if r.status_code >= 400:
        return None, f"HTTP {r.status_code}"
    ctype = (r.headers.get("content-type") or media_type or "").lower()
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages)
        except Exception as e:   # a malformed PDF is a per-row "no text", stated, never a crash of the scan
            return None, f"pdf unreadable: {type(e).__name__}"
    else:
        try:
            text = r.content.decode(r.encoding or "utf-8", "replace")
        except LookupError:   # a state server naming an encoding Python does not know (Gemini #287): bytes are
            text = r.content.decode("utf-8", "replace")   # still read, undecodable ones show as U+FFFD, never dropped
    return (text, None) if text.strip() else (None, "empty text")


def score(target_norm, target_sh, text):
    """% same text (100 − difference) and phrase containment, or a reason it cannot be scored."""
    norm = normalize(text, drop_boilerplate=False)
    words = len(norm.split())
    if not words:
        return {"same_pct": None, "reason": "no words after cleanup"}
    if words > MAX_WORDS:
        return {"same_pct": None, "reason": f"too long to compare ({words:,} words; an omnibus, not a match)", "words": words}
    diff = difference_pct(target_norm, norm, already_normalized=True)
    return {"same_pct": None if diff is None else round(100.0 - diff, 1),
            "phrases_shared_pct": round(100.0 * containment(target_sh, shingles(norm)), 1), "words": words}


def must_stop(err: str) -> bool:
    """A provider refusal ends the WHOLE scan, not just this search (Codex #287): a 429 means we were already too
    fast and their ToS treats pressing on as circumvention; a 401/403 means every later call fails the same way."""
    return any(code in err for code in ("429", "401 on", "403 on", "rejected"))


def coverage(listed: int, recs: list, n_queries: int) -> dict:
    """The denominator is what /jurisdictions LISTED, never what the loop reached (Codex #287): a scan stopped
    by the budget must read "12 of 52 searched", not "12 of 12"."""
    return {"jurisdictions_listed": listed, "reached": len(recs),
            "fully_searched": sum(1 for r in recs if r["searched"] == n_queries)}


def outcome(b):
    return {"latest_action": b.get("latest_action_description"), "latest_action_date": b.get("latest_action_date"),
            "passed_a_chamber_date": b.get("latest_passage_date")}


def search_pages(os_, jurisdiction_id, q, per_page, pages):
    """Yield (results, max_page) for up to `pages` result pages of one search, one request each, stopping at the
    last page. A GENERATOR so the caller records each page before the next request: a failure on page 2 must not
    discard page 1's already-paid-for hits (Codex #289)."""
    for pg in range(1, pages + 1):
        d = os_.get("/bills", jurisdiction=jurisdiction_id, q=q, sort="latest_action_desc",
                    per_page=per_page, page=pg, include=["versions"])
        max_page = (d.get("pagination") or {}).get("max_page", 1)
        yield d.get("results", []), max_page
        if pg >= max_page:
            return


_OCD_CODE = re.compile(r"/(?:state|district|territory):([a-z]{2})/")


def select_jurisdictions(juris: list, only: str) -> list:
    """`--only` by full name OR two-letter code ("Virginia" or "va", Gemini #289); empty `only` = all."""
    wanted = {w.strip().lower() for w in only.split(",") if w.strip()}
    if not wanted:
        return juris
    def keys(j):
        m = _OCD_CODE.search((j.get("id") or "").lower())
        return {(j.get("name") or "").lower()} | ({m.group(1)} if m else set())
    return [j for j in juris if keys(j) & wanted]


def positive_int(v: str) -> int:
    n = int(v)
    if n < 1:   # 0 pages would search nothing yet count every state "searched" (Codex #289)
        raise argparse.ArgumentTypeError(f"must be at least 1, got {n}")
    return n


def candidate_row(state, b, q, tnorm, tsh, http):
    """One search hit -> one output row: scored, or carrying the stated reason it could not be."""
    v = pick_version(b)
    row = {"state": state, "identifier": b.get("identifier"), "session": b.get("session"),
           "title": (b.get("title") or "")[:200], "openstates_url": b.get("openstates_url"), "query": q, **outcome(b)}
    refusal = fetch_refusal(v["url"], b.get("session")) if v else None
    if not v:
        row.update(same_pct=None, reason="no version text listed")
    elif refusal:
        row.update(version=v, same_pct=None, reason=refusal)
    else:
        text, err = fetch_text(v["url"], v["media_type"], http)
        row["version"] = v
        row.update(score(tnorm, tsh, text) if text else {"same_pct": None, "reason": err})
    return row


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", required=True, help="target bill's jurisdiction, e.g. va")
    ap.add_argument("--session", required=True)
    ap.add_argument("--bill", required=True, help="identifier, e.g. 'HB 1515'")
    ap.add_argument("--query", action="append", required=True, help="search phrase (repeatable)")
    ap.add_argument("--per-page", type=positive_int, default=20)
    ap.add_argument("--pages", type=positive_int, default=1, help="result pages per search (each page is one request)")
    ap.add_argument("--only", default="", help="comma-separated jurisdiction names to search (default: every state)")
    args = ap.parse_args(argv)

    import requests
    http = requests.Session()
    os_ = OpenStates()
    out = {"target": None, "jurisdictions": [], "rows": [], "queries": args.query, "errors": [], "listed": 0}
    try:
        try:
            tb = os_.bill(args.state, args.session, args.bill, include=("versions", "sources"))
        except OpenStatesError:
            j = os_.get(f"/jurisdictions/ocd-jurisdiction/country:us/state:{args.state}/government",
                        include=["legislative_sessions"])
            names = [x.get("identifier") for x in j.get("legislative_sessions", [])][-8:]
            raise OpenStatesError(f"{args.bill} not found in session {args.session!r}; recent sessions: {names}")
        tv = pick_version(tb)
        if not tv:
            raise OpenStatesError(f"{args.bill} lists no version text")
        refusal = fetch_refusal(tv["url"], args.session)
        if refusal:
            raise OpenStatesError(f"{args.bill} text: {refusal}")
        ttext, terr = fetch_text(tv["url"], tv["media_type"], http)
        if terr:
            raise OpenStatesError(f"{args.bill} text: {terr}")
        tnorm = normalize(ttext, drop_boilerplate=False)
        tsh = shingles(tnorm)
        out["target"] = {"id": tb.get("id"), "identifier": tb.get("identifier"), "title": tb.get("title"),
                         "version": tv, "words": len(tnorm.split())}
        print(f"[scan] target {tb.get('identifier')}: {len(tnorm.split()):,} words from {tv['url']}")

        juris = []
        page = 1
        while True:
            d = os_.get("/jurisdictions", classification="state", per_page=20, page=page)
            juris += d.get("results", [])
            if page >= (d.get("pagination") or {}).get("max_page", 1):
                break
            page += 1
        out["listed"] = len(juris)
        print(f"[scan] {len(juris)} jurisdictions classified 'state'")
        if args.only:
            juris = select_jurisdictions(juris, args.only)
            out["listed"] = len(juris)
            print(f"[scan] --only {args.only!r}: {len(juris)} jurisdiction(s) matched")
            if not juris:   # never a silent no-op that reads as "searched, nothing found"
                raise OpenStatesError(f"--only {args.only!r} matched no jurisdiction (use names or two-letter codes)")
        seen = set()
        for j in sorted(juris, key=lambda x: x.get("name", "")):
            rec = {"name": j.get("name"), "id": j.get("id"), "searched": 0, "hits": 0, "page_full": False, "error": None}
            for q in args.query:
                try:
                    for results, max_page in search_pages(os_, j["id"], q, args.per_page, args.pages):
                        rec["hits"] += len(results)
                        rec["page_full"] = rec["page_full"] or max_page > args.pages
                        for b in results:
                            b_id = b.get("id")
                            if b_id and (b_id in seen or b_id == tb.get("id")):   # a known duplicate / the target
                                continue
                            if b_id:
                                seen.add(b_id)   # an id-less hit is never deduped (None == None, Gemini #287)
                            out["rows"].append(candidate_row(j.get("name"), b, q, tnorm, tsh, http))
                except OpenStatesError as e:
                    rec["error"] = redact(str(e))
                    out["errors"].append(f"{j.get('name')}: {rec['error']}")
                    if must_stop(rec["error"]):
                        out["jurisdictions"].append(rec)
                        raise
                    continue
                rec["searched"] += 1
            out["jurisdictions"].append(rec)
            print(f"[scan] {rec['name']}: {rec['searched']} of {len(args.query)} searches, {rec['hits']} hits"
                  + (" (page full: more matched than were checked)" if rec["page_full"] else "")
                  + (f" — {rec['error']}" if rec["error"] else ""))
    except BaseException as e:   # BudgetExceeded is a BaseException: record it, still print what we have
        out["errors"].append(redact(f"{type(e).__name__}: {e}"))
        print(f"::error::[scan] stopped early: {redact(str(e))}")
    out["budget"] = os_.budget_snapshot()
    out["coverage"] = cov = coverage(out["listed"], out["jurisdictions"], len(args.query))
    ranked = sorted([r for r in out["rows"] if r.get("same_pct") is not None], key=lambda r: -r["same_pct"])
    print(f"\n[scan] coverage: {cov['fully_searched']} of {cov['jurisdictions_listed']} jurisdictions fully searched; "
          f"{len(out['rows'])} candidate bills; {len(ranked)} scored")
    for r in ranked[:40]:
        print(f"  {r['same_pct']:5.1f}% same · {r.get('phrases_shared_pct', 0):5.1f}% phrases · {r['state']} "
              f"{r['identifier']} ({r['session']}) — {r['title'][:80]} — {r.get('latest_action') or ''}")
    print("SCAN_JSON_BEGIN")
    print(json.dumps(out, default=str))
    print("SCAN_JSON_END")
    return 0 if not out["errors"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
