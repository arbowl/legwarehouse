from abc import ABC, abstractmethod
from typing import Any

import duckdb

from .models import AdapterOutput, DatasetDeclaration, IngestReport


class BaseAdapter(ABC):
    @property
    @abstractmethod
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        """Declare datasets this adapter produces, without running I/O."""
        ...

    @abstractmethod
    def extract(self, raw_data: Any) -> AdapterOutput:
        """
        Map raw input (file path, dict, DataFrame, …) to structured AdapterOutput.

        Responsibilities:
        - Declare source metadata.
        - Map each source row to RawObservation instances using self.datasets.
        - Apply source-specific cleanup (strip whitespace, fix encoding, etc.).

        Does NOT touch the database. Does NOT resolve axis values to IDs.
        """
        ...

    def ingest(self, conn: duckdb.DuckDBPyConnection, raw_data: Any) -> IngestReport:
        from .ingest import ingest as _ingest
        return _ingest(conn, self, raw_data)
