import json

import pytest

from legwarehouse.adapters.gc194.legislators import MembersJsonAdapter
from legwarehouse.ingest import ingest

MEMBERS_JSON = MembersJsonAdapter.DEFAULT_PATH


@pytest.fixture
def member_count():
    return len(json.loads(MEMBERS_JSON.read_text())["members"])


@pytest.fixture
def report(seeded_conn):
    return ingest(seeded_conn, MembersJsonAdapter(), MEMBERS_JSON)


class TestMembersJsonIngest:
    def test_no_errors(self, report):
        assert report.errors == []

    def test_no_skipped_rows(self, report, member_count):
        for metric, skipped in report.rows_skipped.items():
            assert skipped == 0, f"{metric} had {skipped} skipped rows"

    def test_legislators_count(self, seeded_conn, report, member_count):
        count = seeded_conn.execute("SELECT COUNT(*) FROM legislators").fetchone()[0]
        assert count == member_count

    def test_districts_count(self, seeded_conn, report, member_count):
        count = seeded_conn.execute("SELECT COUNT(*) FROM districts").fetchone()[0]
        assert count == member_count

    def test_legislator_terms_count(self, seeded_conn, report, member_count):
        count = seeded_conn.execute("SELECT COUNT(*) FROM legislator_terms").fetchone()[0]
        assert count == member_count

    def test_party_observations_count(self, seeded_conn, report, member_count):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'party'
            """
        ).fetchone()[0]
        assert count == member_count

    def test_ingest_report_row_counts(self, report, member_count):
        assert report.rows_inserted["_legislator_axis"] == member_count
        assert report.rows_inserted["_district_axis"] == member_count
        assert report.rows_inserted["_legislator_term"] == member_count
        assert report.rows_inserted["party"] == member_count
        assert report.rows_inserted["member_id"] == member_count
        assert report.rows_inserted["chamber"] == member_count

    def test_known_legislator_present(self, seeded_conn, report):
        row = seeded_conn.execute(
            "SELECT id FROM legislators WHERE name = 'Michael Barrett'"
        ).fetchone()
        assert row is not None

    def test_all_terms_reference_session_194(self, seeded_conn, report):
        count = seeded_conn.execute(
            "SELECT COUNT(*) FROM legislator_terms WHERE session_id = 194"
        ).fetchone()[0]
        terms_total = seeded_conn.execute(
            "SELECT COUNT(*) FROM legislator_terms"
        ).fetchone()[0]
        assert count == terms_total

    def test_idempotent_second_ingest(self, seeded_conn, report, member_count):
        report2 = ingest(seeded_conn, MembersJsonAdapter(), MembersJsonAdapter.DEFAULT_PATH)
        assert report2.errors == []
        count = seeded_conn.execute("SELECT COUNT(*) FROM legislators").fetchone()[0]
        assert count == member_count

    def test_party_values_are_valid(self, seeded_conn, report):
        values = {
            row[0]
            for row in seeded_conn.execute(
                """
                SELECT DISTINCT o.value FROM observations o
                JOIN datasets d ON d.id = o.dataset_id
                WHERE d.metric_name = 'party'
                """
            ).fetchall()
        }
        assert values <= {"D", "R", "I", "U"}

    def test_chamber_observations_on_district_axis(self, seeded_conn, report, member_count):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'chamber'
              AND d.axis_affinity LIKE '%district%'
              AND o.district_id IS NOT NULL
              AND o.legislator_id IS NULL
            """
        ).fetchone()[0]
        assert count == member_count

    def test_chamber_values_are_valid(self, seeded_conn, report):
        values = {
            row[0]
            for row in seeded_conn.execute(
                """
                SELECT DISTINCT o.value FROM observations o
                JOIN datasets d ON d.id = o.dataset_id
                WHERE d.metric_name = 'chamber'
                  AND d.axis_affinity LIKE '%district%'
                """
            ).fetchall()
        }
        assert values == {"House", "Senate"}

    def test_distance_on_district_axis(self, seeded_conn, report):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'distance_miles_from_state_house'
              AND o.district_id IS NOT NULL
              AND o.legislator_id IS NULL
            """
        ).fetchone()[0]
        assert count > 0

    def test_distance_values_are_positive_floats(self, seeded_conn, report):
        rows = seeded_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'distance_miles_from_state_house'
            """
        ).fetchall()
        for (val,) in rows:
            assert float(val) >= 0

    def test_member_id_observations_count(self, seeded_conn, report, member_count):
        count = seeded_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'member_id'
            """
        ).fetchone()[0]
        assert count == member_count

    def test_member_id_odd_cases_normalized(self, seeded_conn, report):
        for expected in ("JML0", "DJH1", "JWM1", "DJR1"):
            row = seeded_conn.execute(
                "SELECT value FROM observations o "
                "JOIN datasets d ON d.id = o.dataset_id "
                "WHERE d.metric_name = 'member_id' AND o.value = ?",
                [expected],
            ).fetchone()
            assert row is not None, f"Expected normalized member_id {expected!r} not found"

        row = seeded_conn.execute(
            "SELECT value FROM observations o "
            "JOIN datasets d ON d.id = o.dataset_id "
            "WHERE d.metric_name = 'member_id' AND o.value = 'L_M0'"
        ).fetchone()
        assert row is not None, "Expected L_M0 (normalized from L%20M0) not found"

        row = seeded_conn.execute(
            "SELECT value FROM observations o "
            "JOIN datasets d ON d.id = o.dataset_id "
            "WHERE d.metric_name = 'member_id' AND o.value = 'PMO'"
        ).fetchone()
        assert row is not None, "Expected PMO not found"
