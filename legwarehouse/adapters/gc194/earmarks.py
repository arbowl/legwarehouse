"""
Adapter for legislator budget earmarks in data/gc194/legislator-earmarks.csv.

Produces per-legislator aggregations for the 194th session:
  - total earmark requests submitted
  - total earmarks passed
  - total dollars requested
  - total dollars received
"""

import csv
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, ClassVar

from ...adapter import BaseAdapter
from ...models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ...normalize import normalize_legislator
from ...metrics import EarmarkMetric
from ...types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

SESSION = 194

# Matches suffix tokens embedded mid-name: "Last, Jr., First" or "Last Jr., First"
_EMBEDDED_SUFFIX_RE = re.compile(
    r",?\s*(jr\.?|sr\.?|ii|iii|iv|v|2nd|3rd|4th)\s*,",
    re.IGNORECASE,
)

# Informal first names as used in the earmarks CSV -> formal first names in the warehouse.
_NICKNAME_TO_FORMAL = {
    "Bill": "William",
    "Brad": "Bradley",
    "Chris": "Christopher",
    "Dan": "Daniel",
    "Dave": "David",
    "Donnie": "Donald",
    "Jeff": "Jeffrey",
    "Jenny": "Jennifer",
    "Jim": "James",
    "Kathy": "Kathleen",
    "Ken": "Kenneth",
    "Meg": "Meghan",
    "Pat": "Patricia",
    "Rich": "Richard",
    "Sam": "Samuel",
    "Ted": "Edward",
    "Tom": "Thomas",
}

# Applied after nickname expansion and normalize_legislator for cases that
# can't be resolved by the nickname table alone.
_NAME_OVERRIDES = {
    "Adrienne Ramos": "Adrianne Ramos",
    "Andy Vargas": "Andres Vargas",
    "Daniel Sena": "Danillo Sena",
    "Jennifer Armini": "Jennifer Balinsky Armini",
    "R Wells": "Richard Wells",
    "Samuel Montano": "Samantha Montano",
}


def _parse_dollars(value: str) -> int:
    cleaned = value.strip().lstrip("$").replace(",", "")
    if not cleaned:
        return 0
    try:
        return int(float(cleaned))
    except ValueError:
        return 0


def _normalize_name(raw: str) -> str:
    """
    Convert CSV 'Last, First' format to the canonical legislator name used in the warehouse.

    Handles:
    - Embedded suffixes: 'Puppolo, Jr., Angelo' -> 'Angelo Puppolo'
    - Informal first names: 'Jim' -> 'James', 'Dan' -> 'Daniel', etc.
    - Explicit post-normalization overrides for non-standard cases.
    """
    # Strip embedded suffixes (e.g., ", Jr.,") before splitting on first comma
    cleaned = _EMBEDDED_SUFFIX_RE.sub(",", raw)
    cleaned = re.sub(r",+", ",", cleaned).strip(",")

    parts = cleaned.split(",", 1)
    if len(parts) == 2:
        first, last = parts[1].strip(), parts[0].strip()
    else:
        first, last = cleaned.strip(), ""

    tokens = first.split()
    if tokens:
        tokens[0] = _NICKNAME_TO_FORMAL.get(tokens[0], tokens[0])
    expanded = " ".join(tokens)

    name = normalize_legislator(f"{expanded} {last}".strip() if last else expanded)
    return _NAME_OVERRIDES.get(name, name)


_DATASETS = (
    DatasetDeclaration(
        metric_name=EarmarkMetric.EARMARK_COUNT,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Number of budget earmarks requested by the legislator in GC194",
    ),
    DatasetDeclaration(
        metric_name=EarmarkMetric.EARMARK_PASSED_COUNT,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Number of budget earmarks that passed for the legislator in GC194",
    ),
    DatasetDeclaration(
        metric_name=EarmarkMetric.EARMARK_REQUESTED_TOTAL,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total dollars requested in earmarks by the legislator in GC194",
    ),
    DatasetDeclaration(
        metric_name=EarmarkMetric.EARMARK_RECEIVED_TOTAL,
        axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
        dataset_type=DatasetType.AXIS_POPULATING,
        description="Total dollars received via earmarks by the legislator in GC194",
    ),
)


class EarmarksAdapter(BaseAdapter):
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "legislator-earmarks.csv"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return _DATASETS

    def extract(self, raw_data: Any) -> AdapterOutput:
        """raw_data: path to legislator-earmarks.csv."""
        path = Path(raw_data)

        source = SourceInfo(
            name="MA Legislature GC194 -- Budget Earmarks",
            description=(
                "Per-legislator budget earmark requests and outcomes for the "
                "194th General Court (2025-2026)."
            ),
        )

        count: dict[str, int] = defaultdict(int)
        passed: dict[str, int] = defaultdict(int)
        requested: dict[str, int] = defaultdict(int)
        received: dict[str, int] = defaultdict(int)

        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                name = _normalize_name(row["LEGISLATOR"])
                count[name] += 1
                if row["PASSED?"].strip().upper() == "Y":
                    passed[name] += 1
                requested[name] += _parse_dollars(row["REQUESTED AMOUNT"])
                received[name] += _parse_dollars(row["RECEIVED AMOUNT"])

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}

        for name in count:
            ax: dict[str, str | int] = {Axis.SESSION: SESSION, Axis.LEGISLATOR: name}
            obs[EarmarkMetric.EARMARK_COUNT].append(RawObservation(axis_values=ax, value=str(count[name])))
            obs[EarmarkMetric.EARMARK_PASSED_COUNT].append(RawObservation(axis_values=ax, value=str(passed[name])))
            obs[EarmarkMetric.EARMARK_REQUESTED_TOTAL].append(RawObservation(axis_values=ax, value=str(requested[name])))
            obs[EarmarkMetric.EARMARK_RECEIVED_TOTAL].append(RawObservation(axis_values=ax, value=str(received[name])))

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
