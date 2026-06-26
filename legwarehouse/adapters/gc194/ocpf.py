"""
Adapter for OCPF (Office of Campaign and Political Finance) candidate filings.

Produces:
  - legislator-axis observations (receipts, expenditures, cash on hand) for
    filers matched to a known legislator by name. Unmatched challengers are
    logged as skipped by the ingest layer's axis resolution.
  - district-axis observations (total receipts, total expenditures, challenger
    count) aggregated across all candidates in each district.
"""

import csv
from collections import defaultdict
from pathlib import Path
from typing import Any, ClassVar

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_district, normalize_legislator
from ...metrics import OcpfMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

SESSION = 194


def _parse_dollars(value: str) -> float:
    return float(value.replace("$", "").replace(",", ""))


_ORDINAL_TO_WORD = {"1st": "First", "2nd": "Second", "3rd": "Third", "4th": "Fourth"}

_GENERATIONAL_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v", "2nd", "3rd", "4th"}

# Common English nickname -> formal first name. Applied after reordering so that
# OCPF filers who register under a nickname still match the warehouse formal name.
_NICKNAME_TO_FORMAL = {
    "Al": "Albert",
    "Ben": "Benjamin",
    "Bill": "William",
    "Bob": "Robert",
    "Charlie": "Charles",
    "Chuck": "Charles",
    "Chris": "Christopher",
    "Dan": "Daniel",
    "Dave": "David",
    "Dick": "Richard",
    "Ed": "Edward",
    "Jack": "John",
    "Jeff": "Jeffrey",
    "Jim": "James",
    "Joe": "Joseph",
    "Jon": "Jonathan",
    "Kate": "Katherine",
    "Kathy": "Katherine",
    "Liz": "Elizabeth",
    "Matt": "Matthew",
    "Meg": "Margaret",
    "Mike": "Michael",
    "Nick": "Nicholas",
    "Pat": "Patrick",
    "Peg": "Margaret",
    "Rick": "Richard",
    "Rob": "Robert",
    "Steve": "Stephen",
    "Tim": "Timothy",
    "Tom": "Thomas",
    "Tony": "Anthony",
    "Will": "William",
}


def _reorder_name(filer: str) -> str:
    """Convert OCPF 'Last, First M.' format to 'First Last', stripping middle names."""
    parts = filer.split(",", 1)
    if len(parts) == 2:
        full = f"{parts[1].strip()} {parts[0].strip()}"
    else:
        full = filer
    tokens = full.split()
    # Drop trailing generational suffixes ("Jr.", "III", etc.) before extracting last name.
    while tokens and tokens[-1].lower().rstrip(".") in _GENERATIONAL_SUFFIXES:
        tokens.pop()
    if len(tokens) <= 2:
        first = _NICKNAME_TO_FORMAL.get(tokens[0], tokens[0]) if tokens else ""
        return f"{first} {tokens[-1]}" if len(tokens) == 2 else first
    # If the first token is an initial (e.g. "J."), treat the second as the first name.
    first = tokens[1] if len(tokens[0].rstrip(".")) == 1 else tokens[0]
    first = _NICKNAME_TO_FORMAL.get(first, first)
    return f"{first} {tokens[-1]}"


def _normalize_office(office: str) -> str:
    name = office.replace("&", "and")
    tokens = name.split()
    if len(tokens) == 2 and tokens[1].lower() == "district":
        # OCPF omits the county for Suffolk House seats ("1st District" = "1st Suffolk").
        tokens[1] = "Suffolk"
        name = " ".join(tokens)
    elif len(tokens) >= 2 and tokens[0].lower() in _ORDINAL_TO_WORD and "and" in name.lower():
        # Multi-county Senate districts store word-form ordinals; OCPF uses numeric.
        tokens[0] = _ORDINAL_TO_WORD[tokens[0].lower()]
        name = " ".join(tokens)
    return normalize_district(name)


