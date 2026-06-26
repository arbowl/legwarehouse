"""
Scrape Ballotpedia for MA House Representatives and save per-legislator JSON files.

Fetches the MA House listing page, then each representative's individual page,
extracting infobox data (tenure, term end, election date, education, links, etc.).
Uses Playwright to handle Cloudflare JS challenges.

Usage:
    uv run --extra fetch python scripts/fetch_ballotpedia.py [--delay SECS]

One-time setup (install browser binaries):
    uv run --extra fetch playwright install chromium

Output: data/gc194/ballotpedia/{Slug}.json
Existing files are skipped -- rerun to fetch only missing entries.
"""

import json
import re
import time
from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from playwright.sync_api import Page, sync_playwright

LISTING_URL = "https://ballotpedia.org/Massachusetts_House_of_Representatives"
OUT_DIR = Path(__file__).parent.parent / "data" / "gc194" / "ballotpedia"

_PREDECESSOR_RE = re.compile(r"Predecessor:\s+(.+?)\s+\(([A-Z])\)$")
_KNOWN_EDUCATION_LEVELS = {"Bachelor's", "Master's", "Graduate", "Doctorate", "Professional", "Law"}
_BOLD_LABEL_KEYS = {
    "Tenure": "tenure",
    "Term ends": "term_ends",
    "Years in position": "years_in_position",
}


def _fetch(page: Page, url: str) -> BeautifulSoup:
    page.goto(url, wait_until="networkidle", timeout=30_000)
    return BeautifulSoup(page.content(), "html.parser")


def _slug_from_url(url: str) -> str:
    return url.rstrip("/").split("/")[-1]


def _parse_listing(soup: BeautifulSoup) -> list[dict]:
    table = soup.find("table", id="officeholder-table")
    if not table:
        raise ValueError("Could not find #officeholder-table on listing page")
    reps = []
    for row in table.find("tbody").find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 4:
            continue
        district_a = cells[0].find("a")
        name_a = cells[1].find("a")
        if not (district_a and name_a):
            continue
        party_classes = cells[2].get("class", [])
        party = next((c for c in party_classes if c != "partytd"), None)
        reps.append({
            "name": name_a.get_text(strip=True),
            "ballotpedia_url": name_a["href"],
            "district_label": district_a.get_text(strip=True),
            "party": party,
            "date_assumed_office": cells[3].get_text(strip=True),
        })
    return reps


def _parse_infobox(soup: BeautifulSoup) -> dict:
    infobox = soup.find("div", class_="infobox")
    if not infobox:
        return {}
    result: dict = {}

    education: list[dict] = []
    links: dict[str, str] = {}
    in_contact = False

    for row in infobox.find_all("div", class_="widget-row"):
        classes = set(row.get("class", []))
        if "value-only" in classes:
            text = row.get_text(strip=True)
            if text == "Contact":
                in_contact = True
                continue
            if in_contact and "white" in classes:
                a = row.find("a")
                if a and a.get("href"):
                    links[a.get_text(strip=True)] = a["href"]
                continue
            in_contact = False
        else:
            key_el = row.find("div", class_="widget-key")
            val_el = row.find("div", class_="widget-value")
            if key_el and val_el:
                key = key_el.get_text(strip=True)
                val = val_el.get_text(strip=True)
                if key in _KNOWN_EDUCATION_LEVELS:
                    education.append({"level": key, "institution": val})
                elif key == "Base salary":
                    result["base_salary"] = val
                elif key == "Per diem":
                    result["per_diem"] = val
                elif key == "Last election":
                    result["last_election"] = val

    if education:
        result["education"] = education
    if links:
        result["links"] = links

    # Bold-label-then-value divs: Tenure, Term ends, Years in position, Predecessor
    children = [c for c in infobox.children if isinstance(c, Tag)]
    for i, child in enumerate(children):
        style = child.get("style", "")
        if "font-weight: bold" in style and i + 1 < len(children):
            label_text = child.get_text(strip=True)
            key = _BOLD_LABEL_KEYS.get(label_text)
            next_child = children[i + 1]
            if key and "text-align:center" in next_child.get("style", ""):
                result[key] = next_child.get_text(strip=True)
        elif "text-align:center" in style:
            text = child.get_text(strip=True)
            m = _PREDECESSOR_RE.match(text)
            if m:
                result["predecessor"] = m.group(1)
                result["predecessor_party"] = m.group(2)

    # First real photo (skip the submit-photo placeholder)
    img = infobox.find("img", class_="widget-img")
    if img and img.get("src") and "SubmitPhoto" not in img["src"]:
        result["image_url"] = img["src"]

    return result


def _fetch_legislator(page: Page, entry: dict) -> dict:
    soup = _fetch(page, entry["ballotpedia_url"])
    return {
        "slug": _slug_from_url(entry["ballotpedia_url"]),
        "ballotpedia_url": entry["ballotpedia_url"],
        "name": entry["name"],
        "party": entry["party"],
        "district_label": entry["district_label"],
        "date_assumed_office": entry["date_assumed_office"],
        **_parse_infobox(soup),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def main(delay: float, headless: bool) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        page = browser.new_page()

        print(f"Fetching listing: {LISTING_URL}")
        listing_soup = _fetch(page, LISTING_URL)
        reps = _parse_listing(listing_soup)
        print(f"  Found {len(reps)} representatives")
        time.sleep(delay)

        for i, entry in enumerate(reps, 1):
            slug = _slug_from_url(entry["ballotpedia_url"])
            out_path = OUT_DIR / f"{slug}.json"

            if out_path.exists():
                print(f"  [{i}/{len(reps)}] {entry['name']} -- skip (exists)")
                continue

            print(f"  [{i}/{len(reps)}] {entry['name']}...", end=" ", flush=True)
            try:
                data = _fetch_legislator(page, entry)
                out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
                print("ok")
            except Exception as exc:
                error_data = {
                    **entry,
                    "error": str(exc),
                    "fetched_at": datetime.now(timezone.utc).isoformat(),
                }
                out_path.write_text(json.dumps(error_data, indent=2), encoding="utf-8")
                print(f"ERROR: {exc}")

            time.sleep(delay)

        browser.close()

    print(f"\nDone. Files in {OUT_DIR}")


if __name__ == "__main__":
    parser = ArgumentParser(description="Scrape Ballotpedia MA House Representatives.")
    parser.add_argument("--delay", type=float, default=0.5, help="Seconds between requests")
    parser.add_argument("--headless", action="store_true", default=False, help="Run browser headless (may be blocked by WAF)")
    args = parser.parse_args()
    main(args.delay, args.headless)
