import duckdb
import pytest

from legwarehouse.db import bootstrap
from legwarehouse.seed import seed_sessions


@pytest.fixture
def conn():
    """In-memory DuckDB with bootstrapped schema, no sessions."""
    c = duckdb.connect(":memory:")
    bootstrap(c)
    return c


@pytest.fixture
def seeded_conn(conn):
    """In-memory DuckDB with schema + GC 194 sessions seeded."""
    seed_sessions(conn, current_session=194, current_start_year=2025)
    return conn
