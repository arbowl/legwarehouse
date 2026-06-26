"""
Tests for DistrictCentroidsAdapter.

Uses an inline fixture with one House and one Senate district so tests
pass before the real artifact exists and run fast regardless.
The fixture pre-populates the districts dimension so axis resolution succeeds.
"""

import json

import pytest

from legwarehouse.adapters.gc194.district_centroids import DistrictCentroidsAdapter
from legwarehouse.ingest import ingest
from legwarehouse.normalize import normalize_district
from legwarehouse.validation import resolve_axes

_SAMPLE = {
    "House": {
        "SUFFOLK11": [42.399427, -71.029816],
        "MIDDLE02":  [42.571839, -71.064206],
        "BDN":       [41.391479, -70.622394],
    },
    "Senate": {
        "Third Middlesex":  [42.489372, -71.208954],
        "First Suffolk":    [42.354781, -71.059464],
    },
}

_N = sum(len(v) for v in _SAMPLE.values())  # 5 total districts

_EXPECTED_NAMES = [
    normalize_district("11th Suffolk"),
    normalize_district("2nd Middlesex"),
    normalize_district("Barnstable, Dukes and Nantucket"),
    normalize_district("Third Middlesex"),
    normalize_district("First Suffolk"),
]


@pytest.fixture
def centroids_json(tmp_path):
    f = tmp_path / "district_centroids.json"
    f.write_text(json.dumps(_SAMPLE), encoding="utf-8")
    return f


@pytest.fixture
def populated_conn(seeded_conn):
    """Connection with the five sample districts pre-populated."""
    for name in _EXPECTED_NAMES:
        resolve_axes(seeded_conn, {"district": name}, ("district",), "axis_defining")
    return seeded_conn


@pytest.fixture
def report(populated_conn, centroids_json):
    return ingest(populated_conn, DistrictCentroidsAdapter(), centroids_json)


class TestDistrictCentroidsAdapter:
    def test_no_errors(self, report):
        assert report.errors == []

    def test_no_skipped_rows(self, report):
        for metric, skipped in report.rows_skipped.items():
            assert skipped == 0, f"{metric} had {skipped} skipped rows"

    def test_lat_observation_count(self, populated_conn, report):
        count = populated_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'lat_centroid'
            """
        ).fetchone()[0]
        assert count == _N

    def test_lon_observation_count(self, populated_conn, report):
        count = populated_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'lon_centroid'
            """
        ).fetchone()[0]
        assert count == _N

    def test_house_key_resolves_correctly(self, populated_conn, report):
        # SUFFOLK11 -> "11th Suffolk"
        row = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN districts di ON di.id = o.district_id
            WHERE d.metric_name = 'lat_centroid'
              AND di.name = '11th Suffolk'
            """
        ).fetchone()
        assert row is not None
        assert abs(float(row[0]) - 42.399427) < 1e-4

    def test_bdn_resolves_correctly(self, populated_conn, report):
        row = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN districts di ON di.id = o.district_id
            WHERE d.metric_name = 'lat_centroid'
              AND di.name = 'Barnstable, Dukes And Nantucket'
            """
        ).fetchone()
        assert row is not None

    def test_senate_key_resolves_correctly(self, populated_conn, report):
        row = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            JOIN districts di ON di.id = o.district_id
            WHERE d.metric_name = 'lon_centroid'
              AND di.name = 'Third Middlesex'
            """
        ).fetchone()
        assert row is not None
        assert abs(float(row[0]) - (-71.208954)) < 1e-4

    def test_lat_values_are_valid_floats(self, populated_conn, report):
        rows = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'lat_centroid'
            """
        ).fetchall()
        for (val,) in rows:
            lat = float(val)
            assert 41.0 < lat < 43.0, f"Lat {lat} outside MA bounds"

    def test_lon_values_are_valid_floats(self, populated_conn, report):
        rows = populated_conn.execute(
            """
            SELECT o.value FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'lon_centroid'
            """
        ).fetchall()
        for (val,) in rows:
            lon = float(val)
            assert -73.5 < lon < -69.9, f"Lon {lon} outside MA bounds"

    def test_idempotent(self, populated_conn, report, centroids_json):
        ingest(populated_conn, DistrictCentroidsAdapter(), centroids_json)
        count = populated_conn.execute(
            """
            SELECT COUNT(*) FROM observations o
            JOIN datasets d ON d.id = o.dataset_id
            WHERE d.metric_name = 'lat_centroid'
            """
        ).fetchone()[0]
        assert count == _N
