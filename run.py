"""
Pipeline entry point -- builds warehouse.duckdb from source data.

    uv run python run.py
    uv run python run.py --db path/to/output.duckdb
"""

import argparse
from collections.abc import Callable
from pathlib import Path

from legwarehouse.adapter import BaseAdapter
from legwarehouse.adapters.gc194.acs_districts import AcsDistrictsAdapter
from legwarehouse.adapters.gc194.ballotpedia import BallotpediaAdapter
from legwarehouse.adapters.gc194.committee_memberships import CommitteeMembershipsAdapter
from legwarehouse.adapters.gc194.committees import CommitteesJsonAdapter
from legwarehouse.adapters.gc194.compensation import CompensationAdapter
from legwarehouse.adapters.gc194.earmarks import EarmarksAdapter
from legwarehouse.adapters.gc194.bill_history import BillHistoryAdapter
from legwarehouse.adapters.gc194.compliance import ComplianceAdapter
from legwarehouse.adapters.gc194.district_centroids import DistrictCentroidsAdapter
from legwarehouse.adapters.gc194.distance_exceptions import DistanceExceptionsAdapter
from legwarehouse.adapters.gc194.legislators import MembersJsonAdapter
from legwarehouse.adapters.gc194.ocpf import OcpfAdapter
from legwarehouse.adapters.gc194.roll_calls import RollCallPdfAdapter
from legwarehouse.adapters.gc194.vacant_districts import VacantDistrictsAdapter
from legwarehouse.adapters.wikipedia_legislators import WikipediaLegislatorsAdapter
from legwarehouse.db import bootstrap, get_connection
from legwarehouse.pipeline import sort_pipeline

from legwarehouse.models import IngestReport
from legwarehouse.seed import seed_sessions

REPORT_ERRORS = False
DB_DEFAULT = Path("warehouse.duckdb")
PIPELINE: list[tuple[BaseAdapter, Callable]] = [
    # (MembersJsonAdapter(), MembersJsonAdapter.DEFAULT_PATH),
    # (BallotpediaAdapter(), BallotpediaAdapter.DEFAULT_PATH),
    # (CompensationAdapter(), CompensationAdapter.DEFAULT_PATH),
    # (EarmarksAdapter(), EarmarksAdapter.DEFAULT_PATH),
    # (DistanceExceptionsAdapter(), DistanceExceptionsAdapter.DEFAULT_PATH),
    # (CommitteesJsonAdapter(), CommitteesJsonAdapter.DEFAULT_PATH),
    # (CommitteeMembershipsAdapter(), CommitteeMembershipsAdapter.DEFAULT_PATH),
    # (VacantDistrictsAdapter(), VacantDistrictsAdapter.DEFAULT_PATH),
    # (DistrictCentroidsAdapter(), DistrictCentroidsAdapter.DEFAULT_PATH),
    # (AcsDistrictsAdapter(), AcsDistrictsAdapter.DEFAULT_PATH),
    # (ComplianceAdapter(), ComplianceAdapter.DEFAULT_PATH),
    # (BillHistoryAdapter(), BillHistoryAdapter.DEFAULT_PATH),
    # (OcpfAdapter(), OcpfAdapter.DEFAULT_PATH),
    # (RollCallPdfAdapter(), Path("data/gc194/combined2025_RollCalls.pdf")),
    # (RollCallPdfAdapter(), Path("data/gc194/combined2026_RollCalls.pdf")),
    (WikipediaLegislatorsAdapter(190), WikipediaLegislatorsAdapter.default_path(190)),
    (WikipediaLegislatorsAdapter(191), WikipediaLegislatorsAdapter.default_path(191)),
    (WikipediaLegislatorsAdapter(192), WikipediaLegislatorsAdapter.default_path(192)),
    (WikipediaLegislatorsAdapter(193), WikipediaLegislatorsAdapter.default_path(193)),
    (WikipediaLegislatorsAdapter(194), WikipediaLegislatorsAdapter.default_path(194)),
]


def _print_report(report: IngestReport) -> None:
    for metric, inserted in report.rows_inserted.items():
        skipped = report.rows_skipped.get(metric, 0)
        skip_str = f"  {skipped} skipped" if skipped else ""
        print(f"    {metric:<40} {inserted:>4} rows{skip_str}")
    if report.errors and REPORT_ERRORS:
        print(f"  ! {len(report.errors)} error(s):")
        for err in report.errors:
            print(f"      {err}")


def run(db_path: Path) -> None:
    print(f"db: {db_path}")

    conn = get_connection(str(db_path))
    bootstrap(conn)
    print("  schema ready")

    seed_sessions(conn)
    session_count = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    print(f"  {session_count} sessions seeded")

    for adapter, path in sort_pipeline(PIPELINE):
        print(f"\n  {adapter.__class__.__name__}")
        _print_report(adapter.ingest(conn, path))

    conn.close()
    size_kb = db_path.stat().st_size // 1024
    print(f"\nDone. {db_path} ({size_kb} KB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the legislative data warehouse.")
    parser.add_argument(
        "--db",
        type=Path,
        default=DB_DEFAULT,
        help=f"Output DuckDB path (default: {DB_DEFAULT})",
    )
    run(parser.parse_args().db)
