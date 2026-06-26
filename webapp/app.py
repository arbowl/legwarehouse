"""
FastAPI web UI for the MA legislative warehouse.

    uv run --extra webapp python webapp/app.py
    uv run --extra webapp python webapp/app.py --port 8001
"""

import argparse
import json
import re
import sys
import webbrowser
from contextlib import contextmanager
from pathlib import Path

import duckdb
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

if getattr(sys, "frozen", False):
    HERE = Path(sys._MEIPASS)
    DB_PATH = Path(sys.executable).parent / "warehouse.duckdb"
else:
    HERE = Path(__file__).parent
    DB_PATH = Path(__file__).parent.parent / "warehouse.duckdb"

app = FastAPI(title="MA Legislative Warehouse")
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
templates = Jinja2Templates(directory=str(HERE / "templates"))


def _dollars(val: str | None) -> str:
    if not val:
        return "--"
    try:
        return f"${float(val):,.0f}"
    except (ValueError, TypeError):
        return "--"


def _intfmt(val: str | None) -> str:
    if not val:
        return "--"
    try:
        return f"{int(float(val)):,}"
    except (ValueError, TypeError):
        return "--"


templates.env.filters["dollars"] = _dollars
templates.env.filters["intfmt"] = _intfmt

_LEG_EXTRA_METRICS = (
    "compensation_total",
    "compensation_stipend_count",
    "compensation_stipend_total",
    "compensation_travel_total",
    "within_50mi",
    "ocpf_receipts",
    "ocpf_expenditures",
    "ocpf_cash_on_hand",
)

_DIST_EXTRA_METRICS = (
    "total_population",
    "median_household_income",
    "median_age",
    "bachelors_degree_holders",
    "non_hispanic_white_population",
    "total_commuters",
    "ocpf_district_total_receipts",
    "ocpf_district_total_expenditures",
    "ocpf_challenger_count",
)

_PARTY_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'party' LIMIT 1)
"""
_COMMITTEE_CHAMBER_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'chamber'
     AND axis_affinity LIKE '%committee%' LIMIT 1)
"""
_DISTRICT_CHAMBER_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'chamber'
     AND axis_affinity LIKE '%district%' LIMIT 1)
"""
_COMMITTEE_CODE_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'committee_code' LIMIT 1)
"""
_DISTANCE_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'distance_miles_from_state_house' LIMIT 1)
"""
_LAT_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'lat_centroid' LIMIT 1)
"""
_LON_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'lon_centroid' LIMIT 1)
"""
_ROLE_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'committee_role' LIMIT 1)
"""
_BILL_TITLE_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'bill_title' LIMIT 1)
"""
_BILL_URL_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'bill_url' LIMIT 1)
"""
_BILL_HISTORY_DATASET = """
    (SELECT id FROM datasets WHERE metric_name = 'bill_history' LIMIT 1)
"""
_HISTORY_LINE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) \[(\w+)\] (.+)$")


def _parse_history(raw: str) -> list[dict]:
    seen: set[str] = set()
    result = []
    for line in raw.split("\n"):
        line = " ".join(line.split())
        if not line or line in seen:
            continue
        seen.add(line)
        m = _HISTORY_LINE_RE.match(line)
        if m:
            result.append({"date": m.group(1), "branch": m.group(2), "text": m.group(3)})
    return result


@contextmanager
def _conn():
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        yield conn
    finally:
        conn.close()


