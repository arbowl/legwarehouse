from pathlib import Path

import duckdb

_SCHEMA = Path(__file__).parent / "schema.sql"


def get_connection(path: str = "warehouse.duckdb") -> duckdb.DuckDBPyConnection:
    return duckdb.connect(path)


def bootstrap(conn: duckdb.DuckDBPyConnection) -> None:
    """Run schema DDL. Idempotent -- uses CREATE IF NOT EXISTS throughout."""
    conn.execute(_SCHEMA.read_text(encoding="utf-8"))
