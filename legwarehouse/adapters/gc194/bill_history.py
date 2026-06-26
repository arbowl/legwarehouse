"""
Adapter for bill history data from bill_artifacts.db.

raw_data: path to bill_artifacts.db (a DuckDB database containing bill_artifacts
and timeline_actions tables scraped from malegislature.gov).
"""

from pathlib import Path
from typing import Any, ClassVar

import duckdb

from ...adapter import BaseAdapter
from ...metrics import BillMetric, InternalMetric
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_bill_id
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class BillHistoryAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "bill_artifacts.db"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.BILL_AXIS,
                axis_affinity=(Axis.BILL,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Bill dimension entries from bill_artifacts.db for GC194",
            ),
            DatasetDeclaration(
                metric_name=BillMetric.BILL_HISTORY,
                axis_affinity=(Axis.BILL,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Raw legislative history timeline for each GC194 bill",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        db_path = Path(raw_data)
        source = SourceInfo(
            name="MA Legislature -- GC194 Bill History",
            url="https://malegislature.gov/Bills/194",
            description="Per-bill legislative history timeline for the 194th General Court",
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        src = duckdb.connect(str(db_path), read_only=True)
        try:
            rows = src.execute("""
                SELECT
                    json_extract_string(ba.bill_metadata, '$.bill_label') AS bill_label,
                    string_agg(
                        ta.action_date || ' [' || ta.branch || '] ' || ta.raw_text,
                        chr(10)
                        ORDER BY ta.action_date, ta.action_id
                    ) AS history
                FROM bill_artifacts ba
                JOIN timeline_actions ta ON ta.artifact_id = ba.artifact_id
                GROUP BY ba.artifact_id, ba.bill_metadata
            """).fetchall()
        finally:
            src.close()

        for bill_label, history in rows:
            bill_code = normalize_bill_id(bill_label)
            obs[InternalMetric.BILL_AXIS].append(
                RawObservation(axis_values={Axis.BILL: bill_code}, value=bill_code)
            )
            obs[BillMetric.BILL_HISTORY].append(
                RawObservation(axis_values={Axis.BILL: bill_code}, value=history)
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
