from legwarehouse.seed import seed_sessions


class TestSeedSessions:
    def test_current_session_years(self, conn):
        seed_sessions(conn, current_session=194, current_start_year=2025)
        row = conn.execute(
            "SELECT start_year, end_year FROM sessions WHERE session_number = 194"
        ).fetchone()
        assert row == (2025, 2026)

    def test_prior_session_years(self, conn):
        seed_sessions(conn, current_session=194, current_start_year=2025)
        row = conn.execute(
            "SELECT start_year, end_year FROM sessions WHERE session_number = 193"
        ).fetchone()
        assert row == (2023, 2024)

    def test_total_row_count(self, conn):
        seed_sessions(conn, current_session=194, current_start_year=2025)
        count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        assert count == 194

    def test_idempotent(self, conn):
        seed_sessions(conn, current_session=194, current_start_year=2025)
        seed_sessions(conn, current_session=194, current_start_year=2025)
        count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        assert count == 194

    def test_id_equals_session_number(self, conn):
        seed_sessions(conn, current_session=10, current_start_year=2025)
        rows = conn.execute("SELECT id, session_number FROM sessions ORDER BY id").fetchall()
        for id_, session_number in rows:
            assert id_ == session_number

    def test_arithmetic_all_rows(self, conn):
        # start_year = current_start_year - 2 * (current_session - n)
        seed_sessions(conn, current_session=194, current_start_year=2025)
        rows = conn.execute("SELECT session_number, start_year, end_year FROM sessions").fetchall()
        for session_number, start_year, end_year in rows:
            expected_start = 2025 - 2 * (194 - session_number)
            assert start_year == expected_start
            assert end_year == expected_start + 1

    def test_small_seed(self, conn):
        # Spot-check with a small current_session to keep the fixture fast
        seed_sessions(conn, current_session=3, current_start_year=2029)
        rows = {
            r[0]: (r[1], r[2])
            for r in conn.execute(
                "SELECT session_number, start_year, end_year FROM sessions"
            ).fetchall()
        }
        assert rows[3] == (2029, 2030)
        assert rows[2] == (2027, 2028)
        assert rows[1] == (2025, 2026)
