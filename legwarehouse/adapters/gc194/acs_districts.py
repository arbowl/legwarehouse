"""
Adapter for ACS 5-Year Estimates district demographics (acs_districts.json).

Source: US Census Bureau ACS 2024 (vintage aligns with GC194, 2025-2026).
Covers MA House (lower chamber) districts only.

Axis-populating: districts must already exist (from MembersJsonAdapter).
"""

import json
import re
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_district
from ...metrics import DistrictMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

_CENSUS_NAME_RE = re.compile(r"^(.+?)\s+District\s+\(\d{4}\);\s+Massachusetts$")

_NAME_OVERRIDES: dict[str, str] = {
    "Barnstable-Dukes-Nantucket": "Barnstable, Dukes and Nantucket",
}


def _parse_district_name(census_name: str) -> str | None:
    """Return canonical district name, or None for Census placeholder rows."""
    m = _CENSUS_NAME_RE.match(census_name)
    if not m:
        return None
    raw = m.group(1)
    raw = _NAME_OVERRIDES.get(raw, raw)
    return normalize_district(raw)


class _AcsRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    NAME: str
    B19013_001E: str
    B01002_001E: str
    B01003_001E: str
    B15003_022E: str
    B03002_003E: str
    B08303_001E: str


class _AcsArtifact(BaseModel):
    model_config = ConfigDict(frozen=True)

    session: int
    vintage: int
    records: list[_AcsRecord]


_DATASETS = (
    DatasetDeclaration(
        metric_name=DistrictMetric.MEDIAN_HOUSEHOLD_INCOME,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Median household income (ACS 2024 5-year estimate)",
    ),
    DatasetDeclaration(
        metric_name=DistrictMetric.MEDIAN_AGE,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Median age (ACS 2024 5-year estimate)",
    ),
    DatasetDeclaration(
        metric_name=DistrictMetric.TOTAL_POPULATION,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total population (ACS 2024 5-year estimate)",
    ),
    DatasetDeclaration(
        metric_name=DistrictMetric.BACHELORS_DEGREE_HOLDERS,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Count of bachelor's degree holders age 25+ (ACS 2024 5-year estimate)",
    ),
    DatasetDeclaration(
        metric_name=DistrictMetric.NON_HISPANIC_WHITE_POPULATION,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Non-Hispanic white population count (ACS 2024 5-year estimate)",
    ),
    DatasetDeclaration(
        metric_name=DistrictMetric.TOTAL_COMMUTERS,
        axis_affinity=(Axis.DISTRICT,),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Workers 16+ who commute (proxy for commuter district character, ACS 2024 5-year estimate)",
    ),
)

_METRIC_FIELD_MAP: list[tuple[str, str]] = [
    (DistrictMetric.MEDIAN_HOUSEHOLD_INCOME, "B19013_001E"),
    (DistrictMetric.MEDIAN_AGE, "B01002_001E"),
    (DistrictMetric.TOTAL_POPULATION, "B01003_001E"),
    (DistrictMetric.BACHELORS_DEGREE_HOLDERS, "B15003_022E"),
    (DistrictMetric.NON_HISPANIC_WHITE_POPULATION, "B03002_003E"),
    (DistrictMetric.TOTAL_COMMUTERS, "B08303_001E"),
]


class AcsDistrictsAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "acs_districts.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return _DATASETS

    def extract(self, raw_data: Any) -> AdapterOutput:
        """raw_data: path (str or Path) to acs_districts.json."""
        raw_dict = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        artifact = _AcsArtifact.model_validate(raw_dict)

        source = SourceInfo(
            name="US Census Bureau -- ACS 5-Year Estimates (2024), MA House Districts",
            url="https://api.census.gov/data/2024/acs/acs5",
            description=(
                "ACS 2024 5-year district-level demographics for MA House (lower chamber) "
                "districts. Vintage aligns with the 194th General Court (2025-2026)."
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for record in artifact.records:
            district = _parse_district_name(record.NAME)
            if district is None:
                continue
            axes = {Axis.DISTRICT: district}
            field_values = record.model_dump()
            for metric, field in _METRIC_FIELD_MAP:
                obs[metric].append(RawObservation(axis_values=axes, value=field_values[field]))

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