def _get_sessions(conn: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = conn.execute("""
        SELECT DISTINCT s.session_number, s.start_year, s.end_year
        FROM sessions s JOIN legislator_terms lt ON lt.session_id = s.id
        ORDER BY s.session_number DESC
    """).fetchall()
    return [{"number": r[0], "label": f"GC{r[0]} ({r[1]}-{r[2]})"} for r in rows]


def _get_session_id(conn: duckdb.DuckDBPyConnection, session_number: int) -> int | None:
    row = conn.execute(
        "SELECT id FROM sessions WHERE session_number = ?", [session_number]
    ).fetchone()
    return row[0] if row else None


def _base(conn, session: int, breadcrumb: list | None = None) -> dict:
    return {
        "session": session,
        "sessions": _get_sessions(conn),
        "breadcrumb": breadcrumb or [],
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        bills = (
            conn.execute(
                "SELECT COUNT(*) FROM committee_bills WHERE session_id = ?", [sid]
            ).fetchone()[0]
            if sid
            else 0
        )
        counts = {
            "legislators": conn.execute("SELECT COUNT(*) FROM legislators").fetchone()[0],
            "committees": conn.execute("SELECT COUNT(*) FROM committees").fetchone()[0],
            "districts": conn.execute("SELECT COUNT(*) FROM districts").fetchone()[0],
            "bills": conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0],
            "roll_calls": bills,
        }
        ctx = _base(conn, session)
        ctx["counts"] = counts
        return templates.TemplateResponse(request, "index.html", ctx)


@app.get("/legislators", response_class=HTMLResponse)
def legislators(request: Request, session: int = 194, q: str = ""):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        rows = conn.execute(
            f"""
            SELECT l.id, l.name, o_p.value AS party, d.name AS district, d.id AS district_id
            FROM legislators l
            LEFT JOIN observations o_p ON o_p.legislator_id = l.id
              AND o_p.dataset_id = {_PARTY_DATASET}
            LEFT JOIN legislator_terms lt ON lt.legislator_id = l.id AND lt.session_id = ?
            LEFT JOIN districts d ON d.id = lt.district_id
            WHERE l.name ILIKE ?
            ORDER BY l.name
            """,
            [sid, f"%{q}%"],
        ).fetchall()
        items = [
            {"id": r[0], "name": r[1], "party": r[2], "district": r[3], "district_id": r[4]}
            for r in rows
        ]
        ctx = _base(conn, session, [("Home", "/"), ("Legislators", None)])
        ctx["legislators"] = items
        ctx["q"] = q
        return templates.TemplateResponse(request, "legislators.html", ctx)


@app.get("/legislators/{leg_id}", response_class=HTMLResponse)
def legislator_detail(request: Request, leg_id: int, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        leg = conn.execute(
            "SELECT id, name FROM legislators WHERE id = ?", [leg_id]
        ).fetchone()
        if not leg:
            return HTMLResponse("Not found", status_code=404)

        attrs: dict[str, str] = {}
        for row in conn.execute(
            f"""
            SELECT d.metric_name, o.value
            FROM observations o JOIN datasets d ON d.id = o.dataset_id
            WHERE o.legislator_id = ? AND d.metric_name IN ('party', 'member_id')
            """,
            [leg_id],
        ).fetchall():
            attrs[row[0]] = row[1]

        district_row = conn.execute(
            f"""
            SELECT d.id, d.name,
                   o_ch.value AS chamber,
                   o_dist.value AS distance,
                   o_lat.value AS lat,
                   o_lon.value AS lon
            FROM legislator_terms lt
            JOIN districts d ON d.id = lt.district_id
            LEFT JOIN observations o_ch ON o_ch.district_id = d.id
              AND o_ch.dataset_id = {_DISTRICT_CHAMBER_DATASET}
            LEFT JOIN observations o_dist ON o_dist.district_id = d.id
              AND o_dist.dataset_id = {_DISTANCE_DATASET}
            LEFT JOIN observations o_lat ON o_lat.district_id = d.id
              AND o_lat.dataset_id = {_LAT_DATASET}
            LEFT JOIN observations o_lon ON o_lon.district_id = d.id
              AND o_lon.dataset_id = {_LON_DATASET}
            WHERE lt.legislator_id = ? AND lt.session_id = ?
            """,
            [leg_id, sid],
        ).fetchone()

        committees = conn.execute(
            f"""
            SELECT c.id, c.name, o.value AS role
            FROM committee_memberships cm
            JOIN committees c ON c.id = cm.committee_id
            LEFT JOIN observations o ON o.legislator_id = cm.legislator_id
              AND o.committee_id = cm.committee_id
              AND o.dataset_id = {_ROLE_DATASET}
            WHERE cm.legislator_id = ? AND cm.session_id = ?
            ORDER BY c.name
            """,
            [leg_id, sid],
        ).fetchall()

        ctx = _base(conn, session, [
            ("Home", "/"),
            ("Legislators", f"/legislators?session={session}"),
            (leg[1], None),
        ])
        ctx["leg"] = {"id": leg[0], "name": leg[1]}
        ctx["attrs"] = attrs
        ctx["district"] = (
            {
                "id": district_row[0],
                "name": district_row[1],
                "chamber": district_row[2],
                "distance": district_row[3],
                "lat": district_row[4],
                "lon": district_row[5],
            }
            if district_row
            else None
        )
        ctx["committees"] = [
            {"id": r[0], "name": r[1], "role": r[2] or "Member"} for r in committees
        ]

        vote_rows = conn.execute(
            """
            SELECT rc.roll_call_number, b.bill_code, rc.description,
                   rc.vote_date, rcv.vote, rc.yeas, rc.nays, rc.not_voting
            FROM roll_call_votes rcv
            JOIN roll_calls rc ON rc.id = rcv.roll_call_id
            JOIN bills b ON b.id = rc.bill_id
            WHERE rcv.legislator_id = ? AND rc.session_id = ?
            ORDER BY rc.vote_date DESC, rc.roll_call_number DESC
            """,
            [leg_id, sid],
        ).fetchall()
        vote_tally: dict[str, int] = {}
        for r in vote_rows:
            vote_tally[r[4]] = vote_tally.get(r[4], 0) + 1
        ctx["votes"] = [
            {
                "rc_num": r[0], "bill_code": r[1], "description": r[2],
                "vote_date": r[3], "vote": r[4],
                "yeas": r[5], "nays": r[6], "not_voting": r[7],
            }
            for r in vote_rows
        ]
        ctx["vote_tally"] = vote_tally

        ph = ",".join("?" * len(_LEG_EXTRA_METRICS))
        extras: dict[str, str] = {}
        for row in conn.execute(
            f"""
            SELECT d.metric_name, o.value
            FROM observations o JOIN datasets d ON d.id = o.dataset_id
            WHERE o.legislator_id = ? AND d.metric_name IN ({ph})
            """,
            [leg_id, *_LEG_EXTRA_METRICS],
        ).fetchall():
            extras[row[0]] = row[1]
        ctx["extras"] = extras

        bp_rows = conn.execute(
            """
            SELECT d.metric_name, o.value
            FROM observations o JOIN datasets d ON d.id = o.dataset_id
            WHERE o.legislator_id = ? AND d.metric_name LIKE 'ballotpedia_%'
            """,
            [leg_id],
        ).fetchall()
        ctx["bp"] = {row[0][len("ballotpedia_"):]: row[1] for row in bp_rows}
        return templates.TemplateResponse(request, "legislator.html", ctx)


@app.get("/committees", response_class=HTMLResponse)
def committees(request: Request, session: int = 194, q: str = ""):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        rows = conn.execute(
            f"""
            SELECT c.id, c.name, o_ch.value AS chamber, o_cd.value AS code,
                   COUNT(cm.id) AS member_count
            FROM committees c
            LEFT JOIN observations o_ch ON o_ch.committee_id = c.id
              AND o_ch.dataset_id = {_COMMITTEE_CHAMBER_DATASET}
            LEFT JOIN observations o_cd ON o_cd.committee_id = c.id
              AND o_cd.dataset_id = {_COMMITTEE_CODE_DATASET}
            LEFT JOIN committee_memberships cm ON cm.committee_id = c.id AND cm.session_id = ?
            WHERE c.name ILIKE ?
            GROUP BY c.id, c.name, o_ch.value, o_cd.value
            ORDER BY o_ch.value, c.name
            """,
            [sid, f"%{q}%"],
        ).fetchall()
        items = [
            {"id": r[0], "name": r[1], "chamber": r[2], "code": r[3], "member_count": r[4]}
            for r in rows
        ]
        ctx = _base(conn, session, [("Home", "/"), ("Committees", None)])
        ctx["committees"] = items
        ctx["q"] = q
        return templates.TemplateResponse(request, "committees.html", ctx)


@app.get("/committees/{com_id}", response_class=HTMLResponse)
def committee_detail(request: Request, com_id: int, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        com = conn.execute(
            "SELECT id, name FROM committees WHERE id = ?", [com_id]
        ).fetchone()
        if not com:
            return HTMLResponse("Not found", status_code=404)

        attrs: dict[str, str] = {}
        for row in conn.execute(
            f"""
            SELECT d.metric_name, o.value
            FROM observations o JOIN datasets d ON d.id = o.dataset_id
            WHERE o.committee_id = ? AND d.metric_name IN ('chamber', 'committee_code')
              AND o.legislator_id IS NULL
            """,
            [com_id],
        ).fetchall():
            attrs[row[0]] = row[1]

        members = conn.execute(
            f"""
            SELECT l.id, l.name, o.value AS role
            FROM committee_memberships cm
            JOIN legislators l ON l.id = cm.legislator_id
            LEFT JOIN observations o ON o.legislator_id = cm.legislator_id
              AND o.committee_id = cm.committee_id
              AND o.dataset_id = {_ROLE_DATASET}
            WHERE cm.committee_id = ? AND cm.session_id = ?
            ORDER BY
              CASE WHEN o.value = 'Chair' THEN 0
                   WHEN o.value = 'Vice Chair' THEN 1
                   ELSE 2 END,
              l.name
            """,
            [com_id, sid],
        ).fetchall()

        bills = conn.execute(
            """
            SELECT b.id, b.bill_code,
                   o_t.value AS title,
                   o_u.value AS url
            FROM committee_bills cb
            JOIN bills b ON b.id = cb.bill_id
            LEFT JOIN observations o_t ON o_t.bill_id = cb.bill_id
              AND o_t.dataset_id = (SELECT id FROM datasets WHERE metric_name = 'bill_title' LIMIT 1)
            LEFT JOIN observations o_u ON o_u.bill_id = cb.bill_id
              AND o_u.dataset_id = (SELECT id FROM datasets WHERE metric_name = 'bill_url' LIMIT 1)
            WHERE cb.committee_id = ? AND cb.session_id = ?
            ORDER BY b.bill_code
            """,
            [com_id, sid],
        ).fetchall()

        ctx = _base(conn, session, [
            ("Home", "/"),
            ("Committees", f"/committees?session={session}"),
            (com[1], None),
        ])
        ctx["com"] = {"id": com[0], "name": com[1]}
        ctx["attrs"] = attrs
        ctx["members"] = [
            {"id": r[0], "name": r[1], "role": r[2] or "Member"} for r in members
        ]
        ctx["bills"] = [{"id": r[0], "code": r[1], "title": r[2], "url": r[3]} for r in bills]
        return templates.TemplateResponse(request, "committee.html", ctx)


@app.get("/districts", response_class=HTMLResponse)
def districts(request: Request, session: int = 194, q: str = ""):
    with _conn() as conn:
        rows = conn.execute(
            f"""
            SELECT d.id, d.name, o_ch.value AS chamber
            FROM districts d
            LEFT JOIN observations o_ch ON o_ch.district_id = d.id
              AND o_ch.dataset_id = {_DISTRICT_CHAMBER_DATASET}
            WHERE d.name ILIKE ?
            ORDER BY o_ch.value, d.name
            """,
            [f"%{q}%"],
        ).fetchall()
        items = [{"id": r[0], "name": r[1], "chamber": r[2]} for r in rows]
        ctx = _base(conn, session, [("Home", "/"), ("Districts", None)])
        ctx["districts"] = items
        ctx["q"] = q
        return templates.TemplateResponse(request, "districts.html", ctx)


@app.get("/districts/{dist_id}", response_class=HTMLResponse)
def district_detail(request: Request, dist_id: int, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        dist_row = conn.execute(
            f"""
            SELECT d.id, d.name,
                   o_ch.value AS chamber,
                   o_dist.value AS distance,
                   o_lat.value AS lat,
                   o_lon.value AS lon
            FROM districts d
            LEFT JOIN observations o_ch ON o_ch.district_id = d.id
              AND o_ch.dataset_id = {_DISTRICT_CHAMBER_DATASET}
            LEFT JOIN observations o_dist ON o_dist.district_id = d.id
              AND o_dist.dataset_id = {_DISTANCE_DATASET}
            LEFT JOIN observations o_lat ON o_lat.district_id = d.id
              AND o_lat.dataset_id = {_LAT_DATASET}
            LEFT JOIN observations o_lon ON o_lon.district_id = d.id
              AND o_lon.dataset_id = {_LON_DATASET}
            WHERE d.id = ?
            """,
            [dist_id],
        ).fetchone()
        if not dist_row:
            return HTMLResponse("Not found", status_code=404)

        leg_row = conn.execute(
            f"""
            SELECT l.id, l.name, o_p.value AS party
            FROM legislator_terms lt
            JOIN legislators l ON l.id = lt.legislator_id
            LEFT JOIN observations o_p ON o_p.legislator_id = l.id
              AND o_p.dataset_id = {_PARTY_DATASET}
            WHERE lt.district_id = ? AND lt.session_id = ?
            """,
            [dist_id, sid],
        ).fetchone()

        ctx = _base(conn, session, [
            ("Home", "/"),
            ("Districts", f"/districts?session={session}"),
            (dist_row[1], None),
        ])
        ph = ",".join("?" * len(_DIST_EXTRA_METRICS))
        dist_extras: dict[str, str] = {}
        for row in conn.execute(
            f"""
            SELECT d.metric_name, o.value
            FROM observations o JOIN datasets d ON d.id = o.dataset_id
            WHERE o.district_id = ? AND o.legislator_id IS NULL
              AND d.metric_name IN ({ph})
            """,
            [dist_id, *_DIST_EXTRA_METRICS],
        ).fetchall():
            dist_extras[row[0]] = row[1]
        ctx["extras"] = dist_extras

        ctx["dist"] = {
            "id": dist_row[0],
            "name": dist_row[1],
            "chamber": dist_row[2],
            "distance": dist_row[3],
            "lat": dist_row[4],
            "lon": dist_row[5],
        }
        ctx["legislator"] = (
            {"id": leg_row[0], "name": leg_row[1], "party": leg_row[2]}
            if leg_row
            else None
        )
        return templates.TemplateResponse(request, "district.html", ctx)


@app.get("/bills", response_class=HTMLResponse)
def bills(request: Request, session: int = 194, q: str = ""):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        if q:
            rows = conn.execute(
                f"""
                SELECT b.id, b.bill_code, o_t.value AS title, o_u.value AS url,
                       COUNT(DISTINCT cb.committee_id) AS committee_count,
                       (SELECT COUNT(*) FROM roll_calls rc
                        WHERE rc.bill_id = b.id AND rc.session_id = ?) AS rc_count
                FROM bills b
                LEFT JOIN committee_bills cb ON cb.bill_id = b.id AND cb.session_id = ?
                LEFT JOIN observations o_t ON o_t.bill_id = b.id
                  AND o_t.dataset_id = {_BILL_TITLE_DATASET}
                LEFT JOIN observations o_u ON o_u.bill_id = b.id
                  AND o_u.dataset_id = {_BILL_URL_DATASET}
                WHERE b.bill_code ILIKE ? OR o_t.value ILIKE ?
                GROUP BY b.id, b.bill_code, o_t.value, o_u.value
                ORDER BY b.bill_code
                LIMIT 150
                """,
                [sid, sid, f"%{q}%", f"%{q}%"],
            ).fetchall()
            items = [
                {"id": r[0], "code": r[1], "title": r[2], "url": r[3],
                 "committee_count": r[4], "rc_count": r[5]}
                for r in rows
            ]
        else:
            items = []

        total = conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0]
        ctx = _base(conn, session, [("Home", "/"), ("Bills", None)])
        ctx["items"] = items
        ctx["q"] = q
        ctx["total"] = total
        return templates.TemplateResponse(request, "bills.html", ctx)


@app.get("/bills/{bill_id}", response_class=HTMLResponse)
def bill_detail(request: Request, bill_id: int, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)
        bill_row = conn.execute(
            f"""
            SELECT b.id, b.bill_code, o_t.value AS title, o_u.value AS url
            FROM bills b
            LEFT JOIN observations o_t ON o_t.bill_id = b.id
              AND o_t.dataset_id = {_BILL_TITLE_DATASET}
            LEFT JOIN observations o_u ON o_u.bill_id = b.id
              AND o_u.dataset_id = {_BILL_URL_DATASET}
            WHERE b.id = ?
            """,
            [bill_id],
        ).fetchone()
        if not bill_row:
            return HTMLResponse("Not found", status_code=404)

        committees = conn.execute(
            """
            SELECT c.id, c.name FROM committee_bills cb
            JOIN committees c ON c.id = cb.committee_id
            WHERE cb.bill_id = ? AND cb.session_id = ?
            """,
            [bill_id, sid],
        ).fetchall()

        roll_calls = conn.execute(
            """
            SELECT rc.roll_call_number, rc.description, rc.vote_date,
                   rc.yeas, rc.nays, rc.not_voting
            FROM roll_calls rc
            WHERE rc.bill_id = ? AND rc.session_id = ?
            ORDER BY rc.vote_date DESC
            """,
            [bill_id, sid],
        ).fetchall()

        ctx = _base(conn, session, [
            ("Home", "/"),
            ("Bills", f"/bills?session={session}"),
            (bill_row[1], None),
        ])
        ctx["bill"] = {
            "id": bill_row[0], "code": bill_row[1],
            "title": bill_row[2], "url": bill_row[3],
        }
        history_row = conn.execute(
            f"""
            SELECT o.value FROM observations o
            WHERE o.bill_id = ? AND o.dataset_id = {_BILL_HISTORY_DATASET}
            LIMIT 1
            """,
            [bill_id],
        ).fetchone()
        ctx["committees"] = [{"id": r[0], "name": r[1]} for r in committees]
        ctx["roll_calls"] = [
            {"rc_num": r[0], "description": r[1], "vote_date": r[2],
             "yeas": r[3], "nays": r[4], "not_voting": r[5]}
            for r in roll_calls
        ]
        ctx["history"] = _parse_history(history_row[0]) if history_row else []
        return templates.TemplateResponse(request, "bill.html", ctx)


@app.get("/graph", response_class=HTMLResponse)
def graph(request: Request, session: int = 194):
    with _conn() as conn:
        sid = _get_session_id(conn, session)

        leg_rows = conn.execute(
            f"""
            SELECT l.id, l.name, o_p.value AS party
            FROM legislators l
            JOIN legislator_terms lt ON lt.legislator_id = l.id AND lt.session_id = ?
            LEFT JOIN observations o_p ON o_p.legislator_id = l.id
              AND o_p.dataset_id = {_PARTY_DATASET}
            ORDER BY l.name
            """,
            [sid],
        ).fetchall()

        com_rows = conn.execute(
            f"""
            SELECT DISTINCT c.id, c.name, o_ch.value AS chamber
            FROM committees c
            JOIN committee_memberships cm ON cm.committee_id = c.id AND cm.session_id = ?
            LEFT JOIN observations o_ch ON o_ch.committee_id = c.id
              AND o_ch.dataset_id = {_COMMITTEE_CHAMBER_DATASET}
            ORDER BY c.name
            """,
            [sid],
        ).fetchall()

        edge_rows = conn.execute(
            """
            SELECT DISTINCT legislator_id, committee_id
            FROM committee_memberships WHERE session_id = ?
            """,
            [sid],
        ).fetchall()

        nodes = []
        for r in leg_rows:
            party = r[2] or ""
            color = "#93c5fd" if party == "D" else "#fca5a5" if party == "R" else "#d1d5db"
            nodes.append({
                "data": {
                    "id": f"l{r[0]}",
                    "label": r[1],
                    "type": "legislator",
                    "url": f"/legislators/{r[0]}?session={session}",
                    "party": party,
                },
                "style": {"background-color": color},
            })
        for r in com_rows:
            chamber = r[2] or ""
            color = "#86efac" if chamber == "House" else "#c4b5fd" if chamber == "Senate" else "#fde68a"
            nodes.append({
                "data": {
                    "id": f"c{r[0]}",
                    "label": r[1],
                    "type": "committee",
                    "url": f"/committees/{r[0]}?session={session}",
                    "chamber": chamber,
                },
                "style": {"background-color": color},
            })

        edges = [
            {"data": {"source": f"l{r[0]}", "target": f"c{r[1]}"}}
            for r in edge_rows
        ]

        ctx = _base(conn, session, [("Home", "/"), ("Graph", None)])
        ctx["graph_data"] = json.dumps(nodes + edges)
        return templates.TemplateResponse(request, "graph.html", ctx)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MA Legislative Warehouse web UI")
    parser.add_argument("--port", type=int, default=8003)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    if not args.no_browser:
        webbrowser.open(f"http://localhost:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port)
