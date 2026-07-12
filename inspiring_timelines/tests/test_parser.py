"""
Unit tests for the markdown parser.
Uses inline strings — no files on disk needed.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))

import unittest
from src.parser.md_parser import parse_text, ParseError, export_to_markdown

_SAMPLE_INDIVIDUAL = """\
---
timeline: "Personal Goals 2025"
owner: Shreedhar
type: individual
persons:
  - name: Shreedhar
    color: "#4A90D9"
---

## Goals

### LeetCode Practice

```yaml
category: career
goal_type: linear
start: 2025-01-01
deadline: 2025-06-01
target: 250
unit: problems
current: 45
recurrence: daily
notes: Interview prep
```

### Child Education Fund

```yaml
category: family
goal_type: financial
start: 2025-01-01
deadline: 2035-01-01
target: 100000
unit: USD
current: 5000
annual_rate: 7.0
recurrence: monthly
notes: "Invest monthly for compound growth"
```

## Events

### Doctor Appointment

```yaml
event_type: one_time
category: health
date: 2025-03-15
duration: 2h
persons:
  - Shreedhar
notes: Annual checkup
```

### Summer Vacation

```yaml
event_type: duration
category: leisure
start: 2025-07-01
end: 2025-07-14
persons:
  - Shreedhar
  - Partner
```

## Milestones

### First 100 Problems

```yaml
date: 2025-04-15
goal: LeetCode Practice
achieved: false
notes: Halfway there
```

## Progress

### 2025-03-10

```yaml
goal: LeetCode Practice
value: 45
notes: "Steady week"
```
"""

_NO_FRONT_MATTER = """\
## Goals

### My Goal

```yaml
category: career
```
"""


class TestParserMeta(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_text(_SAMPLE_INDIVIDUAL)

    def test_timeline_name(self):
        self.assertEqual(self.parsed.meta.name, "Personal Goals 2025")

    def test_owner(self):
        self.assertEqual(self.parsed.meta.owner, "Shreedhar")

    def test_type(self):
        self.assertEqual(self.parsed.meta.type, "individual")

    def test_persons_parsed(self):
        self.assertEqual(len(self.parsed.meta.persons), 1)
        self.assertEqual(self.parsed.meta.persons[0]["name"], "Shreedhar")
        self.assertEqual(self.parsed.meta.persons[0]["color"], "#4A90D9")


class TestParserGoals(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_text(_SAMPLE_INDIVIDUAL)
        self.goals = {g.name: g for g in self.parsed.goals}

    def test_goal_count(self):
        self.assertEqual(len(self.parsed.goals), 2)

    def test_leetcode_goal_fields(self):
        g = self.goals["LeetCode Practice"]
        self.assertEqual(g.goal_type, "linear")
        self.assertEqual(g.category, "career")
        self.assertEqual(g.start, "2025-01-01")
        self.assertEqual(g.deadline, "2025-06-01")
        self.assertAlmostEqual(g.target, 250.0)
        self.assertAlmostEqual(g.current, 45.0)
        self.assertEqual(g.unit, "problems")
        self.assertEqual(g.recurrence, "daily")
        self.assertEqual(g.notes, "Interview prep")

    def test_financial_goal_fields(self):
        g = self.goals["Child Education Fund"]
        self.assertEqual(g.goal_type, "financial")
        self.assertAlmostEqual(g.target, 100_000.0)
        self.assertAlmostEqual(g.current, 5_000.0)
        # annual_rate lands in formula_params
        self.assertIn("annual_rate", g.formula_params)
        self.assertAlmostEqual(g.formula_params["annual_rate"], 7.0)

    def test_formula_params_excludes_standard_fields(self):
        g = self.goals["LeetCode Practice"]
        # Standard fields should NOT leak into formula_params
        for key in ("category", "goal_type", "start", "deadline", "target",
                    "unit", "current", "recurrence", "notes"):
            self.assertNotIn(key, g.formula_params)


class TestParserEvents(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_text(_SAMPLE_INDIVIDUAL)
        self.events = {e.name: e for e in self.parsed.events}

    def test_event_count(self):
        self.assertEqual(len(self.parsed.events), 2)

    def test_one_time_event(self):
        e = self.events["Doctor Appointment"]
        self.assertEqual(e.event_type, "one_time")
        self.assertEqual(e.category, "health")
        self.assertEqual(e.start_date, "2025-03-15")
        self.assertAlmostEqual(e.duration_hours, 2.0)
        self.assertIn("Shreedhar", e.persons)

    def test_duration_event(self):
        e = self.events["Summer Vacation"]
        self.assertEqual(e.event_type, "duration")
        self.assertEqual(e.start_date, "2025-07-01")
        self.assertEqual(e.end_date, "2025-07-14")
        self.assertIn("Partner", e.persons)


class TestParserMilestones(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_text(_SAMPLE_INDIVIDUAL)

    def test_milestone_count(self):
        self.assertEqual(len(self.parsed.milestones), 1)

    def test_milestone_fields(self):
        m = self.parsed.milestones[0]
        self.assertEqual(m.name, "First 100 Problems")
        self.assertEqual(m.target_date, "2025-04-15")
        self.assertEqual(m.goal, "LeetCode Practice")
        self.assertFalse(m.achieved)


class TestParserProgress(unittest.TestCase):
    def setUp(self):
        self.parsed = parse_text(_SAMPLE_INDIVIDUAL)

    def test_progress_count(self):
        self.assertEqual(len(self.parsed.progress), 1)

    def test_progress_entry(self):
        e = self.parsed.progress[0]
        self.assertEqual(e.recorded_date, "2025-03-10")
        self.assertEqual(e.goal, "LeetCode Practice")
        self.assertAlmostEqual(e.value, 45.0)
        self.assertEqual(e.notes, "Steady week")


class TestParserEdgeCases(unittest.TestCase):
    def test_missing_front_matter_raises(self):
        with self.assertRaises(ParseError):
            parse_text(_NO_FRONT_MATTER)

    def test_empty_sections_ok(self):
        md = """\
