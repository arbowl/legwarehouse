"""
Orchestrator: extract -> register -> validate/resolve -> insert.

Ingestion order within a single adapter call:
  axis_defining datasets are processed before axis_populating ones
  so that self-referential adapters (roster defines legislators AND
  stores party as an observation) work in a single pass.
"""

from typing import Any

import duckdb

from .adapter import BaseAdapter
from .metrics import InternalMetric
from .models import IngestReport
from .registry import register_dataset, register_source
from .types import DatasetType
from .validation import AxisResolutionError, resolve_axes

_JUNCTION_METRICS = {InternalMetric.LEGISLATOR_TERM, InternalMetric.COMMITTEE_MEMBERSHIP, InternalMetric.COMMITTEE_BILL}


def ingest(
    conn: duckdb.DuckDBPyConnection,
    adapter: BaseAdapter,
    raw_data: Any,
) -> IngestReport:
    output = adapter.extract(raw_data)

    source_id = register_source(conn, output.source)

    dataset_ids: dict[str, int] = {}
    for decl in output.datasets:
        dataset_ids[decl.metric_name] = register_dataset(conn, source_id, decl)

    # Process axis_defining datasets first so axis_populating datasets in the
    # same adapter run can resolve the values they just defined.
    ordered = sorted(
        output.datasets,
        key=lambda d: (0 if d.dataset_type == DatasetType.AXIS_DEFINING else 1),
    )

    report = IngestReport(source_id=source_id)

    for decl in ordered:
        metric = decl.metric_name
        dataset_id = dataset_ids[metric]
        observations = output.observations.get(metric, [])

        inserted = skipped = 0

        for obs in observations:
            try:
                resolved = resolve_axes(
                    conn, obs.axis_values, decl.axis_affinity, decl.dataset_type
                )
            except AxisResolutionError as exc:
                report.errors.append(f"[{metric}] {exc}")
                skipped += 1
                continue

            if metric in _JUNCTION_METRICS:
                was_inserted = _insert_junction(conn, metric, resolved, source_id, obs.value)
            else:
                was_inserted = _insert_observation(conn, dataset_id, resolved, obs.value)

            if was_inserted:
                inserted += 1
            else:
                skipped += 1

        report.rows_inserted[metric] = inserted
        report.rows_skipped[metric] = skipped

    return report


def _insert_junction(
    conn: duckdb.DuckDBPyConnection,
    metric: str,
    resolved: dict[str, int],
    source_id: int,
    value: str = "",
) -> bool:
    if metric == InternalMetric.LEGISLATOR_TERM:
        existing = conn.execute(
            """
            SELECT 1 FROM legislator_terms
            WHERE legislator_id = ? AND session_id = ?
            LIMIT 1
            """,
            [resolved["legislator_id"], resolved["session_id"]],
        ).fetchone()
        if existing:
            return False
        conn.execute(
            """
            INSERT INTO legislator_terms
                (legislator_id, session_id, district_id, source_id, chamber)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                resolved["legislator_id"],
                resolved["session_id"],
                resolved.get("district_id"),
                source_id,
                value or None,
            ],
        )
        return True

    if metric == InternalMetric.COMMITTEE_MEMBERSHIP:
        existing = conn.execute(
            """
            SELECT 1 FROM committee_memberships
            WHERE legislator_id = ? AND committee_id = ? AND session_id = ?
            LIMIT 1
            """,
            [resolved["legislator_id"], resolved["committee_id"], resolved["session_id"]],
        ).fetchone()
        if existing:
            return False
        conn.execute(
            """
            INSERT INTO committee_memberships
                (legislator_id, committee_id, session_id, source_id)
            VALUES (?, ?, ?, ?)
            """,
            [
                resolved["legislator_id"],
                resolved["committee_id"],
                resolved["session_id"],
                source_id,
            ],
        )
        return True

    if metric == InternalMetric.COMMITTEE_BILL:
        existing = conn.execute(
            """
            SELECT 1 FROM committee_bills
            WHERE committee_id = ? AND session_id = ? AND bill_id = ?
            LIMIT 1
            """,
            [resolved["committee_id"], resolved["session_id"], resolved["bill_id"]],
        ).fetchone()
        if existing:
            return False
        conn.execute(
            """
            INSERT INTO committee_bills
                (committee_id, session_id, bill_id, source_id)
            VALUES (?, ?, ?, ?)
            """,
            [
                resolved["committee_id"],
                resolved["session_id"],
                resolved["bill_id"],
                source_id,
            ],
        )
        return True

    return False


def _insert_observation(
    conn: duckdb.DuckDBPyConnection,
    dataset_id: int,
    resolved: dict[str, int],
    value: str,
) -> bool:
    # IS NOT DISTINCT FROM treats NULL == NULL, making this safe for sparse
    # axis columns without requiring a UNIQUE NULLS NOT DISTINCT constraint
    # (which DuckDB only supports in v1.1+).
    existing = conn.execute(
        """
        SELECT 1 FROM observations
        WHERE dataset_id       = ?
          AND session_id       IS NOT DISTINCT FROM ?
          AND legislator_id    IS NOT DISTINCT FROM ?
          AND committee_id     IS NOT DISTINCT FROM ?
          AND district_id      IS NOT DISTINCT FROM ?
          AND bill_id          IS NOT DISTINCT FROM ?
        LIMIT 1
        """,
        [
            dataset_id,
            resolved.get("session_id"),
            resolved.get("legislator_id"),
            resolved.get("committee_id"),
            resolved.get("district_id"),
            resolved.get("bill_id"),
        ],
    ).fetchone()
    if existing:
        return False
    conn.execute(
        """
        INSERT INTO observations
            (dataset_id, session_id, legislator_id, committee_id, district_id, bill_id, value)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            dataset_id,
            resolved.get("session_id"),
            resolved.get("legislator_id"),
            resolved.get("committee_id"),
            resolved.get("district_id"),
            resolved.get("bill_id"),
            value,
        ],
    )
    return True
