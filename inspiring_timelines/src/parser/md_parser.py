"""
Markdown parser for Inspiring Timelines.

## File format

```
---
timeline: "My Goals"
owner: Shreedhar
type: individual          # individual | combined
persons:
  - name: Shreedhar
    color: "#4A90D9"
  - name: Partner
    color: "#E94B6E"
source_timelines:         # only for combined type
  - Personal Goals
  - Partner Goals
---

## Goals

### LeetCode Practice

```yaml
category: career
goal_type: linear         # linear | financial | habit | countdown
start: 2025-01-01
deadline: 2025-06-01
target: 250
unit: problems
current: 45
recurrence: daily         # daily | weekly | monthly | yearly
notes: Interview prep
```

## Events

### Doctor Appointment

```yaml
event_type: one_time      # one_time | duration | recurring
category: health
date: 2025-03-15          # for one_time events
# start / end              # for duration events
duration: 2h              # optional
persons:
  - Shreedhar
notes: Annual checkup
recurrence: yearly        # only for recurring events
```

## Milestones

### First 100 Problems

```yaml
date: 2025-04-15
goal: LeetCode Practice
achieved: false
notes: ""
```

## Progress

### 2025-03-10

```yaml
goal: LeetCode Practice
value: 45
notes: "Steady week"
```
```

Sections are case-insensitive. Items within a section are identified by
H3 headers (###). Each item must have exactly one fenced ```yaml block.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml


# ── Data classes (intermediate representation) ────────────────────────────────

@dataclass
class TimelineMeta:
    name: str
    owner: str = ""
    type: str = "individual"
    description: str = ""
    persons: list[dict] = field(default_factory=list)
    source_timelines: list[str] = field(default_factory=list)


@dataclass
class GoalDef:
    name: str
    category: str = "general"
    goal_type: str = "linear"
    start: str = ""
    deadline: str = ""
    target: float = 0.0
    unit: str = "units"
    current: float = 0.0
    recurrence: str = "daily"
    formula_params: dict = field(default_factory=dict)
    notes: str = ""


@dataclass
class EventDef:
    name: str
    event_type: str = "one_time"
    category: str = "general"
    start_date: str = ""
    end_date: str = ""
    duration_hours: float | None = None
    persons: list[str] = field(default_factory=list)
    recurrence_rule: str | None = None
    linked_goal: str | None = None
    notes: str = ""


@dataclass
class MilestoneDef:
    name: str
    target_date: str = ""
    goal: str | None = None
    achieved: bool = False
    notes: str = ""


@dataclass
class ProgressEntry:
    recorded_date: str
    goal: str = ""
    value: float = 0.0
    notes: str = ""


@dataclass
class ParsedTimeline:
    meta: TimelineMeta
    goals: list[GoalDef] = field(default_factory=list)
    events: list[EventDef] = field(default_factory=list)
    milestones: list[MilestoneDef] = field(default_factory=list)
    progress: list[ProgressEntry] = field(default_factory=list)


# ── Regex patterns ────────────────────────────────────────────────────────────

_FRONT_MATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_H2_SPLIT_RE = re.compile(r"^##\s+(.+)$", re.MULTILINE)
_H3_SPLIT_RE = re.compile(r"^###\s+(.+)$", re.MULTILINE)
_YAML_BLOCK_RE = re.compile(r"```yaml\s*\n(.*?)```", re.DOTALL)


# ── Public API ────────────────────────────────────────────────────────────────

def parse_file(path: str) -> ParsedTimeline:
    """Parse a markdown timeline file and return a ParsedTimeline."""
    with open(path, encoding="utf-8") as f:
        content = f.read()
    return parse_text(content, source_path=path)


def parse_text(content: str, source_path: str = "") -> ParsedTimeline:
    """Parse markdown text. source_path is used only for error messages."""
    front_matter_match = _FRONT_MATTER_RE.match(content)
    if not front_matter_match:
        raise ParseError(f"Missing YAML front matter in {source_path!r}")

    raw_meta = yaml.safe_load(front_matter_match.group(1))
    meta = _build_meta(raw_meta)
    body = content[front_matter_match.end():]

    sections = _split_sections(body)

    goals: list[GoalDef] = []
    events: list[EventDef] = []
    milestones: list[MilestoneDef] = []
    progress: list[ProgressEntry] = []

    for section_name, section_body in sections.items():
        key = section_name.lower()
        items = _split_items(section_body)
        if key in ("goals", "goal"):
            for item_name, item_yaml in items.items():
                goals.append(_build_goal(item_name, item_yaml))
        elif key in ("events", "event"):
            for item_name, item_yaml in items.items():
                events.append(_build_event(item_name, item_yaml))
        elif key in ("milestones", "milestone"):
            for item_name, item_yaml in items.items():
                milestones.append(_build_milestone(item_name, item_yaml))
        elif key in ("progress", "log"):
            for item_name, item_yaml in items.items():
                progress.append(_build_progress(item_name, item_yaml))

    return ParsedTimeline(
        meta=meta,
        goals=goals,
        events=events,
        milestones=milestones,
        progress=progress,
    )


# ── Builder helpers ───────────────────────────────────────────────────────────

def _build_meta(raw: dict) -> TimelineMeta:
    persons_raw = raw.get("persons", [])
    persons = []
    for p in persons_raw:
        if isinstance(p, str):
            persons.append({"name": p, "color": "#4A90D9"})
        elif isinstance(p, dict):
            persons.append({"name": p.get("name", ""), "color": p.get("color", "#4A90D9")})

    if not persons and raw.get("owner"):
        persons = [{"name": raw["owner"], "color": "#4A90D9"}]

    return TimelineMeta(
        name=str(raw.get("timeline", raw.get("name", "Untitled"))),
        owner=str(raw.get("owner", "")),
        type=str(raw.get("type", "individual")),
        description=str(raw.get("description", "")),
        persons=persons,
        source_timelines=raw.get("source_timelines", []),
    )


def _build_goal(name: str, d: dict) -> GoalDef:
    # Pull out formula-specific params not in the fixed schema
    reserved = {"category", "goal_type", "type", "start", "deadline", "target",
                 "unit", "current", "recurrence", "notes"}
    formula_params = {k: v for k, v in d.items() if k not in reserved}

    return GoalDef(
        name=name,
        category=str(d.get("category", "general")),
        goal_type=str(d.get("goal_type", d.get("type", "linear"))),
        start=_as_str(d.get("start", "")),
        deadline=_as_str(d.get("deadline", d.get("end", ""))),
        target=float(d.get("target", 0)),
        unit=str(d.get("unit", "units")),
        current=float(d.get("current", 0)),
        recurrence=str(d.get("recurrence", "daily")),
        formula_params=formula_params,
        notes=str(d.get("notes", "")),
    )


def _build_event(name: str, d: dict) -> EventDef:
    # Support both 'date' (one_time) and 'start'/'end' (duration)
    event_type = str(d.get("event_type", d.get("type", "one_time")))
    start_date = _as_str(d.get("date", d.get("start", "")))
    end_date = _as_str(d.get("end", ""))

    duration_hours = None
    raw_dur = d.get("duration")
    if raw_dur:
        duration_hours = _parse_duration_hours(str(raw_dur))

    persons_raw = d.get("persons", [])
    persons = [str(p) for p in persons_raw] if isinstance(persons_raw, list) else [str(persons_raw)]

    return EventDef(
        name=name,
        event_type=event_type,
        category=str(d.get("category", "general")),
        start_date=start_date,
        end_date=end_date,
        duration_hours=duration_hours,
        persons=persons,
        recurrence_rule=str(d.get("recurrence", "")) or None,
        linked_goal=d.get("linked_goal") or d.get("goal"),
        notes=str(d.get("notes", "")),
    )


def _build_milestone(name: str, d: dict) -> MilestoneDef:
    return MilestoneDef(
        name=name,
        target_date=_as_str(d.get("date", d.get("target_date", ""))),
        goal=d.get("goal") or d.get("linked_goal"),
        achieved=bool(d.get("achieved", False)),
        notes=str(d.get("notes", "")),
    )


def _build_progress(item_name: str, d: dict) -> ProgressEntry:
    # item_name is the date header (e.g. "2025-03-10")
    recorded_date = _as_str(d.get("date", item_name))
    return ProgressEntry(
        recorded_date=recorded_date,
        goal=str(d.get("goal", "")),
        value=float(d.get("value", 0)),
        notes=str(d.get("notes", "")),
    )


# ── Parsing utilities ─────────────────────────────────────────────────────────

def _split_sections(body: str) -> dict[str, str]:
    """Split body by ## headers → {section_name: section_body}."""
    parts = _H2_SPLIT_RE.split(body)
    # parts = [before_first_h2, name1, body1, name2, body2, ...]
    sections: dict[str, str] = {}
    it = iter(parts[1:])  # skip preamble
    for name, section_body in zip(it, it):
        sections[name.strip()] = section_body
    return sections


