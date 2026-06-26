"""
Fetch raw Wikipedia wikitext for Massachusetts General Court sessions and
write each as a cassette artifact to data/gc{session}/wikipedia_legislators.wiki.

The wikitext cassette is the primary input for the WikipediaLegislatorsAdapter.
Run this script once per session, then commit the artifact.

Usage:
    uv run --extra fetch python scripts/fetch_wikipedia_legislators.py --session 192
    uv run --extra fetch python scripts/fetch_wikipedia_legislators.py --session 192 193 194
"""

import argparse
import time
from pathlib import Path

import requests

_DATA_ROOT = Path(__file__).parent.parent / "data"
_WIKI_ACTION_URL = "https://en.wikipedia.org/w/index.php"
_HEADERS = {
    "User-Agent": (
        "ma-legislative-warehouse/0.1 (public legislative data research; "
        "contact: arbowl@tutanota.com)"
    )
}

# GC 192 covers 2021-2022; each subsequent session advances by 2 years.
_ANCHOR_SESSION = 192
_ANCHOR_START_YEAR = 2021


def gc_to_years(session: int) -> tuple[int, int]:
    """Return the (start_year, end_year) biennium for a General Court session number."""
    start = _ANCHOR_START_YEAR + (session - _ANCHOR_SESSION) * 2
    return start, start + 1


def wikipedia_title(session: int) -> str:
    """Return the Wikipedia article title for a given GC session number."""
    start, end = gc_to_years(session)
    return f"{start}–{end}_Massachusetts_legislature"


def fetch_wikitext(session: int) -> str:
    """Fetch the raw Wikipedia wikitext for a given GC session number."""
    title = wikipedia_title(session)
    resp = requests.get(
        _WIKI_ACTION_URL,
        params={"title": title, "action": "raw"},
        headers=_HEADERS,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.text


def save_cassette(session: int, wikitext: str) -> Path:
    """Write wikitext to data/gc{session}/wikipedia_legislators.wiki and return the path."""
    out_dir = _DATA_ROOT / f"gc{session}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "wikipedia_legislators.wiki"
    out_path.write_text(wikitext, encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch Wikipedia wikitext cassettes for MA General Court sessions."
    )
    parser.add_argument(
        "--session",
        type=int,
        nargs="+",
        required=True,
        metavar="N",
        help="GC session number(s), e.g. 192 193 194",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        metavar="SECS",
        help="Seconds between requests (default: 1.0)",
    )
    args = parser.parse_args()

    for i, session in enumerate(args.session):
        if i > 0:
            time.sleep(args.delay)
        start, end = gc_to_years(session)
        title = wikipedia_title(session)
        print(f"GC{session} ({start}-{end}): {title}")
        try:
            wikitext = fetch_wikitext(session)
            path = save_cassette(session, wikitext)
            print(f"  -> {path} ({len(wikitext):,} chars)")
        except requests.HTTPError as exc:
            print(f"  HTTP {exc.response.status_code}: {exc}")
        except Exception as exc:
            print(f"  ERROR: {exc}")


if __name__ == "__main__":
    main()
