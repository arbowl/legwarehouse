"""
Adapter for within_50mi legislator metric (distance_exceptions.json).

Derives within_50mi from district centroid distances in members.json, then
applies distance_exceptions.json as a correction layer: legislators listed
there live >50 miles from the State House despite their centroid being within
50 miles (evidenced by CTHRU payroll data), so they are overridden to False.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_legislator, normalize_member_id
from ...metrics import LegislatorMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class DistanceException(BaseModel):
    model_config = ConfigDict(frozen=True)

    override_reason: str
    source: str


class DistanceExceptionsAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "distance_exceptions.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=LegislatorMetric.WITHIN_50MI,
                axis_affinity=(Axis.LEGISLATOR,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="True if legislator lives within 50 miles of the State House",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to distance_exceptions.json.
        Loads members.json from the same data directory to emit full coverage.
        """
        exceptions_path = Path(raw_data)
        members_path = exceptions_path.parent / "members.json"

        raw_exceptions = json.loads(exceptions_path.read_text(encoding="utf-8"))
        exceptions: dict[str, DistanceException] = {
            normalize_member_id(k): DistanceException.model_validate(v)
            for k, v in raw_exceptions.items()
        }

        raw_members = json.loads(members_path.read_text(encoding="utf-8"))
        members = [
            (
                normalize_member_id(m["member_id"]),
                normalize_legislator(m["name"]),
                m.get("distance_miles_from_state_house"),
            )
            for m in raw_members["members"]
        ]

        source = SourceInfo(
            name="MA Legislative Warehouse -- Distance Exceptions (GC194)",
            url="https://cthrupayroll.mass.gov/",
            description=(
                "Manual overrides for legislators whose CTHRU payroll records indicate "
                "they live >50 miles from the State House, correcting district-centroid "
                "estimates."
            ),
        )

        obs: list[RawObservation] = []
        for member_id, name, distance in members:
            if member_id in exceptions:
                within = False
            elif distance is None:
                continue
            else:
                within = distance <= 50.0
            obs.append(
                RawObservation(
                    axis_values={Axis.LEGISLATOR: name},
                    value=str(within),
                )
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations={LegislatorMetric.WITHIN_50MI: obs})
