"""
Fetch committee listings for the MA 194th General Court and write the
canonical artifact to data/gc194/committees.json.

This is a one-time acquisition script -- run it to capture the current
session's committees, then commit the artifact. The warehouse adapter
reads the static file; it does not hit the network at ingest time.

Usage:
    uv run --extra fetch python scripts/fetch_committees.py
"""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://malegislature.gov"
SESSION = 194
OUT_PATH = Path(__file__).parent.parent / "data" / "gc194" / "committees.json"

LISTING_PATHS: dict[str, str] = {
    "Joint":  "/Committees/Joint",
    "House":  "/Committees/House",
    "Senate": "/Committees/Senate",
}

# Matches both URL styles the site uses:
#   /Committees/Detail/J33   /Committees/Joint/J14   etc.
# Normalised to /Committees/Detail/<id> in the output.
_DETAIL_RE = re.compile(
    r"/Committees/(?:Detail|Joint|House|Senate)/([JHS]\d+)", re.IGNORECASE
)

_HEADERS = {
    "User-Agent": (
        "ma-legislative-warehouse/0.1 (public legislative data research; "
        "contact: arbowl@tutanota.com)"
    )
}


def _fetch(session: requests.Session, url: str) -> BeautifulSoup:
    resp = session.get(url, timeout=20, headers=_HEADERS)
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def _extract(soup: BeautifulSoup, chamber: str) -> list[dict]:
    seen: set[str] = set()
    committees: list[dict] = []
    for a in soup.find_all("a", href=True):
        m = _DETAIL_RE.search(a["href"])
        if not m:
            continue
        cid = m.group(1).upper()
        if cid in seen:
            continue
        seen.add(cid)
        name = " ".join(a.get_text(strip=True).split())
        if not name:
            continue
        committees.append({
            "id": cid,
            "name": name,
            "chamber": chamber,
            "url": urljoin(BASE_URL, f"/Committees/Detail/{cid}"),
        })
    return committees


def main() -> None:
    print(f"Fetching committees for GC {SESSION}...")
    all_committees: list[dict] = []

    with requests.Session() as s:
        for chamber, path in LISTING_PATHS.items():
            url = urljoin(BASE_URL, path)
            print(f"  {chamber}: {url}")
            soup = _fetch(s, url)
            found = _extract(soup, chamber)
            print(f"    {len(found)} committees found")
            all_committees.extend(found)
            time.sleep(0.5)

    all_committees.sort(key=lambda c: (c["chamber"], c["name"], c["id"]))

    artifact = {
        "session": SESSION,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "committees": all_committees,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(f"\nWrote {len(all_committees)} committees -> {OUT_PATH}")


if __name__ == "__main__":
    main()
