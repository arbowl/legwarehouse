"""
Tests for ComplianceAdapter.

Uses inline JSON fixtures so these pass before the real
data/gc194/compliance/ artifacts exist.

CommitteesJsonAdapter must run first to define the committee dimension.
"""

import json

import pytest

from legwarehouse.adapters.gc194.committees import CommitteesJsonAdapter
from legwarehouse.adapters.gc194.compliance import BillRecord, ComplianceAdapter
from legwarehouse.ingest import ingest

_COMMITTEES = {
    "session": 194,
    "fetched_at": "2025-01-01T00:00:00+00:00",
    "committees": [
        {
            "id": "J10",
            "name": "Joint Committee on Education",
            "chamber": "Joint",
            "url": "https://malegislature.gov/Committees/Detail/J10",
        },
        {
            "id": "H33",
            "name": "House Committee on Rules",
            "chamber": "House",
            "url": "https://malegislature.gov/Committees/Detail/H33",
        },
    ],
}

_BILLS_J10 = [
    {
        "bill_id": "H100",
        "bill_title": "An Act relative to education funding",
        "bill_url": "https://malegislature.gov/Bills/194/H100",
        "hearing_date": "2025-05-13",
        "deadline_60": "2025-07-12",
        "effective_deadline": "2025-07-12",
        "extension_order_url": None,
        "extension_date": None,
        "reported_out": True,
        "reported_out_date": "2025-07-14",
        "summary_present": True,
        "summary_url": "https://example.com/summary",
        "votes_present": True,
        "votes_url": "https://example.com/votes",
        "state": "Non-Compliant",
        "reason": "Reported out late",
        "notice_status": "In range",
        "notice_gap_days": 8,
        "announcement_date": "2025-05-05",
        "scheduled_hearing_date": "2025-05-13",
    },
    {
        "bill_id": "H200",
        "bill_title": "An Act establishing a commission on curriculum",
        "bill_url": "https://malegislature.gov/Bills/194/H200",
        "hearing_date": "None",
        "deadline_60": "None",
        "effective_deadline": "None",
        "extension_order_url": None,
        "extension_date": None,
        "reported_out": False,
        "reported_out_date": None,
        "summary_present": False,
        "summary_url": None,
        "votes_present": False,
        "votes_url": None,
        "state": "Unknown",
        "reason": "No hearing scheduled",
        "notice_status": "Missing",
        "notice_gap_days": None,
        "announcement_date": None,
        "scheduled_hearing_date": None,
    },
]

_BILLS_H33 = [
    {
        "bill_id": "H300",
        "bill_title": "An Act relative to rules of the house",
        "bill_url": "https://malegislature.gov/Bills/194/H300",
        "hearing_date": "None",
        "deadline_60": "None",
        "effective_deadline": "None",
        "extension_order_url": None,
        "extension_date": None,
        "reported_out": False,
        "reported_out_date": None,
        "summary_present": True,
        "summary_url": "https://example.com/h300-summary",
        "votes_present": False,
        "votes_url": None,
        "state": "Unknown",
        "reason": "No hearing scheduled",
        "notice_status": "Missing",
        "notice_gap_days": None,
        "announcement_date": None,
        "scheduled_hearing_date": None,
    },
]

_N_BILLS = len(_BILLS_J10) + len(_BILLS_H33)


@pytest.fixture
def compliance_dir(tmp_path):
    (tmp_path / "committees.json").write_text(
        json.dumps(_COMMITTEES), encoding="utf-8"
    )
    comp = tmp_path / "compliance"
    comp.mkdir()
    (comp / "basic_J10.json").write_text(
        json.dumps({"session": "194", "bills": _BILLS_J10, "diff_reports": {}}),
        encoding="utf-8",
    )
    (comp / "basic_H33.json").write_text(
        json.dumps({"session": "194", "bills": _BILLS_H33, "diff_reports": {}}),
        encoding="utf-8",
    )
    return comp


@pytest.fixture
def committees_json(tmp_path):
    return tmp_path / "committees.json"


@pytest.fixture
def report(seeded_conn, committees_json, compliance_dir):
    ingest(seeded_conn, CommitteesJsonAdapter(), committees_json)
    return ingest(seeded_conn, ComplianceAdapter(), compliance_dir)


