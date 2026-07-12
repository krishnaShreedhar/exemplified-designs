"""
SQLite persistence layer.

All public functions accept a db_path (str | Path) and return plain Python
dicts / lists so callers never import sqlite3 directly.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


# ── Connection helpers ────────────────────────────────────────────────────────

@contextmanager
def _connect(db_path: str | Path):
    con = sqlite3.connect(str(db_path))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db(db_path: str | Path) -> None:
    """Create all tables from schema.sql (idempotent)."""
    schema = _SCHEMA_PATH.read_text()
    with _connect(db_path) as con:
        con.executescript(schema)


# ── Persons ───────────────────────────────────────────────────────────────────

def upsert_person(db_path, name: str, color: str = "#4A90D9") -> int:
    with _connect(db_path) as con:
        cur = con.execute(
            "INSERT INTO persons (name, color) VALUES (?, ?)"
            " ON CONFLICT(name) DO UPDATE SET color=excluded.color",
            (name, color),
        )
        return cur.lastrowid or _person_id(con, name)


def _person_id(con: sqlite3.Connection, name: str) -> int:
    row = con.execute("SELECT id FROM persons WHERE name=?", (name,)).fetchone()
    if not row:
        raise ValueError(f"Person not found: {name!r}")
    return row["id"]


# ── Timelines ─────────────────────────────────────────────────────────────────

def upsert_timeline(
    db_path,
    name: str,
    type_: str = "individual",
    description: str | None = None,
    file_path: str | None = None,
    persons: list[dict] | None = None,
) -> int:
    with _connect(db_path) as con:
        today = date.today().isoformat()
        cur = con.execute(
            """INSERT INTO timelines (name, type, description, file_path, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET
                   type=excluded.type,
                   description=excluded.description,
                   file_path=excluded.file_path,
                   updated_at=excluded.updated_at""",
            (name, type_, description, file_path, today),
        )
        tl_id = cur.lastrowid or _timeline_id(con, name)

        if persons:
            for p in persons:
                pid = _upsert_person_in_con(con, p["name"], p.get("color", "#4A90D9"))
                con.execute(
                    "INSERT OR IGNORE INTO timeline_persons (timeline_id, person_id) VALUES (?,?)",
                    (tl_id, pid),
                )
        return tl_id


def _upsert_person_in_con(con, name, color):
    con.execute(
        "INSERT INTO persons (name, color) VALUES (?, ?)"
        " ON CONFLICT(name) DO UPDATE SET color=excluded.color",
        (name, color),
    )
    return con.execute("SELECT id FROM persons WHERE name=?", (name,)).fetchone()["id"]


def _timeline_id(con: sqlite3.Connection, name: str) -> int:
    row = con.execute("SELECT id FROM timelines WHERE name=?", (name,)).fetchone()
    if not row:
        raise ValueError(f"Timeline not found: {name!r}")
    return row["id"]


def get_timelines(db_path) -> list[dict]:
    with _connect(db_path) as con:
        rows = con.execute(
            """SELECT t.*, GROUP_CONCAT(p.name, ', ') AS persons_str
               FROM timelines t
               LEFT JOIN timeline_persons tp ON tp.timeline_id = t.id
               LEFT JOIN persons p           ON p.id = tp.person_id
               GROUP BY t.id ORDER BY t.name"""
        ).fetchall()
        return [dict(r) for r in rows]


def set_combined_sources(db_path, combined_name: str, source_names: list[str]) -> None:
    with _connect(db_path) as con:
        cid = _timeline_id(con, combined_name)
        con.execute("DELETE FROM combined_sources WHERE combined_id=?", (cid,))
        for sn in source_names:
            sid = _timeline_id(con, sn)
            con.execute(
                "INSERT OR IGNORE INTO combined_sources VALUES (?,?)", (cid, sid)
            )


# ── Goals ─────────────────────────────────────────────────────────────────────

def upsert_goal(
    db_path,
    timeline_name: str,
    name: str,
    category: str,
    goal_type: str,
    start_date: str,
    end_date: str,
    target_value: float,
    current_value: float,
    unit: str,
    recurrence: str,
    formula_params: dict,
    notes: str | None = None,
) -> int:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        today = date.today().isoformat()
        cur = con.execute(
            """INSERT INTO goals
               (timeline_id, name, category, goal_type, start_date, end_date,
                target_value, current_value, unit, recurrence, formula_params, notes, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(timeline_id, name) DO UPDATE SET
                   category=excluded.category,
                   goal_type=excluded.goal_type,
                   start_date=excluded.start_date,
                   end_date=excluded.end_date,
                   target_value=excluded.target_value,
                   current_value=excluded.current_value,
                   unit=excluded.unit,
                   recurrence=excluded.recurrence,
                   formula_params=excluded.formula_params,
                   notes=excluded.notes,
                   updated_at=excluded.updated_at""",
            (
                tl_id, name, category, goal_type, start_date, end_date,
                target_value, current_value, unit, recurrence,
                json.dumps(formula_params), notes, today,
            ),
        )
        # Clear cached short-term targets when goal changes
        gid = cur.lastrowid or _goal_id(con, tl_id, name)
        con.execute("DELETE FROM short_term_targets WHERE goal_id=?", (gid,))
        return gid


def _goal_id(con, timeline_id: int, name: str) -> int:
    row = con.execute(
        "SELECT id FROM goals WHERE timeline_id=? AND name=?", (timeline_id, name)
    ).fetchone()
    if not row:
        raise ValueError(f"Goal not found: {name!r}")
    return row["id"]


def get_goals(db_path, timeline_name: str | None = None) -> list[dict]:
    with _connect(db_path) as con:
        if timeline_name:
            tl_id = _timeline_id(con, timeline_name)
            rows = con.execute(
                "SELECT g.*, t.name AS timeline_name FROM goals g"
                " JOIN timelines t ON t.id=g.timeline_id WHERE g.timeline_id=?"
                " ORDER BY g.start_date",
                (tl_id,),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT g.*, t.name AS timeline_name FROM goals g"
                " JOIN timelines t ON t.id=g.timeline_id ORDER BY g.start_date"
            ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["formula_params"] = json.loads(d["formula_params"] or "{}")
            result.append(d)
        return result


def update_goal_current_value(db_path, timeline_name: str, goal_name: str, value: float) -> None:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        con.execute(
            "UPDATE goals SET current_value=?, updated_at=? WHERE timeline_id=? AND name=?",
            (value, date.today().isoformat(), tl_id, goal_name),
        )


# ── Goal Progress ─────────────────────────────────────────────────────────────

def log_progress(
    db_path,
    timeline_name: str,
    goal_name: str,
    value: float,
    recorded_date: str | None = None,
    notes: str | None = None,
) -> int:
    recorded_date = recorded_date or date.today().isoformat()
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        gid = _goal_id(con, tl_id, goal_name)

        prev = con.execute(
            "SELECT value FROM goal_progress WHERE goal_id=? ORDER BY recorded_date DESC LIMIT 1",
            (gid,),
        ).fetchone()
        delta = value - (prev["value"] if prev else 0)

        cur = con.execute(
            "INSERT INTO goal_progress (goal_id, recorded_date, value, delta, notes) VALUES (?,?,?,?,?)",
            (gid, recorded_date, value, delta, notes),
        )
        con.execute(
            "UPDATE goals SET current_value=?, updated_at=? WHERE id=?",
            (value, date.today().isoformat(), gid),
        )
        return cur.lastrowid


def get_progress(db_path, timeline_name: str, goal_name: str) -> list[dict]:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        gid = _goal_id(con, tl_id, goal_name)
        rows = con.execute(
            "SELECT * FROM goal_progress WHERE goal_id=? ORDER BY recorded_date",
            (gid,),
        ).fetchall()
        return [dict(r) for r in rows]


# ── Events ────────────────────────────────────────────────────────────────────

def upsert_event(
    db_path,
    timeline_name: str,
    name: str,
    category: str,
    event_type: str,
    start_date: str,
    end_date: str | None = None,
    duration_hours: float | None = None,
    recurrence_rule: str | None = None,
    linked_goal_name: str | None = None,
    persons: list[str] | None = None,
    notes: str | None = None,
) -> int:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        linked_goal_id = None
        if linked_goal_name:
            row = con.execute(
                "SELECT id FROM goals WHERE timeline_id=? AND name=?",
                (tl_id, linked_goal_name),
            ).fetchone()
            linked_goal_id = row["id"] if row else None

        cur = con.execute(
            """INSERT INTO events
               (timeline_id, name, category, event_type, start_date, end_date,
                duration_hours, recurrence_rule, linked_goal_id, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT DO NOTHING""",
            (
                tl_id, name, category, event_type, start_date, end_date,
                duration_hours, recurrence_rule, linked_goal_id, notes,
            ),
        )
        ev_id = cur.lastrowid
        if not ev_id:
            row = con.execute(
                "SELECT id FROM events WHERE timeline_id=? AND name=? AND start_date=?",
                (tl_id, name, start_date),
            ).fetchone()
            ev_id = row["id"] if row else None

        if ev_id and persons:
            for pname in persons:
                pid = _upsert_person_in_con(con, pname, "#888888")
                con.execute(
                    "INSERT OR IGNORE INTO event_persons VALUES (?,?)", (ev_id, pid)
                )
        return ev_id


def get_events(db_path, timeline_name: str | None = None) -> list[dict]:
    with _connect(db_path) as con:
        if timeline_name:
            tl_id = _timeline_id(con, timeline_name)
            rows = con.execute(
                """SELECT e.*, t.name AS timeline_name,
                          GROUP_CONCAT(p.name, ', ') AS persons_str
                   FROM events e
                   JOIN timelines t ON t.id=e.timeline_id
                   LEFT JOIN event_persons ep ON ep.event_id=e.id
                   LEFT JOIN persons p        ON p.id=ep.person_id
                   WHERE e.timeline_id=?
                   GROUP BY e.id ORDER BY e.start_date""",
                (tl_id,),
            ).fetchall()
        else:
            rows = con.execute(
                """SELECT e.*, t.name AS timeline_name,
                          GROUP_CONCAT(p.name, ', ') AS persons_str
                   FROM events e
                   JOIN timelines t ON t.id=e.timeline_id
                   LEFT JOIN event_persons ep ON ep.event_id=e.id
                   LEFT JOIN persons p        ON p.id=ep.person_id
                   GROUP BY e.id ORDER BY e.start_date"""
            ).fetchall()
        return [dict(r) for r in rows]


# ── Milestones ────────────────────────────────────────────────────────────────

def upsert_milestone(
    db_path,
    timeline_name: str,
    name: str,
    target_date: str,
    goal_name: str | None = None,
    achieved: bool = False,
    achieved_at: str | None = None,
    notes: str | None = None,
) -> int:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        goal_id = None
        if goal_name:
            row = con.execute(
                "SELECT id FROM goals WHERE timeline_id=? AND name=?", (tl_id, goal_name)
            ).fetchone()
            goal_id = row["id"] if row else None
        cur = con.execute(
            """INSERT INTO milestones (timeline_id, goal_id, name, target_date, achieved, achieved_at, notes)
               VALUES (?,?,?,?,?,?,?)
               ON CONFLICT DO NOTHING""",
            (tl_id, goal_id, name, target_date, int(achieved), achieved_at, notes),
        )
        return cur.lastrowid or 0


def get_milestones(db_path, timeline_name: str | None = None) -> list[dict]:
    with _connect(db_path) as con:
        if timeline_name:
            tl_id = _timeline_id(con, timeline_name)
            rows = con.execute(
                "SELECT m.*, t.name AS timeline_name, g.name AS goal_name"
                " FROM milestones m JOIN timelines t ON t.id=m.timeline_id"
                " LEFT JOIN goals g ON g.id=m.goal_id"
                " WHERE m.timeline_id=? ORDER BY m.target_date",
                (tl_id,),
            ).fetchall()
        else:
            rows = con.execute(
                "SELECT m.*, t.name AS timeline_name, g.name AS goal_name"
                " FROM milestones m JOIN timelines t ON t.id=m.timeline_id"
                " LEFT JOIN goals g ON g.id=m.goal_id ORDER BY m.target_date"
            ).fetchall()
        return [dict(r) for r in rows]


def mark_milestone_achieved(db_path, timeline_name: str, milestone_name: str) -> None:
    with _connect(db_path) as con:
        tl_id = _timeline_id(con, timeline_name)
        con.execute(
            "UPDATE milestones SET achieved=1, achieved_at=? WHERE timeline_id=? AND name=?",
            (date.today().isoformat(), tl_id, milestone_name),
        )


# ── Merge timelines ───────────────────────────────────────────────────────────

def merge_timelines(db_path, source_names: list[str], combined_name: str) -> int:
    """Create a 'combined' timeline that references multiple sources."""
    with _connect(db_path) as con:
        # Collect all persons from sources
        persons = []
        for sn in source_names:
            sid = _timeline_id(con, sn)
            rows = con.execute(
                "SELECT p.name, p.color FROM persons p"
                " JOIN timeline_persons tp ON tp.person_id=p.id"
                " WHERE tp.timeline_id=?",
                (sid,),
            ).fetchall()
            persons.extend([dict(r) for r in rows])

    tl_id = upsert_timeline(
        db_path, combined_name, type_="combined", persons=persons
    )
    set_combined_sources(db_path, combined_name, source_names)
    return tl_id


# ── Export timeline data ──────────────────────────────────────────────────────

def export_timeline_data(db_path, timeline_name: str) -> dict:
    """Return all data for a timeline as a plain dict (for markdown export)."""
    timelines = get_timelines(db_path)
    tl = next((t for t in timelines if t["name"] == timeline_name), None)
    if not tl:
        raise ValueError(f"Timeline not found: {timeline_name!r}")

    goals_list = get_goals(db_path, timeline_name)
    events_list = get_events(db_path, timeline_name)
    milestones_list = get_milestones(db_path, timeline_name)

    progress = {}
    for g in goals_list:
        progress[g["name"]] = get_progress(db_path, timeline_name, g["name"])

    return {
        "timeline": tl,
        "goals": goals_list,
        "events": events_list,
        "milestones": milestones_list,
        "progress": progress,
    }


# ── Short-term target cache ───────────────────────────────────────────────────

def cache_short_term_targets(db_path, goal_id: int, targets: list[dict]) -> None:
    """Persist computed short-term targets. Clears old cache first."""
    with _connect(db_path) as con:
        con.execute("DELETE FROM short_term_targets WHERE goal_id=?", (goal_id,))
        con.executemany(
            "INSERT INTO short_term_targets (goal_id, period_type, period_label, target_value, actual_value)"
            " VALUES (?,?,?,?,?)",
            [
                (goal_id, t["period_type"], t["period_label"], t["target_value"], t.get("actual_value"))
                for t in targets
            ],
        )
