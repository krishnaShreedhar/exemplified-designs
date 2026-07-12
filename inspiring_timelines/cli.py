#!/usr/bin/env python3
"""
Inspiring Timelines — CLI entry point.

Usage
-----
  # Initialise a fresh database
  python cli.py init [--db timelines.db]

  # Import a markdown timeline file
  python cli.py import examples/personal_goals.md [--db timelines.db]

  # List all timelines, goals, events, milestones
  python cli.py list [--db timelines.db] [--timeline "My Goals"]

  # Show back-calculation status for all/one goal
  python cli.py status [--db timelines.db] [--timeline "My Goals"] [--goal "LeetCode"]

  # Log progress for a goal
  python cli.py log "LeetCode Practice" 60 [--timeline "My Goals"] [--date 2025-03-15] [--notes "good week"] [--db ...]

  # Mark a milestone as achieved
  python cli.py achieve "First 100 Problems" --timeline "My Goals" [--db ...]

  # Render interactive HTML
  python cli.py visualize [--db timelines.db] [--timeline "My Goals"] [--output timeline.html]

  # Export a timeline back to markdown
  python cli.py export "My Goals" [--output my_goals.md] [--db timelines.db]

  # Merge two timelines into a combined one
  python cli.py merge "Personal Goals" "Partner Goals" --name "Family Goals" [--db ...]
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

# Allow running from project root without installation
_HERE = Path(__file__).parent
sys.path.insert(0, str(_HERE))

from src.db import database as db
from src.parser.md_parser import parse_file, export_to_markdown, ParseError
from src.engine.formula import calculate_all
from src.viz.renderer import render

DEFAULT_DB = str(_HERE / "timelines.db")


# ── Subcommand handlers ───────────────────────────────────────────────────────

def cmd_init(args):
    db.init_db(args.db)
    print(f"Database initialised: {args.db}")


def cmd_import(args):
    db.init_db(args.db)
    try:
        parsed = parse_file(args.file)
    except (ParseError, FileNotFoundError) as e:
        _die(str(e))

    meta = parsed.meta
    tl_id = db.upsert_timeline(
        args.db,
        name=meta.name,
        type_=meta.type,
        description=meta.description,
        file_path=str(Path(args.file).resolve()),
        persons=meta.persons,
    )
    if meta.source_timelines:
        try:
            db.set_combined_sources(args.db, meta.name, meta.source_timelines)
        except ValueError as e:
            print(f"  Warning: could not set combined sources — {e}")

    for g in parsed.goals:
        db.upsert_goal(
            args.db,
            timeline_name=meta.name,
            name=g.name,
            category=g.category,
            goal_type=g.goal_type,
            start_date=g.start,
            end_date=g.deadline,
            target_value=g.target,
            current_value=g.current,
            unit=g.unit,
            recurrence=g.recurrence,
            formula_params=g.formula_params,
            notes=g.notes,
        )

    for e in parsed.events:
        db.upsert_event(
            args.db,
            timeline_name=meta.name,
            name=e.name,
            category=e.category,
            event_type=e.event_type,
            start_date=e.start_date,
            end_date=e.end_date or None,
            duration_hours=e.duration_hours,
            recurrence_rule=e.recurrence_rule,
            linked_goal_name=e.linked_goal,
            persons=e.persons,
            notes=e.notes,
        )

    for m in parsed.milestones:
        db.upsert_milestone(
            args.db,
            timeline_name=meta.name,
            name=m.name,
            target_date=m.target_date,
            goal_name=m.goal,
            achieved=m.achieved,
            notes=m.notes,
        )

    for entry in parsed.progress:
        if entry.goal:
            try:
                db.log_progress(
                    args.db,
                    timeline_name=meta.name,
                    goal_name=entry.goal,
                    value=entry.value,
                    recorded_date=entry.recorded_date,
                    notes=entry.notes,
                )
            except ValueError as exc:
                print(f"  Warning (progress entry skipped): {exc}")

    print(f"Imported '{meta.name}' → "
          f"{len(parsed.goals)} goals, {len(parsed.events)} events, "
          f"{len(parsed.milestones)} milestones, {len(parsed.progress)} progress entries.")


def cmd_list(args):
    db.init_db(args.db)
    if args.timeline:
        _print_timeline_detail(args.db, args.timeline)
    else:
        timelines = db.get_timelines(args.db)
        if not timelines:
            print("No timelines found. Use `import` to add one.")
            return
        for t in timelines:
            persons = t.get("persons_str") or "—"
            print(f"  [{t['type']:10s}] {t['name']!r:40s}  persons: {persons}")
        print(f"\n{len(timelines)} timeline(s). Use --timeline <name> for details.")


def _print_timeline_detail(db_path, tl_name):
    goals = db.get_goals(db_path, tl_name)
    events = db.get_events(db_path, tl_name)
    milestones = db.get_milestones(db_path, tl_name)
    print(f"\n=== {tl_name} ===")
    print(f"\nGoals ({len(goals)}):")
    for g in goals:
        pct = g["current_value"] / g["target_value"] * 100 if g["target_value"] else 0
        print(f"  {g['name']:40s} {g['current_value']:.1f}/{g['target_value']:.1f} {g['unit']}"
              f"  ({pct:.1f}%)  deadline: {g['end_date']}")
    print(f"\nEvents ({len(events)}):")
    for e in events:
        print(f"  {e['start_date']}  {e['name']:40s} [{e['category']}]")
    print(f"\nMilestones ({len(milestones)}):")
    for m in milestones:
        status = "✅" if m["achieved"] else "⏳"
        print(f"  {status} {m['target_date']}  {m['name']}")


def cmd_status(args):
    db.init_db(args.db)
    goals = db.get_goals(args.db, args.timeline or None)
    if args.goal:
        goals = [g for g in goals if args.goal.lower() in g["name"].lower()]
    if not goals:
        print("No goals found.")
        return

    today = date.today()
    calcs = calculate_all(goals, today)
    for name, calc in calcs.items():
        print()
        for line in calc.summary_lines:
            print(f"  {line}")
        print(f"  {'—'*60}")


def cmd_log(args):
    db.init_db(args.db)
    tl_name = args.timeline
    if not tl_name:
        timelines = db.get_timelines(args.db)
        # Find timeline containing the goal
        for t in timelines:
            goals = db.get_goals(args.db, t["name"])
            if any(g["name"] == args.goal for g in goals):
                tl_name = t["name"]
                break
    if not tl_name:
        _die(f"Goal {args.goal!r} not found. Specify --timeline.")

    entry_id = db.log_progress(
        args.db,
        timeline_name=tl_name,
        goal_name=args.goal,
        value=float(args.value),
        recorded_date=args.date or date.today().isoformat(),
        notes=args.notes,
    )
    print(f"Progress logged (entry #{entry_id}): '{args.goal}' = {args.value}"
          + (f" on {args.date}" if args.date else ""))


def cmd_achieve(args):
    db.init_db(args.db)
    db.mark_milestone_achieved(args.db, args.timeline, args.milestone)
    print(f"Milestone '{args.milestone}' marked as achieved.")


def cmd_visualize(args):
    db.init_db(args.db)
    tl_name = args.timeline

    if tl_name:
        goals = db.get_goals(args.db, tl_name)
        events = db.get_events(args.db, tl_name)
        milestones = db.get_milestones(args.db, tl_name)
    else:
        goals = db.get_goals(args.db)
        events = db.get_events(args.db)
        milestones = db.get_milestones(args.db)
        timelines = db.get_timelines(args.db)
        tl_name = timelines[0]["name"] if timelines else "All Timelines"

    progress_map: dict = {}
    for g in goals:
        try:
            tl = g.get("timeline_name", tl_name)
            progress_map[g["name"]] = db.get_progress(args.db, tl, g["name"])
        except Exception:
            progress_map[g["name"]] = []

    out = Path(args.output)
    path = render(
        goals=goals,
        events=events,
        milestones=milestones,
        progress_map=progress_map,
        timeline_name=tl_name,
        output_path=out,
    )
    print(f"Visualization saved → {path.resolve()}")
    if args.open:
        import webbrowser
        webbrowser.open(path.resolve().as_uri())


def cmd_export(args):
    db.init_db(args.db)
    data = db.export_timeline_data(args.db, args.timeline)
    md = export_to_markdown(data)
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
        print(f"Exported '{args.timeline}' → {args.output}")
    else:
        print(md)


def cmd_merge(args):
    db.init_db(args.db)
    tl_id = db.merge_timelines(args.db, args.timelines, args.name)
    print(f"Combined timeline '{args.name}' created (id={tl_id}).")


# ── Argument parser ───────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="inspiring-timelines",
        description="Plan, track, and visualise long-term goals.",
    )
    p.add_argument("--db", default=DEFAULT_DB, metavar="PATH",
                   help=f"SQLite database path (default: {DEFAULT_DB})")

    sub = p.add_subparsers(dest="command", required=True)

    # init
    sub.add_parser("init", help="Initialise the database")

    # import
    imp = sub.add_parser("import", help="Import a markdown timeline file")
    imp.add_argument("file", help="Path to markdown file")

    # list
    lst = sub.add_parser("list", help="List timelines / goals / events")
    lst.add_argument("--timeline", "-t", help="Show detail for one timeline")

    # status
    sta = sub.add_parser("status", help="Show goal back-calculations")
    sta.add_argument("--timeline", "-t", help="Filter by timeline")
    sta.add_argument("--goal", "-g", help="Filter by goal name (substring match)")

    # log
    log = sub.add_parser("log", help="Log progress for a goal")
    log.add_argument("goal", help="Goal name (exact)")
    log.add_argument("value", type=float, help="Current cumulative value")
    log.add_argument("--timeline", "-t", help="Timeline name (auto-detected if omitted)")
    log.add_argument("--date", "-d", help="Recording date YYYY-MM-DD (default: today)")
    log.add_argument("--notes", "-n", help="Optional notes")

    # achieve
    ach = sub.add_parser("achieve", help="Mark a milestone as achieved")
    ach.add_argument("milestone", help="Milestone name")
    ach.add_argument("--timeline", "-t", required=True, help="Timeline name")

    # visualize
    viz = sub.add_parser("visualize", help="Render interactive HTML timeline")
    viz.add_argument("--timeline", "-t", help="Timeline name (all if omitted)")
    viz.add_argument("--output", "-o", default="timeline.html", help="Output HTML file")
    viz.add_argument("--open", action="store_true", help="Open in browser after rendering")

    # export
    exp = sub.add_parser("export", help="Export timeline back to markdown")
    exp.add_argument("timeline", help="Timeline name")
    exp.add_argument("--output", "-o", help="Output .md file (stdout if omitted)")

    # merge
    mrg = sub.add_parser("merge", help="Merge timelines into a combined one")
    mrg.add_argument("timelines", nargs="+", help="Source timeline names")
    mrg.add_argument("--name", "-n", required=True, help="Name for the combined timeline")

    return p


def _die(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(1)


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "init":      cmd_init,
        "import":    cmd_import,
        "list":      cmd_list,
        "status":    cmd_status,
        "log":       cmd_log,
        "achieve":   cmd_achieve,
        "visualize": cmd_visualize,
        "export":    cmd_export,
        "merge":     cmd_merge,
    }

    handler = dispatch.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
