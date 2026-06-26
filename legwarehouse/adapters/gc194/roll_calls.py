"""
Adapter for House roll call vote PDFs.

Each page is one roll call. Resolves legislator last names to canonical
full names using members.json (House members only, which eliminates all
cross-chamber last-name collisions). Names that need disambiguation are
handled via first initial (e.g. "Moran F." -> Frank Moran).

raw_data: path to the PDF file. members.json is expected in the same
directory.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import duckdb
import pdfplumber

from ...models import DatasetDeclaration, IngestReport, SourceInfo
from ...types import Axis, DatasetType
from ...normalize import normalize_bill_id, normalize_legislator
from ...registry import register_source

SESSION = 194
_SPEAKER_CANONICAL = "Ronald Mariano"
_DATA_ROOT = Path(__file__).parent.parent.parent.parent / "data"

_HEADER_RE = re.compile(r"([HS])\.\s*(\d+)\s+(.*)")
_DATE_RE = re.compile(r"Yea and Nay\s+(\d{2}/\d{2}/\d{4})")
_TOTALS_RE = re.compile(r"No\.\s*(\d+)\s+(\d+)\s+YEAS\s+(\d+)\s+NAYS\s+(\d+)\s+N/V")
_VOTE_CHARS = frozenset("YNXPF")


@dataclass(frozen=True)
class ParsedVote:
    legislator_name: str
    vote: str


@dataclass(frozen=True)
class ParsedRollCall:
    roll_call_number: int
    bill_code: str
    description: str
    vote_date: str
    yeas: int
    nays: int
    not_voting: int
    votes: tuple[ParsedVote, ...]


@dataclass(frozen=True)
class RollCallOutput:
    source: SourceInfo
    session: int
    roll_calls: tuple[ParsedRollCall, ...]
    unresolved: tuple[tuple[int, str], ...]  # (roll_call_number, raw_name)


class RollCallPdfAdapter:
    DEFAULT_PATH: ClassVar[Path] = _DATA_ROOT / "gc194" / "combined2025_RollCalls.pdf"

    @property
    def datasets(self) -> tuple[DatasetDeclaration, ...]:
        return (
            DatasetDeclaration(
                metric_name="roll_call_votes",
                axis_affinity=(Axis.SESSION, Axis.LEGISLATOR, Axis.BILL),
                dataset_type=DatasetType.AXIS_POPULATING,
            ),
        )

    def extract(self, raw_data: Any) -> RollCallOutput:
        pdf_path = Path(raw_data)
        members_raw = json.loads(
            (pdf_path.parent / "members.json").read_text(encoding="utf-8")
        )
        lookup = _NameLookup(members_raw["members"])

        parsed: list[ParsedRollCall] = []
        unresolved: list[tuple[int, str]] = []

        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if not text:
                    continue
                rc = _parse_page(text, lookup, unresolved)
                if rc is not None:
                    parsed.append(rc)

        year = Path(raw_data).stem.replace("combined", "").replace("_RollCalls", "")
        return RollCallOutput(
            source=SourceInfo(
                name=f"MA House Roll Call Votes -- GC{SESSION} {year}",
                description=f"Combined {year} roll call votes for the {SESSION}th Massachusetts House",
            ),
            session=SESSION,
            roll_calls=tuple(parsed),
            unresolved=tuple(unresolved),
        )

    def ingest(self, conn: duckdb.DuckDBPyConnection, raw_data: Any) -> IngestReport:
        output = self.extract(raw_data)
        source_id = register_source(conn, output.source)

        session_row = conn.execute(
            "SELECT id FROM sessions WHERE session_number = ?", [output.session]
        ).fetchone()
        if session_row is None:
            report = IngestReport(source_id=0)
            report.errors.append(f"Session {output.session} not found")
            return report

        session_id = session_row[0]
        report = IngestReport(source_id=source_id)
        inserted_rc = skipped_rc = inserted_v = skipped_v = 0

        for rc in output.roll_calls:
            conn.execute(
                "INSERT INTO bills (bill_code) VALUES (?) ON CONFLICT DO NOTHING",
                [rc.bill_code],
            )
            bill_row = conn.execute(
                "SELECT id FROM bills WHERE bill_code = ?", [rc.bill_code]
            ).fetchone()
            bill_id = bill_row[0] if bill_row else None

            existing_rc = conn.execute(
                "SELECT id FROM roll_calls WHERE session_id = ? AND roll_call_number = ?",
                [session_id, rc.roll_call_number],
            ).fetchone()

            if existing_rc:
                rc_id = existing_rc[0]
                skipped_rc += 1
            else:
                conn.execute(
                    """
                    INSERT INTO roll_calls
                        (session_id, bill_id, roll_call_number, description,
                         vote_date, yeas, nays, not_voting, source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [session_id, bill_id, rc.roll_call_number, rc.description,
                     rc.vote_date, rc.yeas, rc.nays, rc.not_voting, source_id],
                )
                rc_id = conn.execute(
                    "SELECT id FROM roll_calls WHERE session_id = ? AND roll_call_number = ?",
                    [session_id, rc.roll_call_number],
                ).fetchone()[0]
                inserted_rc += 1

            for vote in rc.votes:
                leg_row = conn.execute(
                    "SELECT id FROM legislators WHERE name = ?", [vote.legislator_name]
                ).fetchone()
                if not leg_row:
                    report.errors.append(
                        f"[rc {rc.roll_call_number}] legislator not found: {vote.legislator_name!r}"
                    )
                    skipped_v += 1
                    continue

                existing_v = conn.execute(
                    "SELECT 1 FROM roll_call_votes WHERE roll_call_id = ? AND legislator_id = ?",
                    [rc_id, leg_row[0]],
                ).fetchone()
                if existing_v:
                    skipped_v += 1
                else:
                    conn.execute(
                        "INSERT INTO roll_call_votes (roll_call_id, legislator_id, vote, source_id) VALUES (?, ?, ?, ?)",
                        [rc_id, leg_row[0], vote.vote, source_id],
                    )
                    inserted_v += 1

        for rc_num, raw_name in output.unresolved:
            report.errors.append(f"[rc {rc_num}] unresolved name: {raw_name!r}")

        report.rows_inserted["roll_calls"] = inserted_rc
        report.rows_inserted["roll_call_votes"] = inserted_v
        report.rows_skipped["roll_calls"] = skipped_rc
        report.rows_skipped["roll_call_votes"] = skipped_v
        return report


