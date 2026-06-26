"""
Tests for CommitteesJsonAdapter.

Uses an inline JSON fixture so these pass before the real
data/gc194/committees.json artifact exists.
"""

import json

import pytest

from legwarehouse.adapters.gc194.committees import CommitteeRecord, CommitteesJsonAdapter
from legwarehouse.ingest import ingest

_SAMPLE = {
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
            "id": "H05",
            "name": "House Committee on Ways and Means",
            "chamber": "House",
            "url": "https://malegislature.gov/Committees/Detail/H05",
        },
        {
            "id": "S03",
            "name": "Senate Committee on Ways and Means",
            "chamber": "Senate",
            "url": "https://malegislature.gov/Committees/Detail/S03",
        },
    ],
}

_N = len(_SAMPLE["committees"])


@pytest.fixture
def committees_json(tmp_path):
    f = tmp_path / "committees.json"
    f.write_text(json.dumps(_SAMPLE), encoding="utf-8")
    return f


@pytest.fixture
def report(seeded_conn, committees_json):
    return ingest(seeded_conn, CommitteesJsonAdapter(), committees_json)


class TestCommitteeRecord:
    def test_valid_record(self):
        r = CommitteeRecord.model_validate(_SAMPLE["committees"][0])
        assert r.id == "J10"
        assert r.name == "Joint Committee on Education"
        assert r.chamber == "Joint"

    def test_missing_field_raises(self):
        with pytest.raises(Exception):
            CommitteeRecord.model_validate({"id": "J10", "name": "Education"})

    def test_frozen(self):
        r = CommitteeRecord.model_validate(_SAMPLE["committees"][0])
        with pytest.raises(Exception):
            r.id = "X99"  # type: ignore[misc]


class TestCommitteesJsonAdapter:
    def test_no_errors(self, report):
        assert report.errors == []

    def test_no_skipped_rows(self, report):
        for metric, skipped in report.rows_skipped.items():
            assert skipped == 0, f"{metric} had {skipped} skipped rows"

    def test_committees_count(self, seeded_conn, report):
        count = seeded_conn.execute("SELECT COUNT(*) FROM committees").fetchone()[0]
        assert count == _N

    def test_committee_code_observations_count(self, seeded_conn, report):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'committee_code'
            """
        ).fetchone()[0]
        assert count == _N

    def test_chamber_observations_count(self, seeded_conn, report):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'chamber'
            """
        ).fetchone()[0]
        assert count == _N

    def test_name_is_normalized(self, seeded_conn, report):
        # normalize_committee title-cases the name
        row = seeded_conn.execute(
            "SELECT id FROM committees WHERE name = 'Joint Committee On Education'"
        ).fetchone()
        assert row is not None

    def test_committee_code_value_stored(self, seeded_conn, report):
        row = seeded_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN committees c ON c.id = o.committee_id
            WHERE d.metric_name = 'committee_code'
              AND c.name = 'Joint Committee On Education'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == "J10"

    def test_chamber_value_stored(self, seeded_conn, report):
        row = seeded_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN committees c ON c.id = o.committee_id
            WHERE d.metric_name = 'chamber'
              AND c.name = 'Joint Committee On Education'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == "Joint"

    def test_idempotent(self, seeded_conn, report, committees_json):
        ingest(seeded_conn, CommitteesJsonAdapter(), committees_json)
        count = seeded_conn.execute("SELECT COUNT(*) FROM committees").fetchone()[0]
        assert count == _N

    def test_chamber_values_are_valid(self, seeded_conn, report):
        values = {
            row[0]
            for row in seeded_conn.execute(
                """
                SELECT DISTINCT o.value FROM observations o
                JOIN datasets d ON d.id = o.dataset_id
                WHERE d.metric_name = 'chamber'
                """
            ).fetchall()
        }
        assert values <= {"Joint", "House", "Senate"}
