import json
import os

import pytest

import requests

import ny_bill_tracker as ny


def _sample_bill(**overrides):
    bill = {
        "basePrintNo": "S1234",
        "session": 2025,
        "billType": {"chamber": "SENATE", "desc": "Senate", "resolution": False},
        "title": "Relates to clean water infrastructure",
        "signed": False,
        "status": {
            "statusType": "IN_ASSEMBLY_COMM",
            "statusDesc": "In Assembly Committee",
            "actionDate": "2025-06-01",
            "committeeName": "Environmental Conservation",
        },
        "sponsor": {"member": {"memberId": 42, "fullName": "Jane Q. Sponsor", "shortName": "SPONSOR"}},
        "summary": "Creates a program.",
        "actions": {
            "items": [
                {"date": "2025-01-10", "sequenceNo": 1, "chamber": "SENATE", "text": "INTRODUCED"},
                {"date": "2025-01-10", "sequenceNo": 2, "chamber": "SENATE", "text": "REFERRED TO FINANCE"},
                {"date": "2025-06-01", "sequenceNo": 1, "chamber": "ASSEMBLY", "text": "REFERRED TO ENVIRONMENTAL CONSERVATION"},
            ],
            "size": 3,
        },
        "pastCommittees": {
            "items": [
                {"chamber": "SENATE", "name": "Finance", "referenceDate": "2025-01-10T00:00"},
                {"chamber": "ASSEMBLY", "name": "Environmental Conservation", "referenceDate": "2025-06-01T00:00"},
            ],
            "size": 2,
        },
        "votes": {
            "items": [
                {
                    "voteType": "COMMITTEE",
                    "voteDate": "2025-05-01",
                    "committee": {"chamber": "SENATE", "name": "Finance"},
                    "memberVotes": {
                        "items": {
                            "AYE": {"items": [1, 2, 3], "size": 3},
                            "NAY": {"items": [4], "size": 1},
                        },
                        "size": 2,
                    },
                }
            ],
            "size": 1,
        },
        "committeeAgendas": {
            "items": [
                {
                    "agendaId": {"number": 12, "year": 2025},
                    "committeeId": {"chamber": "SENATE", "name": "Finance"},
                }
            ],
            "size": 1,
        },
    }
    bill.update(overrides)
    return bill


def test_bill_to_record_flattens_openleg_shape():
    record, counters = ny.bill_to_record(_sample_bill(), "2026-06-24T12:00:00Z")

    assert record["bill"] == "S1234"
    assert record["status_lis"] == "In Assembly Committee"
    assert record["outcome"] == "unknown_structural"
    assert record["patron"] == "Jane Q. Sponsor"
    assert record["chamber"] == "House"
    assert record["ny_origin_chamber"] == "Senate"
    assert record["ny_current_chamber"] == "Assembly"
    assert record["crossed_over"] is True
    assert record["last_committee"] == "Environmental Conservation"
    assert record["referral_count"] == 2
    assert record["last_action_date"] == "2025-06-01"
    assert [h["action"] for h in record["history"]] == [
        "INTRODUCED",
        "REFERRED TO FINANCE",
        "REFERRED TO ENVIRONMENTAL CONSERVATION",
    ]
    assert record["latest_vote"]["tally"] == "3-Y 1-N"
    assert counters["has_actions"] == 1
    assert counters["has_votes"] == 1
    assert counters["has_sponsor"] == 1
    assert counters["committee_agenda_refs"] == 1
    assert counters["outcome_source_unresolved_structural"] == 1


def test_outcome_prefers_structural_signed_boolean():
    record, counters = ny.bill_to_record(
        _sample_bill(signed=True, status={"statusType": "IN_SENATE_COMM", "statusDesc": "In Senate Committee"}),
        "2026-06-24T12:00:00Z",
    )

    assert record["outcome"] == "signed"
    assert counters["outcome_source_signed_boolean"] == 1


