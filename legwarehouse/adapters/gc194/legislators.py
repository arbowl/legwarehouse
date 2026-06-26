"""
Adapter for the MA Legislature API member roster (members.json).

This adapter is axis-defining: it establishes the legislator and district
dimension tables for GC 194 and populates legislator_terms.

District properties (chamber, distance) are stored on the district axis
rather than the legislator axis -- they are geographic properties of the
district, not of the individual legislator.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_district, normalize_legislator, normalize_member_id
from ...metrics import DistrictMetric, InternalMetric, LegislatorMetric, SharedMetric
from ...types import Axis, DatasetType

SESSION = 194  # 194th General Court, 2025-2026

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"


class Member(BaseModel):
    """Boundary model -- validates the shape of one record from members.json."""

    model_config = ConfigDict(frozen=True)

    chamber: str
    district: str
    member_id: str
    name: str
    party: str | None = None
    distance_miles_from_state_house: float | None = None


class MembersJsonAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "members.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.LEGISLATOR_AXIS,
                axis_affinity=(Axis.LEGISLATOR,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Defines legislator dimension entries for GC194",
            ),
            DatasetDeclaration(
                metric_name=InternalMetric.DISTRICT_AXIS,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Defines district dimension entries for GC194",
            ),
            DatasetDeclaration(
                metric_name=InternalMetric.LEGISLATOR_TERM,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.DISTRICT),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Legislator-session-district assignments for GC194",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.PARTY,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Party affiliation (D/R/…) by legislator and session",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.MEMBER_ID,
                axis_affinity=(Axis.LEGISLATOR,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Stable API member code (e.g. MJB0)",
            ),
            DatasetDeclaration(
                metric_name=SharedMetric.CHAMBER,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Chamber this district belongs to (House/Senate)",
            ),
            DatasetDeclaration(
                metric_name=DistrictMetric.DISTANCE_MILES_FROM_STATE_HOUSE,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Miles from district centroid to State House",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to members.json.
        """
        raw = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        members = [Member.model_validate(m) for m in raw["members"]]

        source = SourceInfo(
            name="MA Legislature API -- GC194 Member Roster",
            url="https://malegislature.gov/api",
            description="Official member roster for the 194th General Court (2025-2026)",
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for m in members:
            name = normalize_legislator(m.name)
            district = normalize_district(m.district)
            chamber = m.chamber.title()  # "house" -> "House", "senate" -> "Senate"

            obs[InternalMetric.LEGISLATOR_AXIS].append(
                RawObservation(axis_values={Axis.LEGISLATOR: name}, value=name)
            )
            obs[InternalMetric.DISTRICT_AXIS].append(
                RawObservation(axis_values={Axis.DISTRICT: district}, value=district)
            )
            obs[InternalMetric.LEGISLATOR_TERM].append(
                RawObservation(
                    axis_values={
                        Axis.SESSION: SESSION,
                        Axis.LEGISLATOR: name,
                        Axis.DISTRICT: district,
                    },
                    value=chamber,
                )
            )
            obs[LegislatorMetric.PARTY].append(
                RawObservation(
                    axis_values={Axis.SESSION: SESSION, Axis.LEGISLATOR: name},
                    value=m.party if m.party is not None else "U",
                )
            )
            obs[LegislatorMetric.MEMBER_ID].append(
                RawObservation(
                    axis_values={Axis.LEGISLATOR: name},
                    value=normalize_member_id(m.member_id),
                )
            )
            obs[SharedMetric.CHAMBER].append(
                RawObservation(
                    axis_values={Axis.DISTRICT: district},
                    value=chamber,
                )
            )
            if m.distance_miles_from_state_house is not None:
                obs[DistrictMetric.DISTANCE_MILES_FROM_STATE_HOUSE].append(
                    RawObservation(
                        axis_values={Axis.DISTRICT: district},
                        value=str(m.distance_miles_from_state_house),
                    )
                )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