def _parse_page(
    text: str,
    lookup: "_NameLookup",
    unresolved: list[tuple[int, str]],
) -> ParsedRollCall | None:
    lines = text.strip().splitlines()

    bill_code = description = vote_date = None
    roll_call_number = yeas = nays = not_voting = None
    body_start = 0

    for i, line in enumerate(lines):
        if bill_code is None:
            m = _HEADER_RE.search(line)
            if m:
                bill_code = normalize_bill_id(f"{m.group(1)}.{m.group(2)}")
                description = m.group(3).strip()
                continue
        if vote_date is None:
            m = _DATE_RE.search(line)
            if m:
                vote_date = m.group(1)
                continue
        m = _TOTALS_RE.search(line)
        if m:
            roll_call_number = int(m.group(1))
            yeas = int(m.group(2))
            nays = int(m.group(3))
            not_voting = int(m.group(4))
            body_start = i + 1
            break

    if roll_call_number is None or bill_code is None:
        return None

    body_text = " ".join(lines[body_start:])
    raw_votes = _tokenize_votes(body_text)

    votes: list[ParsedVote] = []
    for vote_code, raw_name in raw_votes:
        canonical = lookup.resolve(raw_name)
        if canonical:
            votes.append(ParsedVote(legislator_name=canonical, vote=vote_code))
        else:
            unresolved.append((roll_call_number, raw_name))

    return ParsedRollCall(
        roll_call_number=roll_call_number,
        bill_code=bill_code,
        description=description,
        vote_date=vote_date,
        yeas=yeas,
        nays=nays,
        not_voting=not_voting,
        votes=tuple(votes),
    )


def _tokenize_votes(body_text: str) -> list[tuple[str, str]]:
    tokens = body_text.split()
    votes: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.startswith("*=") or tok in ("P=PRESENT", "X=NOT"):
            break
        if len(tok) == 1 and tok in _VOTE_CHARS:
            vote_code = tok
            name_parts: list[str] = []
            i += 1
            while i < len(tokens):
                t = tokens[i]
                if t.startswith("*=") or t in ("P=PRESENT", "X=NOT"):
                    break
                if len(t) == 1 and t in _VOTE_CHARS:
                    break
                if t == "*":
                    i += 1
                    continue
                name_parts.append(t)
                i += 1
            if name_parts:
                raw = " ".join(name_parts).strip("-").strip()
                votes.append((vote_code, raw))
        else:
            i += 1
    return votes


class _NameLookup:
    def __init__(self, members: list[dict]) -> None:
        self._last: dict[str, list[str]] = {}
        self._initial: dict[tuple[str, str], str] = {}

        for m in members:
            if m.get("chamber") != "house":
                continue
            canonical = normalize_legislator(m["name"])
            words = canonical.split()
            last_key = words[-1].lower()
            first_initial = words[0][0].lower() if words else ""
            self._last.setdefault(last_key, []).append(canonical)
            self._initial[(last_key, first_initial)] = canonical

    def resolve(self, raw: str) -> str | None:
        raw_stripped = raw.strip("-").strip()
        if raw_stripped.lower() in ("mr. speaker", "mr speaker"):
            return _SPEAKER_CANONICAL

        last_name, initial = _parse_raw_name(raw_stripped)
        key = last_name.lower()
        candidates = self._lookup_last(key)

        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        if initial:
            init_key = (key, initial.lower())
            if init_key in self._initial:
                return self._initial[init_key]
            for c in candidates:
                if c.split()[0][0].lower() == initial.lower():
                    return c
        return None

    def _lookup_last(self, key: str) -> list[str]:
        if key in self._last:
            return self._last[key]
        if "�" in key:
            pattern = re.compile(
                "^" + re.sub(r"�", ".", re.escape(key)) + "$"
            )
            for k, v in self._last.items():
                if pattern.match(k):
                    return v
        return []


def _parse_raw_name(raw: str) -> tuple[str, str]:
    """Return (last_name, first_initial) from a raw PDF name string."""
    parts = raw.split()
    if not parts:
        return ("", "")
    if len(parts) == 1:
        return (parts[0], "")
    if parts[0].endswith(","):
        return (parts[0].rstrip(","), parts[1].rstrip("."))
    if len(parts) == 2 and len(parts[1]) <= 2 and parts[1].endswith("."):
        return (parts[0], parts[1].rstrip("."))
    return (parts[-1], "")
