"""
Fetch per-legislator committee assignments for the MA 194th General Court.
Writes data/gc194/committee_memberships.json.

Hits https://malegislature.gov/Legislators/Profile/{member_id}/Committees
for each legislator. member_id values are used verbatim from members.json
(URL-encoded forms like L%20M0 pass through correctly as path segments).

Usage:
    uv run --extra fetch python scripts/fetch_committee_memberships.py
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
MEMBERS_PATH = Path(__file__).parent.parent / "data" / "gc194" / "members.json"
OUT_PATH = Path(__file__).parent.parent / "data" / "gc194" / "committee_memberships.json"

_COMMITTEE_CODE_RE = re.compile(r"/Committees/Detail/([JHS]\d+)", re.IGNORECASE)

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


def _parse_memberships(
    soup: BeautifulSoup, member_id: str, legislator_name: str
) -> list[dict]:
    memberships = []
    container = soup.select_one("div.membershipList ul")
    if not container:
        return memberships

    for li in container.find_all("li"):
        a = li.find("a", href=True)
        if not a:
            continue
        m = _COMMITTEE_CODE_RE.search(a["href"])
        if not m:
            continue

        committee_code = m.group(1).upper()
        committee_name = " ".join(a.get_text(strip=True).split())

        span = li.find("span")
        if span:
            role = span.get_text().strip().rstrip(",").strip()
        else:
            role = "Member"

        memberships.append({
            "member_id": member_id,
            "legislator_name": legislator_name,
            "committee_code": committee_code,
            "committee_name": committee_name,
            "role": role,
        })

    return memberships


def main() -> None:
    members = json.loads(MEMBERS_PATH.read_text(encoding="utf-8"))["members"]
    print(f"Fetching committee memberships for {len(members)} legislators...")

    all_memberships: list[dict] = []
    errors: list[str] = []

    with requests.Session() as s:
        for i, member in enumerate(members, 1):
            raw_id = member["member_id"]   # verbatim -- may be URL-encoded (L%20M0)
            name = member["name"]
            url = urljoin(BASE_URL, f"/Legislators/Profile/{raw_id}/Committees")

            try:
                soup = _fetch(s, url)
                memberships = _parse_memberships(soup, raw_id, name)
                all_memberships.extend(memberships)
                print(f"  [{i:>3}/{len(members)}] {name:<35} {len(memberships)} committees")
            except Exception as exc:
                msg = f"{name} ({raw_id}): {exc}"
                errors.append(msg)
                print(f"  [{i:>3}/{len(members)}] ERROR: {msg}")

            time.sleep(0.3)

    artifact = {
        "session": SESSION,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
        "memberships": all_memberships,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    print(f"\n{len(all_memberships)} memberships -> {OUT_PATH}")
    if errors:
        print(f"{len(errors)} errors logged in artifact.")


if __name__ == "__main__":
    main()
