"""
Adapter for per-committee compliance artifacts in data/gc194/compliance/.

Reads all basic_*.json files. Each file covers one committee (the committee
code is the filename stem suffix, e.g. basic_J10.json -> J10). Resolves
committee names via committees.json in the parent directory.

Defines the bills dimension (BILL_AXIS), populates the committee_bills
junction table, and stores bill title and URL as bill-axis observations.
"""

import json
import re
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_bill_id, normalize_committee
from ...metrics import BillMetric, InternalMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"
_FILENAME_RE = re.compile(r"^basic_([A-Z0-9]+)\.json$", re.IGNORECASE)

SESSION = 194


class BillRecord(BaseModel):
    """Boundary model for one bill entry in a compliance JSON file."""

    model_config = ConfigDict(frozen=True)

    bill_id: str
    bill_title: str | None = None
    bill_url: str | None = None


class ComplianceAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "compliance"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.BILL_AXIS,
                axis_affinity=(Axis.BILL,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description="Defines bill dimension entries for GC194",
            ),
            DatasetDeclaration(
                metric_name=InternalMetric.COMMITTEE_BILL,
                axis_affinity=(Axis.SESSION, Axis.COMMITTEE, Axis.BILL),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Bills assigned to each committee in GC194",
            ),
            DatasetDeclaration(
                metric_name=BillMetric.BILL_TITLE,
                axis_affinity=(Axis.BILL,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="Bill title",
            ),
            DatasetDeclaration(
                metric_name=BillMetric.BILL_URL,
                axis_affinity=(Axis.BILL,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="URL for the bill on malegislature.gov",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        raw_data: path (str or Path) to the compliance/ directory.
        Reads committees.json from compliance_dir.parent.
        """
        compliance_dir = Path(raw_data)
        committees_raw = json.loads(
            (compliance_dir.parent / "committees.json").read_text(encoding="utf-8")
        )
        code_to_name: dict[str, str] = {
            c["id"]: normalize_committee(c["name"])
            for c in committees_raw["committees"]
        }

        source = SourceInfo(
            name="MA Legislature -- GC194 Committee Compliance Reports",
            url="https://malegislature.gov/Bills/194",
            description=(
                "Per-committee bill registry for the 194th General Court, "
                "sourced from compliance tracking artifacts"
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        seen_bills: set[str] = set()

        for filepath in sorted(compliance_dir.glob("basic_*.json")):
            m = _FILENAME_RE.match(filepath.name)
            if not m:
                continue
            committee_code = m.group(1).upper()
            committee_name = code_to_name.get(committee_code)
            if committee_name is None:
                continue

            raw = json.loads(filepath.read_text(encoding="utf-8"))
            bills = [BillRecord.model_validate(b) for b in raw.get("bills", [])]

            for bill in bills:
                bill_code = normalize_bill_id(bill.bill_id)

                if bill_code not in seen_bills:
                    seen_bills.add(bill_code)
                    obs[InternalMetric.BILL_AXIS].append(
                        RawObservation(
                            axis_values={Axis.BILL: bill_code},
                            value=bill_code,
                        )
                    )
                    if bill.bill_title:
                        obs[BillMetric.BILL_TITLE].append(
                            RawObservation(
                                axis_values={Axis.BILL: bill_code},
                                value=bill.bill_title,
                            )
                        )
                    if bill.bill_url:
                        obs[BillMetric.BILL_URL].append(
                            RawObservation(
                                axis_values={Axis.BILL: bill_code},
                                value=bill.bill_url,
                            )
                        )

                obs[InternalMetric.COMMITTEE_BILL].append(
                    RawObservation(
                        axis_values={
                            Axis.SESSION: SESSION,
                            Axis.COMMITTEE: committee_name,
                            Axis.BILL: bill_code,
                        },
                        value="",
                    )
                )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
