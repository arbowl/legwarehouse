"""
Thin terminal explorer for the legislative warehouse.

    uv run python explore.py legislator "Michael Barrett"
    uv run python explore.py committee "Ways and Means"
    uv run python explore.py district "Third Middlesex"
    uv run python explore.py list legislators
    uv run python explore.py list committees
    uv run python explore.py list districts
"""

import sys
from pathlib import Path
from typing import Any

import re
import textwrap

import click
import duckdb

DB_DEFAULT = Path("warehouse.duckdb")


def _open(db_path: Path) -> duckdb.DuckDBPyConnection:
    if not db_path.exists():
        click.echo(f"Warehouse not found: {db_path}  (run: uv run python run.py)", err=True)
        sys.exit(1)
    return duckdb.connect(str(db_path), read_only=True)


def _obs(conn: duckdb.DuckDBPyConnection, metric: str, **axis_id: int) -> str | None:
    """Fetch a single observation value for a given metric and axis IDs."""
    conditions = " AND ".join(f"o.{col} = {val}" for col, val in axis_id.items())
    row = conn.execute(
        f"""
        SELECT o.value FROM observations o
        JOIN datasets d ON d.id = o.dataset_id
        WHERE d.metric_name = ? AND {conditions}
        LIMIT 1
        """,
        [metric],
    ).fetchone()
    return row[0] if row else None


def _find(conn: duckdb.DuckDBPyConnection, table: str, name_fragment: str) -> list[dict]:
    rows = conn.execute(
        f"SELECT id, name FROM {table} WHERE name ILIKE ? ORDER BY name",
        [f"%{name_fragment}%"],
    ).fetchall()
    return [{"id": r[0], "name": r[1]} for r in rows]


def _pick(matches: list[dict], noun: str, fragment: str) -> dict | None:
    if not matches:
        click.echo(f'No {noun} matching "{fragment}".')
        return None
    if len(matches) == 1:
        return matches[0]
    click.echo(f'Multiple {noun}s matching "{fragment}":')
    for i, m in enumerate(matches, 1):
        click.echo(f"  {i}) {m['name']}")
    choice = click.prompt("Select", type=click.IntRange(1, len(matches)))
    return matches[choice - 1]


def _hr(width: int = 60) -> None:
    click.echo("-" * width)


def _row(label: str, value: Any, width: int = 28) -> None:
    click.echo(f"  {label:<{width}} {value}")


@click.group()
@click.option("--db", default=DB_DEFAULT, type=Path, show_default=True)
@click.pass_context
def cli(ctx: click.Context, db: Path) -> None:
    ctx.ensure_object(dict)
    ctx.obj["db"] = db


@cli.command()
@click.argument("name")
@click.pass_context
def legislator(ctx: click.Context, name: str) -> None:
    """Show full profile for a legislator."""
    conn = _open(ctx.obj["db"])
    matches = _find(conn, "legislators", name)
    leg = _pick(matches, "legislator", name)
    if not leg:
        return

    lid = leg["id"]
    click.echo()
    click.echo(leg["name"])
    _hr()

    party   = _obs(conn, "party",     legislator_id=lid)
    mem_id  = _obs(conn, "member_id", legislator_id=lid)
    _row("Party",     party   or "--")
    _row("Member ID", mem_id  or "--")

    # District via legislator_terms
    term = conn.execute(
        "SELECT district_id FROM legislator_terms WHERE legislator_id = ?", [lid]
    ).fetchone()
    if term:
        did = term[0]
        dist_name = conn.execute(
            "SELECT name FROM districts WHERE id = ?", [did]
        ).fetchone()[0]
        chamber   = _obs(conn, "chamber",                        district_id=did)
        distance  = _obs(conn, "distance_miles_from_state_house", district_id=did)
        lat       = _obs(conn, "lat_centroid",                    district_id=did)
        lon       = _obs(conn, "lon_centroid",                    district_id=did)

        click.echo()
        click.echo("  District")
        _hr()
        _row("Name",     dist_name)
        _row("Chamber",  chamber  or "--")
        _row("Distance", f"{float(distance):.1f} mi" if distance else "--")
        if lat and lon:
            _row("Centroid", f"{float(lat):.4f}, {float(lon):.4f}")

    # Committee memberships
    memberships = conn.execute(
        """
        SELECT c.name, o.value AS role
        FROM committee_memberships cm
        JOIN committees c ON c.id = cm.committee_id
        LEFT JOIN observations o ON o.legislator_id = cm.legislator_id
          AND o.committee_id = cm.committee_id
          AND o.dataset_id = (
            SELECT id FROM datasets WHERE metric_name = 'committee_role' LIMIT 1
          )
        WHERE cm.legislator_id = ?
        ORDER BY c.name
        """,
        [lid],
    ).fetchall()

    if memberships:
        click.echo()
        click.echo(f"  Committees ({len(memberships)})")
        _hr()
        for cname, role in memberships:
            click.echo(f"    {role or 'Member':<28} {cname}")

    roll_call_votes = conn.execute(
        """
        SELECT rc.vote_date, b.bill_code, rc.description, rcv.vote
        FROM roll_call_votes rcv
        JOIN roll_calls rc ON rc.id = rcv.roll_call_id
        LEFT JOIN bills b ON b.id = rc.bill_id
        WHERE rcv.legislator_id = ?
        ORDER BY rc.vote_date, rc.roll_call_number
        """,
        [lid],
    ).fetchall()

    if roll_call_votes:
        click.echo()
        click.echo(f"  Roll Calls ({len(roll_call_votes)})")
        _hr()
        for vote_date, bill_code, desc, vote in roll_call_votes:
            click.echo(f"    {vote_date}  {bill_code or '?':<10}  {vote}  {desc or ''}")

    click.echo()