def test_assembly_origin_maps_to_product_house_with_ny_provenance():
    record, _ = ny.bill_to_record(
        _sample_bill(
            basePrintNo="A1234",
            billType={"chamber": "ASSEMBLY", "desc": "Assembly", "resolution": False},
            actions={
                "items": [
                    {"date": "2025-01-10", "sequenceNo": 1, "chamber": "ASSEMBLY", "text": "INTRODUCED"},
                ],
                "size": 1,
            },
            pastCommittees={
                "items": [{"chamber": "ASSEMBLY", "name": "Ways and Means", "referenceDate": "2025-01-10T00:00"}],
                "size": 1,
            },
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["chamber"] == "House"
    assert record["crossed_over"] is False
    assert record["ny_origin_chamber"] == "Assembly"
    assert record["ny_current_chamber"] == "Assembly"


def test_referral_count_distinguishes_same_named_committees_across_chambers():
    record, _ = ny.bill_to_record(
        _sample_bill(
            pastCommittees={
                "items": [
                    {"chamber": "SENATE", "name": "Rules", "referenceDate": "2025-01-10T00:00"},
                    {"chamber": "ASSEMBLY", "name": "Rules", "referenceDate": "2025-06-01T00:00"},
                ],
                "size": 2,
            },
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["referral_count"] == 2


def test_referral_count_preserves_unknown_raw_chamber_codes():
    record, counters = ny.bill_to_record(
        _sample_bill(
            pastCommittees={
                "items": [
                    {"chamber": "EXECUTIVE", "name": "Rules", "referenceDate": "2025-01-10T00:00"},
                    {"chamber": "JOINT", "name": "Rules", "referenceDate": "2025-06-01T00:00"},
                ],
                "size": 2,
            },
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["referral_count"] == 2
    assert counters["unknown_past_committee_chamber"] == 2


def test_outcome_uses_structural_veto_messages_without_status_text():
    record, counters = ny.bill_to_record(
        _sample_bill(
            vetoMessages={"items": [{"message": "source object present"}], "size": 1},
            status={"statusType": "IN_SENATE_COMM", "statusDesc": "In Senate Committee"},
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["outcome"] == "vetoed"
    assert counters["outcome_source_veto_messages"] == 1


def test_unknown_chambers_and_missing_session_are_counted_not_inferred():
    record, counters = ny.bill_to_record(
        _sample_bill(
            session=None,
            billType={"chamber": "EXECUTIVE", "desc": "Executive"},
            actions={
                "items": [
                    {"date": "2025-01-10", "sequenceNo": 1, "chamber": "EXECUTIVE", "text": "DELIVERED"},
                ],
                "size": 1,
            },
            pastCommittees={"items": [], "size": 0},
            committeeAgendas={
                "items": [
                    {
                        "agendaId": {"number": 12, "year": 2025},
                        "committeeId": {"chamber": "EXECUTIVE", "name": "Governor"},
                    }
                ],
                "size": 1,
            },
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["chamber"] == ""
    assert record["ny_origin_chamber"] == ""
    assert record["ny_current_chamber"] == ""
    assert record["ny_origin_chamber_raw"] == "EXECUTIVE"
    assert record["source_url"] == ""
    assert record["history"][0]["chamber"] == ""
    assert record["history"][0]["chamber_raw"] == "EXECUTIVE"
    assert counters["unknown_origin_chamber"] == 1
    assert counters["unknown_action_chamber"] == 1
    assert counters["unknown_agenda_chamber"] == 1
    assert counters["source_url_missing_session"] == 1


def test_chamber_normalization_uses_exact_codes_not_prefixes():
    record, counters = ny.bill_to_record(
        _sample_bill(
            billType={"chamber": "SENIOR", "desc": "Unexpected future code"},
            actions={
                "items": [
                    {"date": "2025-01-10", "sequenceNo": 1, "chamber": "ASSEMBLYMAN", "text": "CODE SAMPLE"},
                ],
                "size": 1,
            },
            pastCommittees={"items": [], "size": 0},
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["chamber"] == ""
    assert record["ny_origin_chamber"] == ""
    assert record["history"][0]["chamber"] == ""
    assert record["history"][0]["chamber_raw"] == "ASSEMBLYMAN"
    assert counters["unknown_origin_chamber"] == 1
    assert counters["unknown_action_chamber"] == 1


def test_missing_action_text_is_preserved_and_counted():
    record, counters = ny.bill_to_record(
        _sample_bill(
            actions={
                "items": [
                    {"date": "2025-01-10", "sequenceNo": 1, "chamber": "SENATE", "text": ""},
                ],
                "size": 1,
            },
            pastCommittees={"items": [], "size": 0},
        ),
        "2026-06-24T12:00:00Z",
    )

    assert record["history"][0]["action"] == ""
    assert record["history"][0]["action_missing"] is True
    assert record["last_action_date"] == "2025-01-10"
    assert counters["missing_action_text"] == 1


def test_build_ny_bill_records_counts_completeness():
    class FakeClient:
        def iter_bills(self, session_year, *, full, limit, max_pages):
            assert session_year == 2025
            assert full is False   # OpenLeg 2026-12: the listing may not ask for full bills (audit #165)
            yield _sample_bill()
            yield _sample_bill(basePrintNo="A9", sponsor={"member": None}, actions={"items": [], "size": 0})

    records, completeness = ny.build_ny_bill_records(FakeClient(), 2025, limit=1000)

    assert len(records) == 2
    assert completeness["records_written"] == 2
    assert completeness["bills_seen"] == 2
    assert completeness["patron_present"] == 1
    assert completeness["patron_missing"] == 1
    assert completeness["has_actions"] == 1
    assert completeness["has_actions_rate"] == 0.5
    assert completeness["unknown_structural_outcome"] == 2
    assert completeness["unknown_structural_outcome_rate"] == 1.0
    assert completeness["health"]["status"] == "WARN"
    assert completeness["health"]["findings"][0]["code"] == "UNKNOWN_STRUCTURAL_OUTCOME"
    assert "Assembly calendar/committee data" in completeness["calendar_scope_note"]


def test_health_status_uses_standard_info_token_when_clean():
    assert ny._health_status([]) == "INFO"


def test_sheet_readback_verifies_payload_and_completeness():
    class FakeWorksheet:
        def __init__(self, rows, completeness):
            self.rows = rows
            self.completeness = completeness

        def row_values(self, row):
            assert row == 1
            return self.rows[0] + ["", self.completeness]

        def get_values(self, range_name):
            if range_name == "A2:A3":
                return [[self.rows[1][0]], [self.rows[2][0]]]
            if range_name == "A4:R53":
                return []
            raise AssertionError(f"unexpected range {range_name}")

    class FakeClient:
        def iter_bills(self, session_year, *, full, limit, max_pages):
            yield _sample_bill(basePrintNo="S1")
            yield _sample_bill(basePrintNo="A2")

    records, completeness = ny.build_ny_bill_records(FakeClient(), 2025)
    rows = ny._sheet_rows(records)
    result = ny._verify_written_sheet(FakeWorksheet(rows, ny.json.dumps(completeness)), records, completeness)

    assert result["verified_rows"] == 3
    assert result["verified_bills"] == 2
    assert result["health_status"] == "WARN"


def test_sheet_readback_rejects_stale_tail_cells():
    class FakeWorksheet:
        def row_values(self, row):
            completeness = ny.json.dumps({
                "state": "NY",
                "source": "NY OpenLegislation",
                "session_year": 2025,
                "records_written": 1,
                "bills_seen": 1,
                "checked_at_utc": "2026-06-24T12:00:00Z",
                "health": {"status": "INFO"},
            })
            return list(ny.NY_SHEET_HEADER) + ["", completeness]

        def get_values(self, range_name):
            if range_name == "A2:A2":
                return [["S1"]]
            if range_name == "A3:R52":
                return [["OLD"]]
            raise AssertionError(f"unexpected range {range_name}")

    records = [{"bill": "S1"}]
    completeness = {
        "state": "NY",
        "source": "NY OpenLegislation",
        "session_year": 2025,
        "records_written": 1,
        "bills_seen": 1,
        "checked_at_utc": "2026-06-24T12:00:00Z",
        "health": {"status": "INFO"},
    }

    try:
        ny._verify_written_sheet(FakeWorksheet(), records, completeness)
    except RuntimeError as err:
        assert "stale cells" in str(err)
    else:
        raise AssertionError("Expected stale-tail read-back failure")


def test_sheet_readback_rejects_completeness_mismatch():
    class FakeWorksheet:
        def row_values(self, row):
            completeness = ny.json.dumps({
                "state": "NY",
                "source": "NY OpenLegislation",
                "session_year": 2025,
                "records_written": 2,
                "bills_seen": 1,
                "checked_at_utc": "2026-06-24T12:00:00Z",
                "health": {"status": "INFO"},
            })
            return list(ny.NY_SHEET_HEADER) + ["", completeness]

        def get_values(self, range_name):
            raise AssertionError("bill reads should not run after R1 mismatch")

    records = [{"bill": "S1"}]
    completeness = {
        "state": "NY",
        "source": "NY OpenLegislation",
        "session_year": 2025,
        "records_written": 1,
        "bills_seen": 1,
        "checked_at_utc": "2026-06-24T12:00:00Z",
        "health": {"status": "INFO"},
    }

    try:
        ny._verify_written_sheet(FakeWorksheet(), records, completeness)
    except RuntimeError as err:
        assert "records_written" in str(err)
    else:
        raise AssertionError("Expected R1 completeness read-back failure")


def test_sheet_readback_rejects_non_object_completeness_json():
    class FakeWorksheet:
        def row_values(self, row):
            return list(ny.NY_SHEET_HEADER) + ["", "[]"]

        def get_values(self, range_name):
            raise AssertionError("bill reads should not run after malformed R1 JSON")

    records = [{"bill": "S1"}]
    completeness = {
        "state": "NY",
        "source": "NY OpenLegislation",
        "session_year": 2025,
        "records_written": 1,
        "bills_seen": 1,
        "checked_at_utc": "2026-06-24T12:00:00Z",
        "health": {"status": "INFO"},
    }

    try:
        ny._verify_written_sheet(FakeWorksheet(), records, completeness)
    except RuntimeError as err:
        assert "not an object" in str(err)
    else:
        raise AssertionError("Expected non-object R1 completeness read-back failure")


def test_get_json_redacts_request_exception_details():
    client = ny.NYOpenLegClient(api_key="secret-key")

    class FakeSession:
        headers = {}

        def get(self, url, params, timeout):
            response = requests.Response()
            response.status_code = 503
            response.url = f"{url}?key={params['key']}"
            raise requests.HTTPError(f"503 Server Error for url: {response.url}", response=response)

    old_sleep = ny.time.sleep
    try:
        client.session = FakeSession()
        ny.time.sleep = lambda _seconds: None
        client.get_json("/bills/2025")
    except ny.NYOpenLegError as err:
        text = str(err)
        assert "secret-key" not in text
        assert "key=" not in text
        assert "HTTPError status=503" in text
    else:
        raise AssertionError("Expected NYOpenLegError")
    finally:
        ny.time.sleep = old_sleep


def test_iter_bills_rejects_empty_page_before_declared_end():
    client = ny.NYOpenLegClient(api_key="test")

    def fake_get_json(path, **params):
        assert params["offset"] == 1
        return {"success": True, "total": 10, "offsetEnd": 1, "result": {"items": [], "size": 0}}

    client.get_json = fake_get_json
    try:
        list(client.iter_bills(2025))
    except ny.NYOpenLegError as err:
        assert "empty page before the declared end" in str(err)
    else:
        raise AssertionError("Expected NYOpenLegError")


def test_iter_bills_requires_pagination_metadata():
    client = ny.NYOpenLegClient(api_key="test")

    def fake_get_json(path, **params):
        return {"success": True, "result": {"items": [{"basePrintNo": "S1"}], "size": 1}}

    client.get_json = fake_get_json
    try:
        list(client.iter_bills(2025))
    except ny.NYOpenLegError as err:
        assert "missing pagination metadata" in str(err)
    else:
        raise AssertionError("Expected NYOpenLegError")


def test_runtime_requirements_separate_fetch_and_write():
    keys = ["NY_OPENLEG_API_KEY", "NY_SPREADSHEET_ID", "GCP_CREDENTIALS"]
    old = {k: os.environ.get(k) for k in keys}
    try:
        for key in keys:
            os.environ.pop(key, None)

        dry = ny.runtime_requirements(write=False)
        assert [c["name"] for c in dry] == ["NY_OPENLEG_API_KEY"]
        assert dry[0]["status"] == "missing"

        write = ny.runtime_requirements(write=True)
        assert [c["name"] for c in write] == ["NY_OPENLEG_API_KEY", "NY_SPREADSHEET_ID", "GCP_CREDENTIALS"]
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_openleg_400_reports_openleg_reason_and_params_never_the_key(monkeypatch):
    """2026-12-02 → 12-14 every run died on 'HTTPError status=400' with no reason (audit #165). The error must
    carry OpenLeg's own message and the request's params, and must never carry the API key."""
    secret = "SECRET-KEY-123"

    class Resp:
        status_code = 400
        headers = {}
        text = ('{"success": false, "errorCode": 3, "message": "Invalid request for key=SECRET-KEY-123: '
                'limit must be <= 500", "errorData": null}')

        def raise_for_status(self):
            raise requests.HTTPError("400 Client Error", response=self)

    client = ny.NYOpenLegClient(api_key=secret)
    monkeypatch.setattr(client.session, "get", lambda *a, **k: Resp())
    monkeypatch.setattr(ny.time, "sleep", lambda s: None)
    try:
        list(client.iter_bills(2025, limit=1000))
        raise AssertionError("a 400 must raise")
    except ny.NYOpenLegError as err:
        msg = str(err)
    assert "status=400" in msg
    assert "limit must be <= 500" in msg            # OpenLeg's reason reaches the log
    assert "'offset': 1" in msg and "'limit': 1000" in msg
    assert secret not in msg and "<key>" in msg


def test_openleg_error_body_handles_non_json_and_unreadable():
    class Html:
        text = "<html>  Bad   Request </html>"

    class Broken:
        @property
        def text(self):
            raise ValueError("decode")

    assert ny._openleg_error_body(Html(), "k") == "<html> Bad Request </html>"
    assert ny._openleg_error_body(Broken(), "k") == "<unreadable: ValueError>"
    long = type("L", (), {"text": "x" * 1000})()
    assert ny._openleg_error_body(long, "k").endswith("…") and len(ny._openleg_error_body(long, "k")) == 301


def test_alert_posts_to_slack_without_importing_the_calendar_worker(monkeypatch):
    """The NY job installs only requirements-ny.txt; the alert used to import calendar_worker (pandas) and never
    reached Slack (open_anti_patterns #17)."""
    posted = []

    class Ok:
        def raise_for_status(self):
            return None

    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.example/x")
    monkeypatch.setattr(ny.requests, "post", lambda url, json, timeout: posted.append(json) or Ok())
    ny._alert("CRITICAL", "API_FAILURE", "probe")
    assert posted and posted[0]["text"].startswith("CRITICAL [NY_BILL_TRACKER/API_FAILURE] probe")


# --- Per-bill detail (OpenLeg 2026-12 contract: the listing returns summaries only; audit #165) ------------------
import datetime as _dt  # noqa: E402


def _summary(pn, **kw):
    s = {"basePrintNo": pn, "printNo": pn, "session": 2025, "title": f"t {pn}", "signed": False, "vetoed": False,
         "activeVersion": "", "status": {"statusType": "IN_SENATE_COMM", "actionDate": "2025-01-08"},
         "actions": {"items": [{"date": "2025-01-08", "chamber": "SENATE", "sequenceNo": 1, "text": "REFERRED"}],
                     "size": 1},
         "milestones": {"items": [], "size": 0}, "sponsor": {"member": {"fullName": "A B", "memberId": 1}}}
    s.update(kw)
    return s


class _DetailClient:
    def __init__(self, summaries, updated=(), fail=()):
        self.summaries, self.updated, self.fail = summaries, list(updated), set(fail)
        self.fetched, self.update_calls = [], []

    def iter_bills(self, session_year, *, full, limit, max_pages):
        assert full is False
        yield from self.summaries

    def get_bill(self, session_year, pn):
        if pn in self.fail:
            raise ny.NYOpenLegError(f"boom {pn}")
        self.fetched.append(pn)
        return {"basePrintNo": pn, "votes": {"items": [], "size": 0},
                "pastCommittees": {"items": [{"chamber": "SENATE", "name": "FINANCE"}], "size": 1},
                "committeeAgendas": {"items": [], "size": 0}, "vetoMessages": {"items": [], "size": 0},
                "approvalMessage": None}

    def updated_bills(self, session_year, since, until):
        self.update_calls.append((since, until))
        return list(self.updated)


def test_cold_fill_fetches_every_bill_then_hits_the_cache(tmp_path):
    cache = ny.NYDetailCache(str(tmp_path), 2025)
    c = _DetailClient([_summary("S1"), _summary("A2")])
    recs, comp = ny.build_ny_bill_records(c, 2025, cache=cache, pace_seconds=0)
    assert sorted(c.fetched) == ["A2", "S1"] and comp["detail_fetched"] == 2 and comp["detail_missing"] == 0
    assert c.update_calls == []                      # first run: nothing to ask the updates feed about yet
    assert recs[0]["last_committee"] or recs[1]["last_committee"]   # pastCommittees reached the record
    c2 = _DetailClient([_summary("S1"), _summary("A2")])
    _, comp2 = ny.build_ny_bill_records(c2, 2025, cache=ny.NYDetailCache(str(tmp_path), 2025), pace_seconds=0)
    assert c2.fetched == [] and comp2["detail_cache_hit"] == 2 and len(c2.update_calls) == 1


def test_updates_feed_and_fingerprint_both_trigger_a_refetch(tmp_path):
    ny.build_ny_bill_records(_DetailClient([_summary("S1"), _summary("A2"), _summary("S3")]), 2025,
                             cache=ny.NYDetailCache(str(tmp_path), 2025), pace_seconds=0)
    changed = _summary("A2", status={"statusType": "PASSED_SENATE", "actionDate": "2025-03-01"})
    c = _DetailClient([_summary("S1"), changed, _summary("S3")], updated=["S1", "Z999"])
    _, comp = ny.build_ny_bill_records(c, 2025, cache=ny.NYDetailCache(str(tmp_path), 2025), pace_seconds=0)
    assert sorted(c.fetched) == ["A2", "S1"]
    assert comp["detail_needed_updated"] == 1 and comp["detail_needed_fingerprint_only"] == 1
    assert comp["detail_cache_hit"] == 1


def test_budget_stop_leaves_bills_missing_and_without_stale_detail(tmp_path):
    ticks = iter([0, 0, 5, 5, 5, 5])
    c = _DetailClient([_summary("S1"), _summary("A2"), _summary("S3")])
    merged, st = ny.attach_details(c, 2025, list(c.iter_bills(2025, full=False, limit=1, max_pages=None)),
                                   ny.NYDetailCache(str(tmp_path), 2025), budget_seconds=1, pace_seconds=0,
                                   clock=lambda: next(ticks))
    assert st["detail_fetched"] == 1 and st["detail_missing"] == 2
    assert sum(1 for m in merged if "pastCommittees" in m) == 1
    # the two unfetched bills are not "fresh": with no cache entry they stay detail_missing on the next run too
    _, st2 = ny.attach_details(_DetailClient([]), 2025, [_summary("A2"), _summary("S3")],
                               ny.NYDetailCache(str(tmp_path), 2025), pace_seconds=0)
    assert st2["detail_needed_new"] == 2


def test_run_publishes_nothing_while_detail_is_missing_and_raises_on_a_stall(tmp_path, monkeypatch):
    monkeypatch.setattr(ny, "NY_CACHE_DIR", str(tmp_path))
    written = []
    monkeypatch.setattr(ny, "write_ny_bill_tracker", lambda r, c: written.append(1))
    monkeypatch.setattr(ny, "_alert", lambda *a: None)
    c = _DetailClient([_summary("S1"), _summary("A2")], fail=["A2"])
    monkeypatch.setattr(ny, "NYOpenLegClient", lambda api_key: c)
    monkeypatch.setenv("NY_DETAIL_PACE_SECONDS", "0")
    monkeypatch.setenv("NY_OPENLEG_SESSION_YEAR", "2025")
    _, comp = ny.run_ny_bill_tracker(write=True)
    assert comp["detail_missing"] == 1 and comp["detail_fetch_failed"] == 1 and written == []
    c.summaries = [_summary("S1"), _summary("A2")]
    try:                                             # S1 cached; A2 still fails → no progress → raise
        ny.run_ny_bill_tracker(write=True)
        raise AssertionError("a stall must raise")
    except ny.NYOpenLegError as err:
        assert "no progress" in str(err)
    assert written == []


def test_cache_refuses_odd_print_numbers_and_counts_corrupt_files(tmp_path):
    cache = ny.NYDetailCache(str(tmp_path), 2025)
    with pytest.raises(ny.NYOpenLegError):
        cache.put("../x", "fp", {})
    with open(cache._path("S1"), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert cache.get("S1") is None and cache.corrupt == 1


def test_updated_bills_fails_closed_on_an_unattributable_update():
    client = ny.NYOpenLegClient(api_key="k")
    client.get_json = lambda path, **p: {"total": 1, "offsetEnd": 1, "result": {"items": [{"id": {"x": 1}}]}}
    try:
        client.updated_bills(2025, _dt.datetime(2026, 12, 1), _dt.datetime(2026, 12, 2))
        raise AssertionError("must fail closed")
    except ny.NYOpenLegError as err:
        assert "no bill id" in str(err)


def test_compact_detail_keeps_the_tally_and_drops_the_roll_call():
    vote = {"voteDate": "2025-03-01", "voteType": "COMMITTEE", "committee": {"chamber": "SENATE", "name": "FINANCE"},
            "memberVotes": {"items": {"AYE": {"items": [{"fullName": f"m{i}"} for i in range(5)], "size": 5},
                                      "NAY": {"items": [{"fullName": "x"}], "size": 1}}}}
    full = {"votes": {"items": [vote], "size": 1}}
    compact = ny._compact_detail(full)
    assert ny._latest_vote(compact["votes"]) == ny._latest_vote(full["votes"])
    assert "fullName" not in json.dumps(compact)


class _WindowedClient(_DetailClient):
    """The updates feed lists each update once: a later call with an advanced window returns nothing new."""

    def updated_bills(self, session_year, since, until):
        self.update_calls.append((since, until))
        out, self.updated = list(self.updated), []
        return out


def test_a_large_update_batch_drains_across_budget_limited_runs(tmp_path):
    """Codex #284 P2: with the old single watermark, every run re-listed the same updates and refetched the same
    leading bills, so a batch larger than one budget never drained."""
    root = str(tmp_path)
    bills = [_summary("S1"), _summary("A2"), _summary("S3")]
    ny.attach_details(_DetailClient(bills), 2025, bills, ny.NYDetailCache(root, 2025), pace_seconds=0)  # cold fill
    c = _WindowedClient(bills, updated=["S1", "A2", "S3"])
    fetched = []
    for _run in range(3):                            # budget: one fetch per run
        ticks = iter([0, 0, 5, 5, 5, 5, 5])
        _, st = ny.attach_details(c, 2025, bills, ny.NYDetailCache(root, 2025), budget_seconds=1, pace_seconds=0,
                                  clock=lambda: next(ticks))
        fetched.append(list(c.fetched))
        c.fetched.clear()
    assert fetched == [["S1"], ["A2"], ["S3"]]       # each run continues where the last stopped
    assert st["detail_pending"] == 0 and st["detail_missing"] == 0


def test_a_capped_run_keeps_pending_bills_outside_its_pages(tmp_path):
    """Codex #284 P2: a capped run (max_pages) must not mark bills it never looked at as fresh."""
    root = str(tmp_path)
    full = [_summary("S1"), _summary("A2")]
    ny.attach_details(_DetailClient(full), 2025, full, ny.NYDetailCache(root, 2025), pace_seconds=0)
    capped = _WindowedClient([_summary("S1")], updated=["A2"])
    _, st = ny.attach_details(capped, 2025, [_summary("S1")], ny.NYDetailCache(root, 2025), pace_seconds=0,
                              complete_universe=False)
    assert st["detail_pending"] == 1 and capped.fetched == []
    nxt = _WindowedClient(full)                      # the next full run: A2 is still owed a fetch
    _, st2 = ny.attach_details(nxt, 2025, full, ny.NYDetailCache(root, 2025), pace_seconds=0)
    assert nxt.fetched == ["A2"] and st2["detail_needed_updated"] == 1 and st2["detail_pending"] == 0


def test_a_full_run_drops_pending_bills_that_left_the_universe(tmp_path):
    root = str(tmp_path)
    full = [_summary("S1")]
    ny.attach_details(_DetailClient(full), 2025, full, ny.NYDetailCache(root, 2025), pace_seconds=0)
    c = _WindowedClient(full, updated=["Z999"])
    _, st = ny.attach_details(c, 2025, full, ny.NYDetailCache(root, 2025), pace_seconds=0)
    assert st["detail_pending_dropped_outside_universe"] == 1 and st["detail_pending"] == 0


# --- publish breaker (publish_breaker.py): a smaller list inside the session never replaces the published one ---

class _BreakerSheet:
    def __init__(self):
        self.batches, self.cells, self.row_count, self.col_count, self.bills = [], {}, 60, 18, []

    def batch_update(self, updates):
        assert all(len(u["values"]) <= self.row_count for u in updates if u["range"].startswith("A1")), "exceeds grid limits"
        self.batches.append(updates)

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols

    def col_values(self, n):
        return ["Bill"] + self.bills

    def get_values(self, value_render_option=None):
        return [["Bill", "Title"]] + [[b, "as last read"] for b in self.bills]

    def update(self, values, range_name, value_input_option=None):
        self.cells[range_name] = values[0][0]


def _breaker_run(monkeypatch, prior, n_records=2):
    class FakeClient:
        def iter_bills(self, session_year, *, full, limit, max_pages):
            for i in range(n_records):
                yield _sample_bill(basePrintNo=f"S{i + 1}")

    alerts = []
    monkeypatch.setattr(ny, "_alert", lambda sev, cat, msg: alerts.append((sev, cat, msg)))
    monkeypatch.setattr(ny, "_verify_written_sheet", lambda *a, **k: {"verified": True})
    records, completeness = ny.build_ny_bill_records(FakeClient(), 2025)
    ws = _BreakerSheet()
    ws.bills = [f"S{i + 1}" for i in range((prior or {}).get("records_written", 0))]
    result = ny.publish_to_worksheet(ws, ny._sheet_rows(records), records, completeness, prior, len(records) + 50)
    return ws, result, completeness, alerts


def test_breaker_holds_a_shrink_inside_the_session(monkeypatch):
    prior = {"session_year": 2025, "records_written": 3, "checked_at_utc": "earlier"}
    ws, result, completeness, alerts = _breaker_run(monkeypatch, prior)
    assert ws.batches == []                                   # no row was touched
    stamped = ny.json.loads(ws.cells[ny.NY_COMPLETENESS_CELL])
    assert stamped["records_written"] == 3                    # R1 still describes the rows on screen
    assert stamped["publish_held"]["kind"] == "missing" and stamped["publish_held_runs"] == 1
    assert "held" in result and alerts[0][:2] == ("CRITICAL", "DATA_ANOMALY")


def test_breaker_publishes_a_list_that_did_not_shrink(monkeypatch):
    ws, result, completeness, alerts = _breaker_run(monkeypatch, {"session_year": 2025, "records_written": 2})
    assert len(ws.batches) == 1 and result == {"verified": True}
    assert completeness["publish_breaker"] == "ok" and alerts == []


def test_breaker_keeps_a_bill_the_source_stops_listing(monkeypatch):
    prior = {"session_year": 2025, "records_written": 3}
    for run in (1, 2):
        ws, result, _, alerts = _breaker_run(monkeypatch, prior)
        assert ws.batches == [], run
        prior = ny.json.loads(ws.cells[ny.NY_COMPLETENESS_CELL])
    for run in (3, 4, 5):
        ws, result, completeness, alerts = _breaker_run(monkeypatch, prior)
        assert [r[0] for r in ws.batches[0][0]["values"]][-1] == "S3"          # its last row is still written
        assert completeness["publish_held_runs"] == run and alerts[0][0] == "WARN"
        prior = dict(prior, publish_held=completeness["publish_held"])


def test_breaker_makes_room_for_every_kept_bill(monkeypatch):
    prior = {"session_year": 2025, "records_written": 100, "publish_held": {"kind": "missing", "session": "2025", "runs": 2}}
    ws, result, completeness, _ = _breaker_run(monkeypatch, prior)
    assert len(ws.batches[0][0]["values"]) == 101 and ws.row_count >= 101      # header, 2 fresh, 98 kept


def test_breaker_holds_a_session_read_backwards(monkeypatch):
    monkeypatch.setitem(ny.publish_breaker.session_gate.RULES, "NY", lambda code: ny._dt.date(2025, 1, 1))   # both have begun
    ws, result, completeness, alerts = _breaker_run(monkeypatch, {"session_year": 2027, "records_written": 1})
    assert ws.batches == [] and "backwards" in result["held"]


def test_breaker_leaves_a_session_that_cannot_have_begun(monkeypatch):
    ws, result, completeness, alerts = _breaker_run(monkeypatch, {"session_year": 2999, "records_written": 1})
    assert len(ws.batches) == 1 and "cannot have begun" in completeness["publish_breaker"]


def test_a_finished_session_that_cannot_be_saved_is_not_replaced(monkeypatch):
    def fails(*a):
        raise ny.session_copy.NotSaved("half the rows arrived")
    monkeypatch.setattr(_BreakerSheet, "spreadsheet", None, raising=False)
    monkeypatch.setattr(ny.session_copy, "save", fails)
    ws, result, completeness, alerts = _breaker_run(monkeypatch, {"session_year": 2023, "records_written": 900})
    assert ws.batches == [] and "2023 could not be saved first" in result["held"] and alerts[0][0] == "CRITICAL"


def test_breaker_publishes_a_first_run_and_a_new_session(monkeypatch):
    monkeypatch.setattr(_BreakerSheet, "spreadsheet", None, raising=False)
    monkeypatch.setattr(ny.session_copy, "save", lambda *a: ["saved"])   # what it copies is test_session_copy.py's job
    for prior in (None, {"session_year": 2023, "records_written": 900}):
        ws, result, completeness, alerts = _breaker_run(monkeypatch, prior)
        assert len(ws.batches) == 1, prior


class _Listing:
    """OpenLeg's bill listing, reduced to how many bills each session holds."""
    def __init__(self, totals):
        self.totals, self.asked = totals, []

    def get_json(self, path, **params):
        self.asked.append(path)
        return {"total": self.totals.get(int(path.rsplit("/", 1)[1]))}


def test_the_session_follows_the_source_and_the_calendar(monkeypatch):
    monkeypatch.delenv("NY_OPENLEG_SESSION_YEAR", raising=False)
    day = ny._dt.date
    full = {2025: 25557, 2027: 40}
    assert ny.current_session_year(_Listing(full), day(2026, 12, 31)) == 2025, "the 2025 session runs to the end of 2026"
    assert ny.current_session_year(_Listing(full), day(2027, 1, 6)) == 2027, "then the job moves by itself"
    assert ny.current_session_year(_Listing(full), day(2028, 6, 1)) == 2027, "an even year is the session's second"


def test_an_empty_new_session_keeps_the_last_one_and_says_so(monkeypatch, capsys):
    monkeypatch.delenv("NY_OPENLEG_SESSION_YEAR", raising=False)
    assert ny.current_session_year(_Listing({2025: 25557, 2027: 0}), ny._dt.date(2027, 1, 2)) == 2025
    assert "WARN [NY_BILL_TRACKER/TIMING_LAG]" in capsys.readouterr().out


def test_an_unreadable_listing_is_never_a_session(monkeypatch):
    monkeypatch.delenv("NY_OPENLEG_SESSION_YEAR", raising=False)
    with pytest.raises(ny.NYOpenLegError):
        ny.current_session_year(_Listing({}), ny._dt.date(2027, 1, 2))


def test_a_manual_run_can_still_name_an_older_session(monkeypatch):
    monkeypatch.setenv("NY_OPENLEG_SESSION_YEAR", "2023")
    listing = _Listing({})
    assert ny.current_session_year(listing) == 2023 and listing.asked == []
