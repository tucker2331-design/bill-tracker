"""The Health reader never lets a known line hide a new one. Run: python3 test_health_read.py"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools", "verify_site"))
import health as H  # noqa: E402

LINE = {"where": "open problems", "name": "Alert · bill job", "status": "heads up", "detail": "2 rows disagree"}
KNOWN = [{"name": "Alert · bill job", "status": "heads up", "detail_starts": "2 rows disagree", "why": "source", "recheck_by": "2027-01-27"}]
v = H.judge([LINE], KNOWN, "2027-01-27")
assert (len(v["new"]), len(v["known"])) == (0, 1), "explained and in date"
assert len(H.judge([LINE], KNOWN, "2027-01-28")["new"]) == 1, "past its recheck date it is new again"
assert len(H.judge([{**LINE, "detail": "3 rows disagree"}], KNOWN, "2027-01-01")["new"]) == 1, "the same alert about something else is new"
for worse in ("12 rows disagree", "2 rows disagree5"):
    assert len(H.judge([{**LINE, "detail": worse}], KNOWN, "2027-01-01")["new"]) == 1, f"{worse} is new"
assert len(H.judge([{**LINE, "status": "critical"}], KNOWN, "2027-01-01")["new"]) == 1, "a worse state is new"
assert H.judge([], KNOWN, "2027-01-01")["gone"] == ["Alert · bill job"], "a line that cleared is reported"
assert {"VA", "PA", "CA"} <= set(H.sites()), "every site with a wrangler file is read"
with open(H.KNOWN, encoding="utf-8") as fh:
    listed = json.load(fh)["sites"]
assert set(listed) <= set(H.sites()), "a known line belongs to a site we read"
for k in (k for ks in listed.values() for k in ks):
    assert all(k[f] for f in ("name", "status", "why", "clears_when", "recheck_by")) and len(k["recheck_by"]) == 10, k
print("ok: health reader")