@cli.command()
@click.argument("name")
@click.pass_context
def committee(ctx: click.Context, name: str) -> None:
    """Show roster and details for a committee."""
    conn = _open(ctx.obj["db"])
    matches = _find(conn, "committees", name)
    com = _pick(matches, "committee", name)
    if not com:
        return

    cid = com["id"]
    code    = _obs(conn, "committee_code", committee_id=cid)
    chamber = _obs(conn, "chamber",        committee_id=cid)

    click.echo()
    click.echo(com["name"])
    _hr()
    _row("Code",    code    or "--")
    _row("Chamber", chamber or "--")

    members = conn.execute(
        """
        SELECT l.name, o.value AS role
        FROM committee_memberships cm
        JOIN legislators l ON l.id = cm.legislator_id
        LEFT JOIN observations o ON o.legislator_id = cm.legislator_id
          AND o.committee_id = cm.committee_id
          AND o.dataset_id = (
            SELECT id FROM datasets WHERE metric_name = 'committee_role' LIMIT 1
          )
        WHERE cm.committee_id = ?
        ORDER BY l.name
        """,
        [cid],
    ).fetchall()

    if members:
        click.echo()
        click.echo(f"  Members ({len(members)})")
        _hr()
        for lname, role in members:
            click.echo(f"    {role or 'Member':<28} {lname}")

    click.echo()


@cli.command()
@click.argument("name")
@click.pass_context
def district(ctx: click.Context, name: str) -> None:
    """Show info for a district."""
    conn = _open(ctx.obj["db"])
    matches = _find(conn, "districts", name)
    dist = _pick(matches, "district", name)
    if not dist:
        return

    did = dist["id"]
    chamber  = _obs(conn, "chamber",                        district_id=did)
    distance = _obs(conn, "distance_miles_from_state_house", district_id=did)
    lat      = _obs(conn, "lat_centroid",                    district_id=did)
    lon      = _obs(conn, "lon_centroid",                    district_id=did)

    click.echo()
    click.echo(dist["name"])
    _hr()
    _row("Chamber",  chamber  or "--")
    _row("Distance", f"{float(distance):.1f} mi" if distance else "--")
    if lat and lon:
        _row("Centroid", f"{float(lat):.4f}, {float(lon):.4f}")

    leg = conn.execute(
        """
        SELECT l.name FROM legislator_terms lt
        JOIN legislators l ON l.id = lt.legislator_id
        WHERE lt.district_id = ?
        """,
        [did],
    ).fetchone()
    if leg:
        click.echo()
        _row("Legislator", leg[0])

    click.echo()


