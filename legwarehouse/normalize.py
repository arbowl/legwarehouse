"""
Canonical normalization for axis values before DB lookup or insert.

This is intentionally the single place where cross-source name inconsistencies
are resolved. Adapters handle source-specific cleanup (encoding, column mapping);
this module handles canonical form so that "William Driscoll", "w. driscoll",
and "Bill Driscoll" all resolve to the same dimension row.

Current strategy: conservative -- accent stripping, whitespace collapse,
word-by-word capitalization (ordinal-aware), generational suffix removal.
Extend here (nickname tables, abbreviation expansion) as cross-source
mismatches surface.
"""

import re
import unicodedata
from urllib.parse import unquote

_SUFFIXES = re.compile(
    r",?\s*(jr\.?|sr\.?|ii|iii|iv|v|2nd|3rd|4th)$",
    re.IGNORECASE,
)

# Matches numeric ordinals: 1st, 2nd, 3rd, 11th, 34th, etc.
_ORDINAL_TOKEN = re.compile(r"^(\d+)(st|nd|rd|th)$", re.IGNORECASE)

# House centroid code -> county name (title-cased, ready to append to ordinal)
_CENTROID_CODE_TO_COUNTY: dict[str, str] = {
    "BARN":      "Barnstable",
    "BERK":      "Berkshire",
    "BRISTOL":   "Bristol",
    "ESSEX":     "Essex",
    "FRANK":     "Franklin",
    "HAMPDEN":   "Hampden",
    "HAMPSHIRE": "Hampshire",
    "MIDDLE":    "Middlesex",
    "NORFOLK":   "Norfolk",
    "PLY":       "Plymouth",
    "SUFFOLK":   "Suffolk",
    "WOR":       "Worcester",
}

# House key that encodes multiple counties
_BDN_DISTRICT = "Barnstable, Dukes and Nantucket"

# Matches a House centroid key: county-code prefix + zero-padded number
_HOUSE_KEY_RE = re.compile(r"^([A-Z]+)(\d+)$")


def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )


def _collapse_whitespace(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _capitalize_word(word: str) -> str:
    """
    Capitalize one whitespace-split token, preserving numeric ordinal suffixes.

    "third"  -> "Third"
    "11th"   -> "11th"   (not "11Th")
    "2nd"    -> "2nd"    (not "2Nd")
    "SUFFOLK" -> "Suffolk"
    """
    m = _ORDINAL_TOKEN.match(word)
    if m:
        return f"{m.group(1)}{m.group(2).lower()}"
    return word.capitalize()


def normalize_legislator(name: str) -> str:
    """
    Canonical form for a legislator name.

    Steps:
    1. Strip accents
    2. Strip generational suffixes (Jr., III, …)
    3. Collapse whitespace
    4. Title-case

    "william j. driscoll, jr." -> "William J. Driscoll"
    "MIKE BARRETT"             -> "Mike Barrett"
    """
    s = _strip_accents(name.strip())
    s = _SUFFIXES.sub("", s)
    s = _collapse_whitespace(s)
    return s.title()


def normalize_district(name: str) -> str:
    """
    Canonical form for a district name.

    Uses word-by-word capitalization so numeric ordinal suffixes are
    preserved correctly:
      "11th Suffolk"   -> "11th Suffolk"   (not "11Th Suffolk")
      "2nd Middlesex"  -> "2nd Middlesex"  (not "2Nd Middlesex")
      "Third Middlesex" -> "Third Middlesex"
      "Hampshire, Franklin and Worcester" -> "Hampshire, Franklin And Worcester"
    """
    s = _strip_accents(name.strip())
    s = _collapse_whitespace(s)
    return " ".join(_capitalize_word(w) for w in s.split())


_BILL_ID_RE = re.compile(r"^([A-Za-z]+)\.?(\d+)$")


def normalize_bill_id(bill_code: str) -> str:
    """Canonical form for a MA Legislature bill code: LETTERS.DIGITS, e.g. 'H.805'."""
    s = bill_code.strip().upper()
    m = _BILL_ID_RE.match(s)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    return s


def normalize_committee(name: str) -> str:
    """
    Canonical form for a committee name.

    "joint committee on education" -> "Joint Committee On Education"
    """
    s = _strip_accents(name.strip())
    s = _collapse_whitespace(s)
    return s.title()


def normalize_member_id(code: str) -> str:
    """
    Canonical form for a MA Legislature API member code.

    Known anomalies in the source data:
    - Lowercase codes (djh1, jwm1, …)  -> uppercase
    - URL-encoded space (L%20M0)       -> decode, then space -> "_" to match
                                          the existing underscore convention
    - 3-char codes with no suffix (PMO) -> stored as-is after uppercasing

    "jml0"   -> "JML0"
    "L%20M0" -> "L_M0"
    "PMO"    -> "PMO"
    """
    s = unquote(code.strip())
    s = s.replace(" ", "_")
    return s.upper()


def centroid_key_to_district_name(chamber: str, key: str) -> str:
    """
    Convert a district_centroids.json key to the human-readable district name
    used in members.json (before normalization).

    Senate keys ARE the district name -- returned verbatim.
    House keys are COUNTY_CODE + zero-padded number:
      "SUFFOLK11" -> "11th Suffolk"
      "MIDDLE02"  -> "2nd Middlesex"
      "BDN"       -> "Barnstable, Dukes and Nantucket"

    Raises ValueError for unrecognised House keys.
    """
    if chamber == "Senate":
        return key

    # Special multi-county House district
    if key == "BDN":
        return _BDN_DISTRICT

    m = _HOUSE_KEY_RE.match(key)
    if not m:
        raise ValueError(f"Unrecognised House centroid key: {key!r}")

    code, num_str = m.group(1), m.group(2)
    county = _CENTROID_CODE_TO_COUNTY.get(code)
    if county is None:
        raise ValueError(f"Unknown county code {code!r} in key {key!r}")

    n = int(num_str)
    ordinal = _ordinal_suffix(n)
    return f"{ordinal} {county}"


def _ordinal_suffix(n: int) -> str:
    """Return the ordinal string for n: 1->'1st', 11->'11th', 21->'21st', …"""
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# Dispatch table used by validation.py
_NORMALIZERS = {
    "legislator": normalize_legislator,
    "district":   normalize_district,
    "committee":  normalize_committee,
    "bill":        normalize_bill_id,
}


def normalize_axis_value(axis: str, value: str) -> str:
    """
    Return the canonical form of `value` for the given axis.

    Session values are integers and pass through unchanged.
    Unknown axes pass through unchanged (fail loudly in validation).
    """
    fn = _NORMALIZERS.get(axis)
    return fn(value) if fn else value
