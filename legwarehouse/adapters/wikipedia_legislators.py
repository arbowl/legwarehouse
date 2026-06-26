"""
Adapter for Wikipedia Massachusetts legislature article wikitext cassettes.

Parses data/gc{session}/wikipedia_legislators.wiki and produces axis-defining
observations for legislators, districts, and legislator-term assignments.
This is the primary data source for sessions that have no malegislature.gov
members.json (GC 193 and earlier).

Usage in run.py:
    from legwarehouse.adapters.wikipedia_legislators import WikipediaLegislatorsAdapter
    ...
    (WikipediaLegislatorsAdapter(192), WikipediaLegislatorsAdapter.default_path(192)),
    (WikipediaLegislatorsAdapter(193), WikipediaLegislatorsAdapter.default_path(193)),
"""

import re
from pathlib import Path
from typing import Any

from ..adapter import BaseAdapter
from ..metrics import InternalMetric, LegislatorMetric, SharedMetric
from ..models import AdapterOutput, DatasetDeclaration, RawObservation, SourceInfo
from ..normalize import normalize_district, normalize_legislator
from ..types import Axis, DatasetType

_DATA_ROOT = Path(__file__).parent.parent.parent / "data"

# GC 192 = 2021-2022; each subsequent session advances 2 years.
_ANCHOR_SESSION = 192
_ANCHOR_START_YEAR = 2021

_PARTY_MAP: dict[str, str] = {
    "democratic": "D",
    "democrat": "D",
    "republican": "R",
    "unenrolled": "U",
    "independent": "I",
    "green": "G",
    "green-rainbow": "G",
    "libertarian": "L",
}

# Matches MA district wikilinks in both chambers, e.g.:
#   [[Massachusetts Senate's 3rd Middlesex district|3rd Middlesex]]
#   [[Massachusetts House of Representatives' 1st Barnstable district|1st Barnstable]]
#   [[Massachusetts 1st Middlesex District|1st Middlesex]]  (rare, ambiguous form)
_DISTRICT_LINK_RE = re.compile(r"\[\[(Massachusetts[^|\]]+[Dd]istrict[^|\]]*)\|([^\]]+)\]\]")

# {{sortname|First|Last}} or {{sortname|First|Last|WikiTarget}}
_SORTNAME_RE = re.compile(r"\{\{sortname\|([^|{}]+)\|([^|{}]+)(?:\|[^{}]*)?\}\}", re.IGNORECASE)

# Parenthetical mid-session date notes: (since Jan 2022), (until Sep 2021)
_DATE_NOTE_RE = re.compile(r"\s*\((?:since|until)[^)]*\)", re.IGNORECASE)

