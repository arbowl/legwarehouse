"""
Fetch ACS 5-Year Estimates district demographics from the US Census Bureau API
and write the artifact to data/gc194/acs_districts.json.

Covers all MA House (lower chamber) districts. ACS 2024 vintage aligns with
the 194th General Court (2025-2026).

Usage:
    uv run --extra fetch python scripts/fetch_acs_districts.py
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

VINTAGE = 2024
SESSION = 194
STATE_FIPS = "25"

FIELDS = [
    "NAME",
    "B19013_001E",
    "B01002_001E",
    "B01003_001E",
    "B15003_022E",
    "B03002_003E",
    "B08303_001E",
]

FIELD_LABELS = {
    "B19013_001E": "median_household_income",
    "B01002_001E": "median_age",
    "B01003_001E": "total_population",
    "B15003_022E": "bachelors_degree_holders",
    "B03002_003E": "non_hispanic_white_population",
    "B08303_001E": "total_commuters",
}

_ENV_PATH = Path(__file__).parent.parent / ".env"
OUT_PATH = Path(__file__).parent.parent / "data" / "gc194" / "acs_districts.json"


def _load_census_key() -> str:
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        if line.startswith("CENSUS_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("CENSUS_KEY not found in .env")


def main() -> None:
    key = _load_census_key()

    params = {
        "get": ",".join(FIELDS),
        "for": "state legislative district (lower chamber):*",
        "in": f"state:{STATE_FIPS}",
        "key": key,
    }
    base_url = f"https://api.census.gov/data/{VINTAGE}/acs/acs5"
    url = f"{base_url}?{urlencode(params)}"

    print(f"Fetching ACS {VINTAGE} district demographics (state={STATE_FIPS})...")
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()

    headers, *rows = resp.json()
    records = [dict(zip(headers, row)) for row in rows]

    artifact = {
        "session": SESSION,
        "vintage": VINTAGE,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "field_labels": FIELD_LABELS,
        "records": records,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(f"Wrote {len(records)} district records -> {OUT_PATH}")


if __name__ == "__main__":
    main()
