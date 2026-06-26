"""
Adapter for district geographic centroid data (district_centroids.json).

Source: MA GIS shapefiles (SENATE2021.zip / HOUSE2021.zip) via
  https://s3.us-east-1.amazonaws.com/download.massgis.digital.mass.gov/

Purely axis-populating: districts must already exist (from MembersJsonAdapter)
before this adapter runs. Stores lat_centroid and lon_centroid as observations
on the district axis.

Key-format differences between chambers:
  House:  COUNTY_CODE + zero-padded number  (e.g. "SUFFOLK11", "MIDDLE02")
  Senate: natural district name             (e.g. "First Suffolk")
Both are resolved via centroid_key_to_district_name() -> normalize_district().
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import centroid_key_to_district_name, normalize_district
from ...metrics import DistrictMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class DistrictCentroidsFile(BaseModel):
    """Boundary model -- validates the top-level structure of district_centroids.json."""

    model_config = ConfigDict(frozen=True)

    House: dict[str, list[float]]
    Senate: dict[str, list[float]]


@dataclass(frozen=True)
class _CentroidRecord:
    district_name: str  # canonical form, ready for axis lookup
    lat: float
    lon: float


def _parse_records(raw: DistrictCentroidsFile) -> list[_CentroidRecord]:
    records: list[_CentroidRecord] = []
    for chamber, entries in (("House", raw.House), ("Senate", raw.Senate)):
        for key, coords in entries.items():
            raw_name = centroid_key_to_district_name(chamber, key)
            district_name = normalize_district(raw_name)
            records.append(_CentroidRecord(
                district_name=district_name,
                lat=coords[0],
                lon=coords[1],
            ))
    return records


class DistrictCentroidsAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "district_centroids.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=DistrictMetric.LAT_CENTROID,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Latitude of district centroid (WGS84)",
            ),
            DatasetDeclaration(
                metric_name=DistrictMetric.LON_CENTROID,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Longitude of district centroid (WGS84)",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to district_centroids.json.
        """
        raw_dict = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        centroid_file = DistrictCentroidsFile.model_validate(raw_dict)
        records = _parse_records(centroid_file)

        source = SourceInfo(
            name="MA GIS -- District Centroids (2021 redistricting)",
            url=(
                "https://s3.us-east-1.amazonaws.com/download.massgis.digital.mass.gov"
                "/shapefiles/state/"
            ),
            description=(
                "Geographic centroids derived from MA GIS SENATE2021 and HOUSE2021 "
                "shapefiles. Reflects 2021 redistricting boundaries."
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for r in records:
            axes = {Axis.DISTRICT: r.district_name}
            obs[DistrictMetric.LAT_CENTROID].append(
                RawObservation(axis_values=axes, value=str(r.lat))
            )
            obs[DistrictMetric.LON_CENTROID].append(
                RawObservation(axis_values=axes, value=str(r.lon))
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