# Wikitext <ref> tags (both block and self-closing)
_REF_RE = re.compile(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>", re.DOTALL | re.IGNORECASE)

# Wikipedia sometimes spells ordinals as words ("First Suffolk") rather than
# numbers ("1st Suffolk"). MA districts go up to ~37 (Middlesex House), so
# this table covers all realistic cases.
_WORD_ORDINALS: dict[str, str] = {
    "first": "1st",
    "second": "2nd",
    "third": "3rd",
    "fourth": "4th",
    "fifth": "5th",
    "sixth": "6th",
    "seventh": "7th",
    "eighth": "8th",
    "ninth": "9th",
    "tenth": "10th",
    "eleventh": "11th",
    "twelfth": "12th",
    "thirteenth": "13th",
    "fourteenth": "14th",
    "fifteenth": "15th",
    "sixteenth": "16th",
    "seventeenth": "17th",
    "eighteenth": "18th",
    "nineteenth": "19th",
    "twentieth": "20th",
    "twenty-first": "21st",
    "twenty-second": "22nd",
    "twenty-third": "23rd",
    "twenty-fourth": "24th",
    "twenty-fifth": "25th",
    "twenty-sixth": "26th",
    "twenty-seventh": "27th",
    "twenty-eighth": "28th",
    "twenty-ninth": "29th",
    "thirtieth": "30th",
    "thirty-first": "31st",
    "thirty-second": "32nd",
    "thirty-third": "33rd",
    "thirty-fourth": "34th",
    "thirty-fifth": "35th",
    "thirty-sixth": "36th",
    "thirty-seventh": "37th",
}

_LEADING_ORDINAL_RE = re.compile(
    r"^(" + "|".join(re.escape(w) for w in _WORD_ORDINALS) + r")\b",
    re.IGNORECASE,
)


def _normalize_wp_district(raw: str) -> str:
    """
    Normalize a district display name from Wikipedia wikitext.

    Converts a leading written ordinal to its numeric form before handing
    off to the canonical normalize_district() function.

    "First Suffolk and Middlesex" -> "1st Suffolk And Middlesex"
    "2nd Middlesex"               -> "2nd Middlesex"  (unchanged)
    """
    m = _LEADING_ORDINAL_RE.match(raw)
    if m:
        raw = _WORD_ORDINALS[m.group(1).lower()] + raw[m.end() :]
    return normalize_district(raw)


def _gc_session_years(session: int) -> tuple[int, int]:
    start = _ANCHOR_START_YEAR + (session - _ANCHOR_SESSION) * 2
    return start, start + 1


def _cell_content(raw: str) -> str:
    """
    Strip the HTML/CSS attribute prefix from a raw wikitext cell string
    (the portion after the leading pipe character).

    Cells with attributes look like: style="..." | actual content
    We want just "actual content". We find the separator pipe by tracking
    nesting depth so we don't split on pipes inside [[links]] or {{templates}}.
    """
    raw = raw.strip()
    if not re.match(r"(style|rowspan|colspan|class|align|valign)\s*[=\"]", raw, re.IGNORECASE):
        return raw
    depth = 0
    for i, ch in enumerate(raw):
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif ch == "|" and depth == 0:
            return raw[i + 1 :].strip()
    return ""


def _parse_cells(row_text: str) -> list[str]:
    """Return ordered cell contents for one wikitext table row."""
    cells = []
    for line in row_text.split("\n"):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        # Skip row/table control markers: |-, |}, |+, and header cells |!
        if len(stripped) >= 2 and stripped[1] in "-}+!":
            continue
        cells.append(_cell_content(stripped[1:]))
    return cells


def _extract_name(cell: str) -> str | None:
    """Extract a canonical legislator name from a wikitext name cell."""
    text = _REF_RE.sub("", cell)
    # Strip footnote templates like {{efn|...}} which may contain unrelated text
    # (e.g. footnotes explaining a contested election mentioning "Vacant")
    text = re.sub(r"\{\{efn[^{}]*\}\}", "", text, flags=re.IGNORECASE)
    # Collapse italic/bold markers: ''text'' -> text
    text = re.sub(r"'{2,}(.+?)'{2,}", r"\1", text)
    text = _DATE_NOTE_RE.sub("", text).strip()
    if not text or re.search(r"\bvacant\b", text, re.IGNORECASE):
        return None
    # {{sortname|First|Last}} or {{sortname|First|Last|Target}}
    m = _SORTNAME_RE.search(text)
    if m:
        return f"{m.group(1).strip()} {m.group(2).strip()}"
    # [[Target|Display]] -> Display
    m2 = re.search(r"\[\[[^|\]]+\|([^\]]+)\]\]", text)
    if m2:
        return re.sub(r"'{2,}", "", m2.group(1)).strip() or None
    # [[Name]] -> Name
    m3 = re.search(r"\[\[([^\]|]+)\]\]", text)
    if m3:
        return re.sub(r"'{2,}", "", m3.group(1)).strip() or None
    # Plain text: strip remaining templates
    plain = re.sub(r"\{\{[^{}]+\}\}", "", text).strip()
    return plain or None


def _district_name_from_target(target: str) -> str:
    """Extract the canonical district name from a Wikipedia link target string."""
    name = re.sub(
        r"^Massachusetts\s+(?:(?:Senate's|House\s+of\s+Representatives')\s*)?",
        "",
        target,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+[Dd]istrict$", "", name).strip()


def _extract_district(cells: list[str]) -> tuple[str, str | None] | None:
    """
    Find the district name and chamber from the cells of one row.

    Returns (district_name, chamber) where chamber is "Senate", "House", or None.
    The district name is derived from the link target, which is more canonical than
    the display text (which may be just a number for grouped-county table rows).
    """
    for cell in cells:
        m = _DISTRICT_LINK_RE.search(cell)
        if not m:
            continue
        target = m.group(1)
        display = m.group(2).strip()
        if re.search(r"\bSenate\b", target, re.IGNORECASE):
            chamber: str | None = "Senate"
        elif re.search(r"House of Representatives|House'", target, re.IGNORECASE):
            chamber = "House"
        else:
            chamber = None
        name = _district_name_from_target(target)
        return name or display, chamber
    return None


def _parse_members_table(table_text: str, default_chamber: str | None = None) -> list[dict]:
    """Parse one wikitable block and return member dicts."""
    results = []
    rows = re.split(r"^\|-", table_text, flags=re.MULTILINE)
    for row in rows[1:]:
        cells = _parse_cells(row)
        if len(cells) < 2:
            continue
        # Skip vacant rows (gc192 House has ''Vacant'' entries for unfilled seats)
        if any(re.search(r"\bvacant\b", cell, re.IGNORECASE) for cell in cells):
            continue
        result = _extract_district(cells)
        district, chamber = result if result else (None, None)
        # Prefer {{sortname}} in any cell; fall back to first non-district wikilink
        name = None
        for cell in cells:
            if "{{sortname" in cell.lower():
                name = _extract_name(cell)
                break
        if not name:
            for cell in cells:
                if _DISTRICT_LINK_RE.search(cell):
                    continue
                if re.search(r"\[\[File:", cell, re.IGNORECASE):
                    continue
                if not re.search(r"\[\[", cell):
                    continue
                if re.search(r"\{\{dts\b|\{\{party\s+shading", cell, re.IGNORECASE):
                    continue
                n = _extract_name(cell)
                if n and "County" not in n:
                    name = n
                    break
        if not name:
            continue
        party = "U"
        party_found = False
        for cell in cells:
            for key, val in _PARTY_MAP.items():
                if re.search(r"\b" + re.escape(key) + r"\b", cell, re.IGNORECASE):
                    party = val
                    party_found = True
                    break
            if party_found:
                break
        results.append(
            {
                "name": name,
                "party": party,
                "district": district,
                "chamber": chamber or default_chamber,
            }
        )
    return results


def _parse_stripe_section(section_text: str, default_chamber: str | None = None) -> list[dict]:
    """
    Parse a gc193-style bullet-list member section using {{Party stripe|...}} format.

    Each member line looks like:
    : {{Party stripe|Democratic Party (US)}}[[MA Senate's X district|display]]. [[Name]] (D)
    """
    results = []
    for line in section_text.split("\n"):
        if not re.match(r"^\s*:\s+\{\{", line):
            continue
        if re.search(r"\{\{Party\s+stripe\|Vacant\}\}", line, re.IGNORECASE):
            continue
        party_m = re.search(r"\{\{Party\s+stripe\|([^}]+?)\}\}", line, re.IGNORECASE)
        if not party_m:
            continue
        party_key = re.sub(r"\s*\([^)]*\)\s*$", "", party_m.group(1).strip()).lower()
        party = "U"
        for key, val in _PARTY_MAP.items():
            if key in party_key:
                party = val
                break
        district_m = _DISTRICT_LINK_RE.search(line)
        if not district_m:
            continue
        target = district_m.group(1)
        if re.search(r"\bSenate\b", target, re.IGNORECASE):
            chamber: str | None = "Senate"
        elif re.search(r"House of Representatives|House'", target, re.IGNORECASE):
            chamber = "House"
        else:
            chamber = None
        district = _district_name_from_target(target) or district_m.group(2).strip()
        after = line[district_m.end():]
        after = re.sub(r"\{\{small\|[^}]*\}\}", "", after)
        after = _DATE_NOTE_RE.sub("", after)
        after = re.sub(r"\s*\([DRIGUdrigu]\)\s*$", "", after.strip())
        name = _extract_name(after.strip())
        if not name:
            continue
        results.append(
            {
                "name": name,
                "party": party,
                "district": district,
                "chamber": chamber or default_chamber,
            }
        )
    return results


def _parse_wikitext(text: str) -> list[dict]:
    """Extract all legislators from a MA legislature Wikipedia wikitext cassette."""
    # Parent section names vary across article versions:
    #   gc192: ==Members==
    #   gc193: ==Members==
    #   gc194: == Current members ==
    #   gc190: no parent section (senators/reps are bare == headings)
    members_match = re.search(
        r"^==\s*(?:Members|Current\s+members)\s*==$",
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    section = text[members_match.start() :] if members_match else text

    # Subsection names also vary:
    #   gc192/gc194: ===Senators=== / ===Representatives===
    #   gc193:       ===Senate===   / ===House of Representatives===
    #   gc190:       ==Senators==   / ==Representatives==
    senate_match = re.search(
        r"^(={2,})\s*(?:Senators|Senate)\s*\1$",
        section,
        re.MULTILINE | re.IGNORECASE,
    )
    house_match = re.search(
        r"^(={2,})\s*(?:Representatives|House(?:\s+of\s+Representatives)?)\s*\1$",
        section,
        re.MULTILINE | re.IGNORECASE,
    )

    members: list[dict] = []
    if senate_match and house_match:
        s_start = senate_match.start()
        h_start = house_match.start()
        senate_section = section[s_start:h_start]
        house_level = len(house_match.group(1))
        end_pattern = re.compile(r"\n" + "=" * house_level + r"(?!=)", re.MULTILINE)
        next_end = end_pattern.search(section, h_start + 1)
        house_end = next_end.start() if next_end else len(section)
        house_section = section[h_start:house_end]
        if re.search(r"\{\{Party\s+stripe\|", senate_section + house_section, re.IGNORECASE):
            members.extend(_parse_stripe_section(senate_section, "Senate"))
            members.extend(_parse_stripe_section(house_section, "House"))
        else:
            for m in re.finditer(r"(?s)\{\|.*?\|\}", senate_section):
                members.extend(_parse_members_table(m.group(0), "Senate"))
            for m in re.finditer(r"(?s)\{\|.*?\|\}", house_section):
                members.extend(_parse_members_table(m.group(0), "House"))
    else:
        for m in re.finditer(r"(?s)\{\|.*?\|\}", section):
            members.extend(_parse_members_table(m.group(0)))
    return members


class WikipediaLegislatorsAdapter(BaseAdapter):
    """Axis-defining adapter backed by Wikipedia MA legislature wikitext cassettes."""

    def __init__(self, session: int) -> None:
        self.session = session

    @classmethod
    def default_path(cls, session: int) -> Path:
        return _DATA_ROOT / f"gc{session}" / "wikipedia_legislators.wiki"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        s = self.session
        return (
            DatasetDeclaration(
                metric_name=InternalMetric.LEGISLATOR_AXIS,
                axis_affinity=(Axis.LEGISLATOR,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description=f"Legislator dimension entries from Wikipedia GC{s}",
            ),
            DatasetDeclaration(
                metric_name=InternalMetric.DISTRICT_AXIS,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_DEFINING,
                description=f"District dimension entries from Wikipedia GC{s}",
            ),
            DatasetDeclaration(
                metric_name=InternalMetric.LEGISLATOR_TERM,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.DISTRICT),
                dataset_type=DatasetType.AXIS_DEFINING,
                description=f"Legislator-session-district assignments from Wikipedia GC{s}",
            ),
            DatasetDeclaration(
                metric_name=LegislatorMetric.PARTY,
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR),
                dataset_type=DatasetType.AXIS_POPULATING,
                description=f"Party affiliation from Wikipedia GC{s}",
            ),
            DatasetDeclaration(
                metric_name=SharedMetric.CHAMBER,
                axis_affinity=(Axis.DISTRICT,),
                dataset_type=DatasetType.AXIS_POPULATING,
                description="House or Senate, by district",
            ),
        )

    def extract(self, raw_data: Any) -> AdapterOutput:
        """raw_data: path (str or Path) to a wikipedia_legislators.wiki cassette."""
        wikitext = Path(raw_data).read_text(encoding="utf-8")
        members = _parse_wikitext(wikitext)

        start, end = _gc_session_years(self.session)
        source = SourceInfo(
            name=f"Wikipedia -- {start}–{end} Massachusetts legislature (GC{self.session})",
            url=(f"https://en.wikipedia.org/wiki/{start}%E2%80%93{end}_Massachusetts_legislature"),
            description=(
                f"Legislator roster for the {self.session}th General Court "
                "extracted from Wikipedia article wikitext"
            ),
        )

        obs: dict[str, list[RawObservation]] = {d.metric_name: [] for d in self.datasets}
        seen_legislators: set[str] = set()
        seen_districts: set[str] = set()

        for member in members:
            name = normalize_legislator(member["name"])
            raw_district = member["district"]
            district = _normalize_wp_district(raw_district) if raw_district else None
            chamber = member["chamber"] or "Unknown"
            party = member["party"]

            if name not in seen_legislators:
                seen_legislators.add(name)
                obs[InternalMetric.LEGISLATOR_AXIS].append(
                    RawObservation(axis_values={Axis.LEGISLATOR: name}, value=name)
                )

            if district is not None and district not in seen_districts:
                seen_districts.add(district)
                obs[InternalMetric.DISTRICT_AXIS].append(
                    RawObservation(axis_values={Axis.DISTRICT: district}, value=district)
                )
                obs[SharedMetric.CHAMBER].append(
                    RawObservation(axis_values={Axis.DISTRICT: district}, value=chamber)
                )

            obs[InternalMetric.LEGISLATOR_TERM].append(
                RawObservation(
                    axis_values={
                        Axis.SESSION: self.session,
                        Axis.LEGISLATOR: name,
                        Axis.DISTRICT: district,  # None when article lacks district link
                    },
                    value=chamber,
                )
            )
            obs[LegislatorMetric.PARTY].append(
                RawObservation(
                    axis_values={Axis.SESSION: self.session, Axis.LEGISLATOR: name},
                    value=party,
                )
            )

        return AdapterOutput(source=source, datasets=self.datasets, observations=obs)
