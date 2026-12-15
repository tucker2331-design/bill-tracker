"""Structural tests for the cross-state scan's pure parts: which link it reads, what it refuses, how it scores."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import argparse  # noqa: E402

import pytest  # noqa: E402
from cross_state_scan import (MAX_WORDS, candidate_row, coverage, fetch_refusal, must_stop,  # noqa: E402
                              pick_version, positive_int, score, search_pages, select_jurisdictions)
from normalize import normalize, shingles  # noqa: E402


def test_pick_version_takes_newest_by_date_not_list_order():
    b = {"versions": [
        {"note": "Enrolled", "date": "2025-03-01", "links": [{"url": "https://x/e.pdf", "media_type": "application/pdf"}]},
        {"note": "Introduced", "date": "2025-01-10", "links": [{"url": "https://x/i.html", "media_type": "text/html"}]},
    ]}
    v = pick_version(b)
    assert v is not None and v["note"] == "Enrolled"


def test_pick_version_prefers_html_over_pdf():
    b = {"versions": [{"note": "I", "date": "2025-01-01", "links": [
        {"url": "https://x/a.pdf", "media_type": "application/pdf"},
        {"url": "https://x/a.html", "media_type": "text/html"}]}]}
    v = pick_version(b)
    assert v is not None and v["url"] == "https://x/a.html"


def test_pick_version_none_when_no_text():
    assert pick_version({"versions": []}) is None
    assert pick_version({}) is None
    assert pick_version({"versions": [{"note": "I", "date": "2025", "links": []}]}) is None
    assert pick_version({"versions": [{"note": "I", "date": "2025", "links": [{"media_type": "text/html"}]}]}) is None


def test_owner_source_rules_are_refused():
    """CA bulk-only, PA bulk-only, LIS never for text, VA blob only for 2025/2026."""
    assert fetch_refusal("https://leginfo.legislature.ca.gov/faces/billTextClient.xhtml?bill_id=1", "20252026")
    assert fetch_refusal("https://www.palegis.us/legislation/bills/text/PDF/2025/0/HB1/PN1", "2025-2026")
    assert fetch_refusal("https://lis.virginia.gov/cgi-bin/legp604.exe?241+ful+HB1", "2024")
    assert fetch_refusal("https://lis.blob.core.windows.net/files/x.HTM", "2024")
    assert fetch_refusal("https://lis.blob.core.windows.net/files/x.HTM", "2026") is None
    assert fetch_refusal("https://www.legis.state.tx.us/tlodocs/89R/billtext/html/HB00001I.htm", "89R") is None


def test_score_identical_is_100_and_omnibus_is_refused():
    t = normalize("No locality shall grant final approval of any rezoning for a data center until July 1, 2028.",
                  drop_boilerplate=False)
    s = score(t, shingles(t), t)
    assert s["same_pct"] == 100.0 and s["phrases_shared_pct"] == 100.0
    big = "word " * (MAX_WORDS + 1)
    r = score(t, shingles(t), big)
    assert r["same_pct"] is None and "too long" in r["reason"]


def test_score_empty_is_absence_not_zero():
    t = normalize("data center moratorium", drop_boilerplate=False)
    r = score(t, shingles(t), "<p> </p>")
    assert r["same_pct"] is None


def test_coverage_denominator_is_what_was_listed_not_what_was_reached():
    """Codex #287: a scan stopped by the budget after 1 of 3 must not read as complete."""
    recs = [{"searched": 2}]
    c = coverage(3, recs, 2)
    assert c == {"jurisdictions_listed": 3, "reached": 1, "fully_searched": 1}


def test_provider_refusal_stops_the_whole_scan():
    assert must_stop("429 rate-limited on /bills — we are pacing at 1.2s")
    assert must_stop("401 on /bills: the key was rejected (key value NOT logged).")
    assert not must_stop("HTTP 500 on /bills")
    assert not must_stop("request to /bills failed: ReadTimeout")


class _FakeOS:
    def __init__(self, pages):
        self.pages, self.calls = pages, 0

    def get(self, path, **params):
        self.calls += 1
        return {"results": self.pages[params["page"] - 1], "pagination": {"max_page": len(self.pages)}}


def test_search_pages_stops_at_the_last_page_and_reports_more():
    fake = _FakeOS([[{"id": "a"}], [{"id": "b"}]])
    pages = list(search_pages(fake, "j", "q", 20, 5))
    assert [p[0][0]["id"] for p in pages] == ["a", "b"] and fake.calls == 2 and pages[-1][1] == 2
    fake = _FakeOS([[{"id": "a"}], [{"id": "b"}], [{"id": "c"}]])
    pages = list(search_pages(fake, "j", "q", 20, 1))
    assert len(pages) == 1 and fake.calls == 1 and pages[0][1] == 3   # the caller marks the page full


def test_a_failure_on_page_two_keeps_page_one():
    """Codex #289: the generator hands page 1 over before page 2 is requested."""
    class Boom(_FakeOS):
        def get(self, path, **params):
            if params["page"] == 2:
                raise RuntimeError("budget")
            return super().get(path, **params)
    got = []
    with pytest.raises(RuntimeError):
        for res, _ in search_pages(Boom([[{"id": "a"}], [{"id": "b"}]]), "j", "q", 20, 2):
            got += res
    assert [r["id"] for r in got] == ["a"]


def test_only_matches_names_and_codes_and_pages_must_be_positive():
    juris = [{"name": "Virginia", "id": "ocd-jurisdiction/country:us/state:va/government"},
             {"name": "District of Columbia", "id": "ocd-jurisdiction/country:us/district:dc/government"},
             {"name": "Ohio", "id": "ocd-jurisdiction/country:us/state:oh/government"}]
    assert [j["name"] for j in select_jurisdictions(juris, "va, District of Columbia")] == ["Virginia", "District of Columbia"]
    assert select_jurisdictions(juris, "") == juris
    assert select_jurisdictions(juris, "zz") == []
    assert positive_int("2") == 2
    with pytest.raises(argparse.ArgumentTypeError):
        positive_int("0")


def test_candidate_row_keeps_a_refused_hit_with_the_rule_named():
    b = {"id": "x", "identifier": "AB 12", "session": "20272028", "title": "Data centers: moratorium.",
         "versions": [{"note": "I", "date": "2026-12-01", "links": [
             {"url": "https://leginfo.legislature.ca.gov/faces/billTextClient.xhtml", "media_type": "text/html"}]}]}
    r = candidate_row("California", b, "q", "t", set(), http=None)   # http never touched: refused before fetching
    assert r["same_pct"] is None and "bulk files only" in r["reason"]