_LEGISLATOR_DATASETS = (
    DatasetDeclaration(
        metric_name=OcpfMetric.RECEIPTS,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total receipts from OCPF filing (matched legislators only)",
    ),
    DatasetDeclaration(
        metric_name=OcpfMetric.EXPENDITURES,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total expenditures from OCPF filing (matched legislators only)",
    ),
    DatasetDeclaration(
        metric_name=OcpfMetric.CASH_ON_HAND,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Current cash on hand from OCPF filing (matched legislators only)",
    ),
)

_DISTRICT_DATASETS = (
    DatasetDeclaration(
        metric_name=OcpfMetric.DISTRICT_TOTAL_RECEIPTS,
        axis_affinity=(Axis.SESSION, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total receipts across all candidates in the district",
    ),
    DatasetDeclaration(
        metric_name=OcpfMetric.DISTRICT_TOTAL_EXPENDITURES,
        axis_affinity=(Axis.SESSION, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total expenditures across all candidates in the district",
    ),
    DatasetDeclaration(
        metric_name=OcpfMetric.CHALLENGER_COUNT,
        axis_affinity=(Axis.SESSION, Axis.DISTRICT),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Net challengers per district (total candidates minus one for the incumbent)",
    ),
)

_ALL_DATASETS = _LEGISLATOR_DATASETS + _DISTRICT_DATASETS


class OcpfAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return _ALL_DATASETS

    def extract(self, raw_data: Any) -> AdapterOutput:
        """raw_data: path to the gc194/ directory or a specific ocpf-data-*.csv file."""
        path = Path(raw_data)
        if path.is_dir():
            candidates = sorted(path.glob("ocpf-data-*.csv"), key=lambda p: p.stat().st_mtime)
            if not candidates:
                raise FileNotFoundError(f"No ocpf-data-*.csv found in {path}")
            path = candidates[-1]

        source = SourceInfo(
            name="MA OCPF -- Campaign Finance Summary",
            url="https://www.ocpf.us/Reports/SearchItems",
            description=(
                "Candidate-level campaign finance filings from the MA Office of Campaign "
                "and Political Finance for the 194th General Court election cycle."
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        district_receipts: dict[str, float] = defaultdict(float)
        district_expenditures: dict[str, float] = defaultdict(float)
        district_candidate_count: dict[str, int] = defaultdict(int)

        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                district = _normalize_office(row["Office Sought"])
                receipts = _parse_dollars(row["Receipts"])
                expenditures = _parse_dollars(row["Expenditures"])
                cash_on_hand = _parse_dollars(row["Current Cash On Hand"])

                district_receipts[district] += receipts
                district_expenditures[district] += expenditures
                district_candidate_count[district] += 1

                leg_name = normalize_legislator(_reorder_name(row["Filer"]))
                leg_axes: dict[str, str | int] = {
                    Axis.SESSION: SESSION,
                    Axis.LEGISLATOR: leg_name,
                    Axis.DISTRICT: district,
                }
                obs[OcpfMetric.RECEIPTS].append(RawObservation(axis_values=leg_axes, value=str(receipts)))
                obs[OcpfMetric.EXPENDITURES].append(RawObservation(axis_values=leg_axes, value=str(expenditures)))
                obs[OcpfMetric.CASH_ON_HAND].append(RawObservation(axis_values=leg_axes, value=str(cash_on_hand)))

        for district, total_receipts in district_receipts.items():
            d_axes: dict[str, str | int] = {Axis.SESSION: SESSION, Axis.DISTRICT: district}
            obs[OcpfMetric.DISTRICT_TOTAL_RECEIPTS].append(
                RawObservation(axis_values=d_axes, value=str(total_receipts))
            )
            obs[OcpfMetric.DISTRICT_TOTAL_EXPENDITURES].append(
                RawObservation(axis_values=d_axes, value=str(district_expenditures[district]))
            )
            obs[OcpfMetric.CHALLENGER_COUNT].append(
                RawObservation(axis_values=d_axes, value=str(max(0, district_candidate_count[district] - 1)))
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
