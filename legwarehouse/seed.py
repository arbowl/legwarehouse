import duckdb


def seed_sessions(
    conn: duckdb.DuckDBPyConnection,
    current_session: int = 194,
    current_start_year: int = 2025,
) -> None:
    """
    Derive and insert all sessions from 1..current_session.

    Arithmetic: session N starts in (current_start_year - 2 * (current_session - N)).
    Session 194 -> 2025-2026, session 193 -> 2023-2024, etc.
    Idempotent -- skips rows that already exist.
    """
    rows = []
    for n in range(1, current_session + 1):
        start_year = current_start_year - 2 * (current_session - n)
        rows.append((n, n, start_year, start_year + 1))

    conn.executemany(
        """
        INSERT INTO sessions (id, session_number, start_year, end_year)
        VALUES (?, ?, ?, ?)
        ON CONFLICT DO NOTHING
        """,
        rows,
    )