class TestBillRecord:
    def test_valid_record(self):
        r = BillRecord.model_validate(_BILLS_J10[0])
        assert r.bill_id == "H100"
        assert r.bill_title == "An Act relative to education funding"
        assert r.bill_url == "https://malegislature.gov/Bills/194/H100"

    def test_extra_fields_ignored(self):
        r = BillRecord.model_validate(_BILLS_J10[0])
        assert not hasattr(r, "state")

    def test_missing_required_fields_raises(self):
        with pytest.raises(Exception):
            BillRecord.model_validate({"bill_title": "Some title"})

    def test_frozen(self):
        r = BillRecord.model_validate(_BILLS_J10[0])
        with pytest.raises(Exception):
            r.bill_id = "X999"  # type: ignore[misc]


class TestComplianceAdapter:
    def test_no_errors(self, report):
        assert report.errors == []

    def test_no_skipped_rows(self, report):
        for metric, skipped in report.rows_skipped.items():
            assert skipped == 0, f"{metric} had {skipped} skipped rows"

    def test_bills_inserted(self, seeded_conn, report):
        count = seeded_conn.execute("SELECT COUNT(*) FROM committee_bills").fetchone()[0]
        assert count == _N_BILLS

    def test_bill_code_stored_verbatim(self, seeded_conn, report):
        row = seeded_conn.execute(
            "SELECT bill_code FROM committee_bills WHERE bill_code = 'H100'"
        ).fetchone()
        assert row is not None

    def test_title_stored(self, seeded_conn, report):
        row = seeded_conn.execute(
            "SELECT title FROM committee_bills WHERE bill_code = 'H100'"
        ).fetchone()
        assert row is not None
        assert row[0] == "An Act relative to education funding"

    def test_url_stored(self, seeded_conn, report):
        row = seeded_conn.execute(
            "SELECT bill_url FROM committee_bills WHERE bill_code = 'H100'"
        ).fetchone()
        assert row is not None
        assert row[0] == "https://malegislature.gov/Bills/194/H100"

    def test_committee_linked(self, seeded_conn, report):
        row = seeded_conn.execute(
            """
            SELECT c.name FROM committee_bills cb
            JOIN committees c ON c.id = cb.committee_id
            WHERE cb.bill_code = 'H100'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == "Joint Committee On Education"

    def test_session_linked(self, seeded_conn, report):
        row = seeded_conn.execute(
            """
            SELECT s.session_number FROM committee_bills cb
            JOIN sessions s ON s.id = cb.session_id
            WHERE cb.bill_code = 'H100'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == 194

    def test_bills_from_different_committees(self, seeded_conn, report):
        rows = seeded_conn.execute(
            """
            SELECT cb.bill_code, c.name FROM committee_bills cb
            JOIN committees c ON c.id = cb.committee_id
            ORDER BY cb.bill_code
            """
        ).fetchall()
        codes = {r[0] for r in rows}
        assert "H100" in codes
        assert "H300" in codes
        committees = {r[1] for r in rows}
        assert len(committees) == 2

    def test_idempotent(self, seeded_conn, report, compliance_dir, committees_json):
        ingest(seeded_conn, CommitteesJsonAdapter(), committees_json)
        ingest(seeded_conn, ComplianceAdapter(), compliance_dir)
        count = seeded_conn.execute("SELECT COUNT(*) FROM committee_bills").fetchone()[0]
        assert count == _N_BILLS

    def test_unknown_committee_code_skipped(self, seeded_conn, tmp_path):
        (tmp_path / "committees.json").write_text(
            json.dumps(_COMMITTEES), encoding="utf-8"
        )
        comp = tmp_path / "compliance"
        comp.mkdir()
        (comp / "basic_X99.json").write_text(
            json.dumps({
                "session": "194",
                "bills": [{"bill_id": "H999", "bill_title": "Orphan bill", "bill_url": None}],
                "diff_reports": {},
            }),
            encoding="utf-8",
        )
        ingest(seeded_conn, CommitteesJsonAdapter(), tmp_path / "committees.json")
        report = ingest(seeded_conn, ComplianceAdapter(), comp)
        assert report.errors == []
        count = seeded_conn.execute("SELECT COUNT(*) FROM committee_bills").fetchone()[0]
        assert count == 0
