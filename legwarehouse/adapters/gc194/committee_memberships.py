"""
Adapter for the per-legislator committee membership artifact
(committee_memberships.json).

Purely axis-populating: legislators, committees, and sessions must all
exist before this adapter runs. Populates:
  - committee_memberships junction table (InternalMetric.COMMITTEE_MEMBERSHIP)
  - committee_role observations (Chair, Vice Chair, Ranking Minority, Member, …)

Normalization contract:
  Legislator names and committee names are normalized via normalize.py
  before axis resolution. The same normalization must have been applied
  when the legislators and committees dimensions were originally defined.
"""

import json
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_committee, normalize_legislator
from ...metrics import CommitteeMetric, InternalMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

SESSION = 194


class MembershipRecord(BaseModel):
    """Boundary model -- validates one record from committee_memberships.json."""

    model_config = ConfigDict(frozen=True)

    member_id: str
    legislator_name: str
    committee_code: str
    committee_name: str
    role: str


class CommitteeMembershipsAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "committee_memberships.json"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.COMMITTEE_MEMBERSHIP,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.COMMITTEE),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Legislator-committee-session assignments for GC194",
            ),
            DatasetDeclaration(
                metric_name=CommitteeMetric.COMMITTEE_ROLE,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.COMMITTEE),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Role on committee (Chair/Vice Chair/Ranking Minority/Member/…)",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to committee_memberships.json.
        """
        raw = json.loads(Path(raw_data).read_text(encoding="utf-8"))
        records = [MembershipRecord.model_validate(r) for r in raw["memberships"]]

        source = SourceInfo(
            name="MA Legislature Website -- GC194 Committee Memberships",
            url="https://malegislature.gov/Legislators/Profile",
            description=(
                "Per-legislator committee assignments for the 194th General Court "
                "scraped from malegislature.gov/Legislators/Profile/{id}/Committees"
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for r in records:
            legislator = normalize_legislator(r.legislator_name)
            committee = normalize_committee(r.committee_name)
            axes = {
                Axis.SESSION: SESSION,
                Axis.LEGISLATOR: legislator,
                Axis.COMMITTEE: committee,
            }

            obs[InternalMetric.COMMITTEE_MEMBERSHIP].append(
                RawObservation(axis_values=axes, value="_relation")
            )
            obs[CommitteeMetric.COMMITTEE_ROLE].append(
                RawObservation(axis_values=axes, value=r.role)
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
