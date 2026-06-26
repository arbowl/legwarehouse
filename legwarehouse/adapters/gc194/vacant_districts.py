"""
Adapter for districts that exist in MA GIS shapefiles but have no active
legislator in the current session (vacant seats).

Axis-defining: creates district dimension entries so that DistrictCentroidsAdapter
can resolve their centroids without errors. Must run before DistrictCentroidsAdapter
in the pipeline.

Source is the same MA GIS shapefiles used for centroid data.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_district
from ...metrics import InternalMetric, SharedMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class VacantDistrictRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    chamber: str


class VacantDistrictsAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "vacant_districts.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.DISTRICT_AXIS,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Vacant district dimension entries for GC194",
            ),
            DatasetDeclaration(
                metric_name=SharedMetric.CHAMBER,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Chamber this vacant district belongs to (House/Senate)",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        raw = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        records = [VacantDistrictRecord.model_validate(d) for d in raw["districts"]]

        source = SourceInfo(
            name="MA GIS -- Vacant Districts GC194",
            url=(
                "https://s3.us-east-1.amazonaws.com/download.massgis.digital.mass.gov"
                "/shapefiles/state/"
            ),
            description=(
                "Districts present in MA GIS HOUSE2021/SENATE2021 shapefiles "
                "with no active legislator in GC194."
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for r in records:
            name = normalize_district(r.name)
            obs[InternalMetric.DISTRICT_AXIS].append(
                RawObservation(axis_values={Axis.DISTRICT: name}, value=name)
            )
            obs[SharedMetric.CHAMBER].append(
                RawObservation(axis_values={Axis.DISTRICT: name}, value=r.chamber)
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