---
timeline: Empty
---

## Goals

## Events
"""
        parsed = parse_text(md)
        self.assertEqual(parsed.meta.name, "Empty")
        self.assertEqual(len(parsed.goals), 0)
        self.assertEqual(len(parsed.events), 0)

    def test_owner_auto_becomes_person(self):
        md = """\
---
timeline: Solo
owner: Alice
---
"""
        parsed = parse_text(md)
        self.assertEqual(len(parsed.meta.persons), 1)
        self.assertEqual(parsed.meta.persons[0]["name"], "Alice")

    def test_duration_parsing_hours(self):
        from src.parser.md_parser import _parse_duration_hours
        self.assertAlmostEqual(_parse_duration_hours("2h"), 2.0)
        self.assertAlmostEqual(_parse_duration_hours("90m"), 1.5)
        self.assertAlmostEqual(_parse_duration_hours("1d"), 24.0)
        self.assertAlmostEqual(_parse_duration_hours("1.5h"), 1.5)


class TestExporter(unittest.TestCase):
    def test_roundtrip_produces_yaml_blocks(self):
        data = {
            "timeline": {"name": "Test", "type": "individual", "persons_str": "Alice"},
            "goals": [{
                "name": "My Goal",
                "category": "career",
                "goal_type": "linear",
                "start_date": "2025-01-01",
                "end_date": "2025-12-31",
                "target_value": 100,
                "unit": "tasks",
                "current_value": 10,
                "recurrence": "daily",
                "formula_params": {},
                "notes": "",
            }],
            "events": [],
            "milestones": [],
            "progress": {},
        }
        md = export_to_markdown(data)
        self.assertIn("## Goals", md)
        self.assertIn("### My Goal", md)
        self.assertIn("```yaml", md)
        self.assertIn("target: 100", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)
