"""
Axis resolution: maps axis_values dicts to DB foreign-key IDs.

axis_defining datasets  -> INSERT OR IGNORE the value, then fetch its id.
axis_populating datasets -> fetch only; raise AxisResolutionError on miss.

IMPORTANT: this module does NOT normalize values. Normalization is the
adapter's responsibility (call normalize.py before building RawObservation
axis_values). What goes into axis_values is what gets written to / looked
up in the dimension table verbatim.
"""

import duckdb

from .types import Axis, DatasetType

_TABLE: dict[Axis, str] = {
    Axis.LEGISLATOR: "legislators",
    Axis.COMMITTEE:  "committees",
    Axis.DISTRICT:   "districts",
    Axis.SESSION:    "sessions",
    Axis.BILL:       "bills",
}

_LOOKUP_COL: dict[Axis, str] = {
    Axis.LEGISLATOR: "name",
    Axis.COMMITTEE:  "name",
    Axis.DISTRICT:   "name",
    Axis.SESSION:    "session_number",
    Axis.BILL:       "bill_code",
}

_FK_COL: dict[Axis, str] = {
    Axis.LEGISLATOR: "legislator_id",
    Axis.COMMITTEE:  "committee_id",
    Axis.DISTRICT:   "district_id",
    Axis.SESSION:    "session_id",
    Axis.BILL:       "bill_id",
}

# Sessions are seeded, never auto-created by an adapter.
_LOOKUP_ONLY = {Axis.SESSION}


class AxisResolutionError(Exception):
    pass


def resolve_axes(
    conn: duckdb.DuckDBPyConnection,
    axis_values: dict[str, str | int],
    axis_affinity: tuple[str, ...],
    dataset_type: DatasetType,
) -> dict[str, int]:
    """
    For each axis in axis_affinity, resolve axis_values[axis] to a DB id.

    Returns a dict of FK column name -> id (e.g. {"legislator_id": 7, "session_id": 194}).
    Raises AxisResolutionError if any value cannot be resolved.
    """
    resolved: dict[str, int] = {}

    for axis in axis_affinity:
        if axis not in axis_values:
            raise AxisResolutionError(
                f"axis_values missing key '{axis}' (affinity: {axis_affinity})"
            )
        value = axis_values[axis]
        if value is None:
            continue  # explicit None means no value for this axis (e.g. district-less term)

        table = _TABLE[Axis(axis)]
        col = _LOOKUP_COL[Axis(axis)]

        if dataset_type == DatasetType.AXIS_DEFINING and Axis(axis) not in _LOOKUP_ONLY:
            conn.execute(
                f"INSERT INTO {table} ({col}) VALUES (?) ON CONFLICT DO NOTHING",
                [value],
            )

        row = conn.execute(
            f"SELECT id FROM {table} WHERE {col} = ?",
            [value],
        ).fetchone()

        if row is None:
            raise AxisResolutionError(
                f"Axis '{axis}' value {value!r} not found in {table}. "
                "Ingest axis-defining data first, or check that the adapter "
                "applied the correct normalization before building axis_values."
            )

        resolved[_FK_COL[Axis(axis)]] = row[0]

    return resolved
