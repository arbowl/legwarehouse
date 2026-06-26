import json

import duckdb

from .models import DatasetDeclaration, SourceInfo


def register_source(conn: duckdb.DuckDBPyConnection, source: SourceInfo) -> int:
    """Insert source if not already present; return its id. Deduplicates on (name, url)."""
    conn.execute(
        "INSERT INTO sources (name, url, description) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
        [source.name, source.url, source.description],
    )
    row = conn.execute(
        "SELECT id FROM sources WHERE name = ? AND url IS NOT DISTINCT FROM ?",
        [source.name, source.url],
    ).fetchone()
    return row[0]


def register_dataset(
    conn: duckdb.DuckDBPyConnection,
    source_id: int,
    decl: DatasetDeclaration,
) -> int:
    """Insert dataset declaration if not already present; return its id."""
    conn.execute(
        """
        INSERT INTO datasets (source_id, metric_name, description, axis_affinity, dataset_type)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (source_id, metric_name) DO NOTHING
        """,
        [
            source_id,
            decl.metric_name,
            decl.description,
            json.dumps(decl.axis_affinity),
            decl.dataset_type,
        ],
    )
    row = conn.execute(
        "SELECT id FROM datasets WHERE source_id = ? AND metric_name = ?",
        [source_id, decl.metric_name],
    ).fetchone()
    return row[0]


def get_dataset(conn: duckdb.DuckDBPyConnection, source_id: int, metric_name: str) -> int | None:
    row = conn.execute(
        "SELECT id FROM datasets WHERE source_id = ? AND metric_name = ?",
        [source_id, metric_name],
    ).fetchone()
    return row[0] if row else None
