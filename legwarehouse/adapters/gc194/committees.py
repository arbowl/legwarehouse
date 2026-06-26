"""
Adapter for the MA Legislature committee listing artifact (committees.json).

Axis-defining: establishes the committee dimension table.
Also emits committee_code and chamber as observations on the committee axis.

Normalization contract:
  Committee names are normalized via normalize_committee() before being
  placed in RawObservation.axis_values. Any adapter that references a
  committee axis must apply the same normalization so lookups resolve.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_committee
from ...metrics import CommitteeMetric, InternalMetric, SharedMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class CommitteeRecord(BaseModel):
    """Boundary model -- validates one record from committees.json."""

    model_config = ConfigDict(frozen=True)

    id: str       # e.g. "J10", "H05", "S03"
    name: str
    chamber: str  # "Joint", "House", or "Senate"
    url: str


class CommitteesJsonAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "committees.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.COMMITTEE_AXIS,
                axis_affinity=(Axis.COMMITTEE,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Defines committee dimension entries for GC194",
            ),
            DatasetDeclaration(
                metric_name=CommitteeMetric.COMMITTEE_CODE,
                axis_affinity=(Axis.COMMITTEE,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Stable committee code (e.g. J10, H05, S03)",
            ),
            DatasetDeclaration(
                metric_name=SharedMetric.CHAMBER,
                axis_affinity=(Axis.COMMITTEE,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Chamber the committee belongs to (Joint/House/Senate)",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to committees.json.
        """
        raw = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        committees = [CommitteeRecord.model_validate(c) for c in raw["committees"]]

        source = SourceInfo(
            name="MA Legislature Website -- GC194 Committee Listing",
            url="https://malegislature.gov/Committees",
            description="Committee roster for the 194th General Court scraped from malegislature.gov",
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for c in committees:
            name = normalize_committee(c.name)

            obs[InternalMetric.COMMITTEE_AXIS].append(
                RawObservation(axis_values={Axis.COMMITTEE: name}, value=name)
            )
            obs[CommitteeMetric.COMMITTEE_CODE].append(
                RawObservation(axis_values={Axis.COMMITTEE: name}, value=c.id)
            )
            obs[SharedMetric.CHAMBER].append(
                RawObservation(axis_values={Axis.COMMITTEE: name}, value=c.chamber)
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
