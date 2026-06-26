from dataclasses import dataclass, field

from .types import DatasetType


@dataclass(frozen=True)
class SourceInfo:
    name: str
    url: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class DatasetDeclaration:
    metric_name: str          # use constants from metrics.py
    axis_affinity: tuple[str, ...]  # use Axis.* constants
    dataset_type: DatasetType
    description: str | None = None


@dataclass(frozen=True)
class RawObservation:
    axis_values: dict[str, str | int]
    value: str


@dataclass(frozen=True)
class AdapterOutput:
    source: SourceInfo
    datasets: tuple[DatasetDeclaration, ...]
    observations: dict[str, list[RawObservation]]  # keyed by metric_name


# Not frozen -- built up incrementally during ingestion, not a value object.
@dataclass
class IngestReport:
    source_id: int
    rows_inserted: dict[str, int] = field(default_factory=dict)
    rows_skipped: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