def _split_items(section_body: str) -> dict[str, dict]:
    """Split section by ### headers, parse each YAML block → {item_name: dict}."""
    parts = _H3_SPLIT_RE.split(section_body)
    items: dict[str, dict] = {}
    it = iter(parts[1:])
    for name, item_body in zip(it, it):
        name = name.strip()
        yaml_match = _YAML_BLOCK_RE.search(item_body)
        if yaml_match:
            try:
                data = yaml.safe_load(yaml_match.group(1)) or {}
            except yaml.YAMLError as e:
                raise ParseError(f"YAML error in item {name!r}: {e}") from e
        else:
            data = {}
        items[name] = data
    return items


def _as_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val)


def _parse_duration_hours(s: str) -> float:
    """Parse '2h', '90m', '1.5h', '2d' → hours."""
    s = s.strip().lower()
    if s.endswith("d"):
        return float(s[:-1]) * 24
    if s.endswith("h"):
        return float(s[:-1])
    if s.endswith("m"):
        return float(s[:-1]) / 60
    try:
        return float(s)
    except ValueError:
        return 0.0


# ── Markdown exporter ─────────────────────────────────────────────────────────

def export_to_markdown(data: dict) -> str:
    """Convert exported DB data dict back to markdown format."""
    tl = data["timeline"]
    persons_str = tl.get("persons_str", "") or ""
    person_list = [{"name": n.strip()} for n in persons_str.split(",") if n.strip()]

    lines = ["---"]
    lines.append(f'timeline: "{tl["name"]}"')
    if tl.get("type"):
        lines.append(f'type: {tl["type"]}')
    if person_list:
        lines.append("persons:")
        for p in person_list:
            lines.append(f'  - name: {p["name"]}')
    lines.append("---\n")

    if data.get("goals"):
        lines.append("## Goals\n")
        for g in data["goals"]:
            lines.append(f'### {g["name"]}\n')
            params = {
                "category": g["category"],
                "goal_type": g["goal_type"],
                "start": g["start_date"],
                "deadline": g["end_date"],
                "target": g["target_value"],
                "unit": g["unit"],
                "current": g["current_value"],
                "recurrence": g["recurrence"],
            }
            if g.get("formula_params"):
                params.update(g["formula_params"])
            if g.get("notes"):
                params["notes"] = g["notes"]
            lines.append("```yaml")
            lines.append(yaml.dump(params, default_flow_style=False).rstrip())
            lines.append("```\n")

    if data.get("events"):
        lines.append("## Events\n")
        for e in data["events"]:
            lines.append(f'### {e["name"]}\n')
            params = {
                "event_type": e["event_type"],
                "category": e["category"],
            }
            if e.get("start_date"):
                params["start" if e.get("end_date") else "date"] = e["start_date"]
            if e.get("end_date"):
                params["end"] = e["end_date"]
            if e.get("persons_str"):
                params["persons"] = [p.strip() for p in e["persons_str"].split(",")]
            if e.get("notes"):
                params["notes"] = e["notes"]
            lines.append("```yaml")
            lines.append(yaml.dump(params, default_flow_style=False).rstrip())
            lines.append("```\n")

    if data.get("milestones"):
        lines.append("## Milestones\n")
        for m in data["milestones"]:
            lines.append(f'### {m["name"]}\n')
            params: dict = {"date": m["target_date"], "achieved": bool(m["achieved"])}
            if m.get("goal_name"):
                params["goal"] = m["goal_name"]
            if m.get("notes"):
                params["notes"] = m["notes"]
            lines.append("```yaml")
            lines.append(yaml.dump(params, default_flow_style=False).rstrip())
            lines.append("```\n")

    if data.get("progress"):
        lines.append("## Progress\n")
        for goal_name, entries in data["progress"].items():
            for entry in entries:
                lines.append(f'### {entry["recorded_date"]}\n')
                params = {"goal": goal_name, "value": entry["value"]}
                if entry.get("notes"):
                    params["notes"] = entry["notes"]
                lines.append("```yaml")
                lines.append(yaml.dump(params, default_flow_style=False).rstrip())
                lines.append("```\n")

    return "\n".join(lines)


# ── Errors ────────────────────────────────────────────────────────────────────

class ParseError(ValueError):
    pass
