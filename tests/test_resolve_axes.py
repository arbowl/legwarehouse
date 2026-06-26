import pytest

from legwarehouse.validation import AxisResolutionError, resolve_axes


class TestAxisDefining:
    def test_creates_new_legislator(self, seeded_conn):
        resolved = resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        assert "legislator_id" in resolved
        assert isinstance(resolved["legislator_id"], int)

    def test_legislator_exists_after_creation(self, seeded_conn):
        resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        row = seeded_conn.execute(
            "SELECT name FROM legislators WHERE name = 'Michael Barrett'"
        ).fetchone()
        assert row is not None

    def test_idempotent_same_id(self, seeded_conn):
        r1 = resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        r2 = resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        assert r1["legislator_id"] == r2["legislator_id"]

    def test_idempotent_no_duplicate_rows(self, seeded_conn):
        resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        count = seeded_conn.execute(
            "SELECT COUNT(*) FROM legislators WHERE name = 'Michael Barrett'"
        ).fetchone()[0]
        assert count == 1

    def test_creates_district(self, seeded_conn):
        resolved = resolve_axes(
            seeded_conn, {"district": "Third Middlesex"}, ("district",), "axis_defining"
        )
        assert "district_id" in resolved

    def test_creates_committee(self, seeded_conn):
        resolved = resolve_axes(
            seeded_conn, {"committee": "Ways And Means"}, ("committee",), "axis_defining"
        )
        assert "committee_id" in resolved

    def test_session_is_never_auto_created(self, seeded_conn):
        # Sessions are seeded separately; axis_defining must NOT create them.
        with pytest.raises(AxisResolutionError):
            resolve_axes(
                seeded_conn, {"session": 999}, ("session",), "axis_defining"
            )

    def test_known_session_resolves(self, seeded_conn):
        resolved = resolve_axes(
            seeded_conn, {"session": 194}, ("session",), "axis_defining"
        )
        assert resolved["session_id"] == 194

    def test_multi_axis_returns_all_fks(self, seeded_conn):
        resolved = resolve_axes(
            seeded_conn,
            {"session": 194, "legislator": "Michael Barrett", "district": "Third Middlesex"},
            ("session", "legislator", "district"),
            "axis_defining",
        )
        assert set(resolved.keys()) == {"session_id", "legislator_id", "district_id"}


class TestAxisPopulating:
    def test_resolves_existing_legislator(self, seeded_conn):
        # Seed the legislator via axis_defining first
        resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        resolved = resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_populating"
        )
        assert "legislator_id" in resolved

    def test_raises_for_unknown_legislator(self, seeded_conn):
        with pytest.raises(AxisResolutionError, match="Axis 'legislator'"):
            resolve_axes(
                seeded_conn, {"legislator": "Nobody Real"}, ("legislator",), "axis_populating"
            )

    def test_does_not_create_on_miss(self, seeded_conn):
        with pytest.raises(AxisResolutionError):
            resolve_axes(
                seeded_conn, {"legislator": "Ghost Member"}, ("legislator",), "axis_populating"
            )
        count = seeded_conn.execute(
            "SELECT COUNT(*) FROM legislators WHERE name = 'Ghost Member'"
        ).fetchone()[0]
        assert count == 0

    def test_raises_for_missing_axis_key(self, seeded_conn):
        with pytest.raises(AxisResolutionError, match="missing key"):
            resolve_axes(seeded_conn, {}, ("legislator",), "axis_populating")

    def test_multi_axis_populating(self, seeded_conn):
        resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        resolved = resolve_axes(
            seeded_conn,
            {"legislator": "Michael Barrett", "session": 194},
            ("session", "legislator"),
            "axis_populating",
        )
        assert "legislator_id" in resolved
        assert "session_id" in resolved

    def test_different_values_get_different_ids(self, seeded_conn):
        r1 = resolve_axes(
            seeded_conn, {"legislator": "Michael Barrett"}, ("legislator",), "axis_defining"
        )
        r2 = resolve_axes(
            seeded_conn, {"legislator": "Nick Collins"}, ("legislator",), "axis_defining"
        )
        assert r1["legislator_id"] != r2["legislator_id"]
