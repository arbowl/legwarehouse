"""
Adapter for per-legislator compensation profiles in data/gc194/profiles/.

Reads all *.json files. Each file covers one legislator for the current session.
Populates four compensation metrics per legislator: total salary, stipend count,
role/leadership stipend total, and travel stipend total.
"""

import json
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel, Field

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_legislator
from ...metrics import LegislatorMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

SESSION = 194


class _StipendDetails(BaseModel):
    paid_roles: int = 0


class _CompensationComponent(BaseModel):
    label: str
    amount: int = 0
    details: _StipendDetails = Field(default_factory=_StipendDetails)


class _Compensation(BaseModel):
    total: int
    components: list[_CompensationComponent]


class _LegislatorProfile(BaseModel):
    member_id: str
    name: str
    compensation: _Compensation


class CompensationAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "profiles"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=LegislatorMetric.COMPENSATION_TOTAL,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Total annual compensation per legislator for GC194",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.COMPENSATION_STIPEND_COUNT,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Number of paid role stipends per legislator for GC194",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.COMPENSATION_STIPEND_TOTAL,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Total role/leadership stipend per legislator for GC194",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.COMPENSATION_TRAVEL_TOTAL,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Total travel stipend per legislator for GC194",
            ),
        )

    def extract(self, raw_data) -> AdapterOutput:
        """raw_data: path (str or Path) to the profiles/ directory."""
        profiles_dir = Path(raw_data)

        source = SourceInfo(
            name="MA Legislature GC194 -- Compensation Profiles",
            description="Per-legislator compensation breakdown for the 194th General Court (2025-2026)",
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for filepath in sorted(profiles_dir.glob("*.json")):
            raw = json.loads(filepath.read_text(encoding="utf-8"))
            profile = _LegislatorProfile.model_validate(raw)
            name = normalize_legislator(profile.name)

            ax = {Axis.SESSION: SESSION, Axis.LEGISLATOR: name}

            stipend_total = 0
            stipend_count = 0
            travel_total = 0

            for component in profile.compensation.components:
                if "Stipend" in component.label:
                    stipend_total = component.amount
                    stipend_count = component.details.paid_roles
                elif "Travel" in component.label:
                    travel_total = component.amount

            obs[LegislatorMetric.COMPENSATION_TOTAL].append(
                RawObservation(axis_values=ax, value=str(profile.compensation.total))
            )
            obs[LegislatorMetric.COMPENSATION_STIPEND_COUNT].append(
                RawObservation(axis_values=ax, value=str(stipend_count))
            )
            obs[LegislatorMetric.COMPENSATION_STIPEND_TOTAL].append(
                RawObservation(axis_values=ax, value=str(stipend_total))
            )
            obs[LegislatorMetric.COMPENSATION_TRAVEL_TOTAL].append(
                RawObservation(axis_values=ax, value=str(travel_total))
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
