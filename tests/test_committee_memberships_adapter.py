"""
Tests for CommitteeMembershipsAdapter.

Uses inline fixtures so tests pass before the real artifact exists.
The fixture pre-populates legislators and committees so axis resolution
succeeds -- this adapter is purely axis-populating.
"""

import json

import pytest

from legwarehouse.adapters.gc194.committee_memberships import (
    CommitteeMembershipsAdapter,
    MembershipRecord,
)
from legwarehouse.ingest import ingest
from legwarehouse.validation import resolve_axes

_SAMPLE = {
    "session": 194,
    "fetched_at": "2025-01-01T00:00:00+00:00",
    "errors": [],
    "memberships": [
        {
            "member_id": "MJB0",
            "legislator_name": "Michael Barrett",
            "committee_code": "S51",
            "committee_name": "Senate Committee on Climate Change and Global Warming",
            "role": "Chair",
        },
        {
            "member_id": "MJB0",
            "legislator_name": "Michael Barrett",
            "committee_code": "J14",
            "committee_name": "Joint Committee on Education",
            "role": "Member",
        },
        {
            "member_id": "N_C0",
            "legislator_name": "Nick Collins",
            "committee_code": "J14",
            "committee_name": "Joint Committee on Education",
            "role": "Ranking Minority",
        },
    ],
}

_N = len(_SAMPLE["memberships"])


@pytest.fixture
def memberships_json(tmp_path):
    f = tmp_path / "committee_memberships.json"
    f.write_text(json.dumps(_SAMPLE), encoding="utf-8")
    return f


@pytest.fixture
def populated_conn(seeded_conn):
    """Connection with legislators and committees pre-populated."""
    for name in ("Michael Barrett", "Nick Collins"):
        resolve_axes(seeded_conn, {"legislator": name}, ("legislator",), "axis_defining")
    for name in (
        "Senate Committee On Climate Change And Global Warming",
        "Joint Committee On Education",
    ):
        resolve_axes(seeded_conn, {"committee": name}, ("committee",), "axis_defining")
    return seeded_conn


@pytest.fixture
def report(populated_conn, memberships_json):
    return ingest(populated_conn, CommitteeMembershipsAdapter(), memberships_json)


class TestMembershipRecord:
    def test_valid_record(self):
        r = MembershipRecord.model_validate(_SAMPLE["memberships"][0])
        assert r.member_id == "MJB0"
        assert r.role == "Chair"

    def test_missing_field_raises(self):
        with pytest.raises(Exception):
            MembershipRecord.model_validate({"member_id": "MJB0", "role": "Chair"})

    def test_frozen(self):
        r = MembershipRecord.model_validate(_SAMPLE["memberships"][0])
        with pytest.raises(Exception):
            r.role = "Vice Chair"  # type: ignore[misc]


class TestCommitteeMembershipsAdapter:
    def test_no_errors(self, report):
        assert report.errors == []

    def test_no_skipped_rows(self, report):
        for metric, skipped in report.rows_skipped.items():
            assert skipped == 0, f"{metric} had {skipped} skipped rows"

    def test_committee_memberships_count(self, populated_conn, report):
        count = populated_conn.execute(
            "SELECT COUNT(*) FROM committee_memberships"
        ).fetchone()[0]
        assert count == _N

    def test_committee_role_observations_count(self, populated_conn, report):
        count = populated_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'committee_role'
            """
        ).fetchone()[0]
        assert count == _N

    def test_role_value_stored(self, populated_conn, report):
        row = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN legislators l ON l.id = o.legislator_id
            JOIN committees c ON c.id = o.committee_id
            WHERE d.metric_name = 'committee_role'
              AND l.name = 'Michael Barrett'
              AND c.name = 'Senate Committee On Climate Change And Global Warming'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == "Chair"

    def test_idempotent(self, populated_conn, report, memberships_json):
        ingest(populated_conn, CommitteeMembershipsAdapter(), memberships_json)
        count = populated_conn.execute(
            "SELECT COUNT(*) FROM committee_memberships"
        ).fetchone()[0]
        assert count == _N

    def test_fails_for_unknown_legislator(self, populated_conn, tmp_path):
        bad = {**_SAMPLE, "memberships": [{
            **_SAMPLE["memberships"][0],
            "legislator_name": "Ghost Person",
        }]}
        f = tmp_path / "bad.json"
        f.write_text(json.dumps(bad), encoding="utf-8")
        report = ingest(populated_conn, CommitteeMembershipsAdapter(), f)
        assert report.errors
        assert report.rows_skipped.get("_committee_membership", 0) == 1

    def test_role_values_are_strings(self, populated_conn, report):
        rows = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'committee_role'
            """
        ).fetchall()
        for (val,) in rows:
            assert isinstance(val, str) and val