@cli.command()
@click.argument("code")
@click.pass_context
def bill(ctx: click.Context, code: str) -> None:
    """Show roll calls and vote breakdown for a bill."""
    conn = _open(ctx.obj["db"])

    clean = re.sub(r"\s+", "", code.strip().upper())
    m = re.match(r"^([HS])\.?(\d+)$", clean)
    normalized = f"{m.group(1)}.{m.group(2)}" if m else clean

    rows = conn.execute(
        "SELECT id, bill_code FROM bills WHERE bill_code = ? OR bill_code ILIKE ? ORDER BY bill_code",
        [normalized, f"%{clean}%"],
    ).fetchall()
    candidates = [{"id": r[0], "name": r[1]} for r in rows]
    b = _pick(candidates, "bill", code)
    if not b:
        return

    bid = b["id"]
    title = _obs(conn, "bill_title", bill_id=bid)
    url = _obs(conn, "bill_url", bill_id=bid)

    click.echo()
    click.echo(b["name"])
    _hr()
    if title:
        _row("Title", title)
    if url:
        _row("URL", url)

    roll_calls = conn.execute(
        """
        SELECT id, roll_call_number, vote_date, description, yeas, nays, not_voting
        FROM roll_calls
        WHERE bill_id = ?
        ORDER BY roll_call_number
        """,
        [bid],
    ).fetchall()

    if not roll_calls:
        click.echo()
        click.echo("  No roll calls recorded.")
        click.echo()
        return

    click.echo()
    click.echo(f"  Roll Calls ({len(roll_calls)})")

    for rc_id, rc_num, vote_date, desc, yeas, nays, nv in roll_calls:
        click.echo()
        _hr()
        click.echo(f"  No.{rc_num}  {vote_date}  {desc or ''}")
        click.echo(f"  {yeas}Y  {nays}N  {nv}NV")

        for vote_val, label in (("Y", "Yea"), ("N", "Nay"), ("X", "Not Voting")):
            names = conn.execute(
                """
                SELECT l.name FROM roll_call_votes rcv
                JOIN legislators l ON l.id = rcv.legislator_id
                WHERE rcv.roll_call_id = ? AND rcv.vote = ?
                ORDER BY l.name
                """,
                [rc_id, vote_val],
            ).fetchall()
            if names:
                name_str = ", ".join(r[0] for r in names)
                prefix = f"  {label}: "
                wrapped = textwrap.fill(
                    name_str, width=78,
                    initial_indent=prefix,
                    subsequent_indent=" " * len(prefix),
                )
                click.echo(wrapped)

    click.echo()


@cli.command("list")
@click.argument("axis", type=click.Choice(["legislators", "committees", "districts"]))
@click.pass_context
def list_axis(ctx: click.Context, axis: str) -> None:
    """List all entries on an axis."""
    conn = _open(ctx.obj["db"])

    if axis == "legislators":
        rows = conn.execute(
            """
            SELECT l.name,
                   o_p.value  AS party,
                   di.name    AS district
            FROM legislators l
            LEFT JOIN observations o_p ON o_p.legislator_id = l.id
              AND o_p.dataset_id = (SELECT id FROM datasets WHERE metric_name = 'party' LIMIT 1)
            LEFT JOIN legislator_terms lt ON lt.legislator_id = l.id
            LEFT JOIN districts di ON di.id = lt.district_id
            ORDER BY l.name
            """
        ).fetchall()
        click.echo(f"\n{len(rows)} legislators:\n")
        for lname, party, dist in rows:
            p = f"({party})" if party else "   "
            click.echo(f"  {p} {lname:<35} {dist or ''}")

    elif axis == "committees":
        rows = conn.execute(
            """
            SELECT c.name, o_ch.value AS chamber, o_cd.value AS code
            FROM committees c
            LEFT JOIN observations o_ch ON o_ch.committee_id = c.id
              AND o_ch.dataset_id = (
                SELECT id FROM datasets WHERE metric_name = 'chamber'
                  AND axis_affinity LIKE '%committee%' LIMIT 1
              )
            LEFT JOIN observations o_cd ON o_cd.committee_id = c.id
              AND o_cd.dataset_id = (
                SELECT id FROM datasets WHERE metric_name = 'committee_code' LIMIT 1
              )
            ORDER BY o_ch.value, c.name
            """
        ).fetchall()
        click.echo(f"\n{len(rows)} committees:\n")
        for cname, chamber, code in rows:
            click.echo(f"  [{code or '?':>3}] {chamber or '?':<8} {cname}")

    elif axis == "districts":
        rows = conn.execute(
            """
            SELECT d.name, o_ch.value AS chamber
            FROM districts d
            LEFT JOIN observations o_ch ON o_ch.district_id = d.id
              AND o_ch.dataset_id = (
                SELECT id FROM datasets WHERE metric_name = 'chamber'
                  AND axis_affinity LIKE '%district%' LIMIT 1
              )
            ORDER BY o_ch.value, d.name
            """
        ).fetchall()
        click.echo(f"\n{len(rows)} districts:\n")
        for dname, chamber in rows:
            click.echo(f"  {chamber or '?':<8} {dname}")

    click.echo()


if __name__ == "__main__":
    cli()
