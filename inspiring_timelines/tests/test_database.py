"""
Unit tests for the database layer.
Uses SQLite :memory: — no files written to disk.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))

import unittest
from datetime import date

from src.db import database as db


class TestDatabaseInit(unittest.TestCase):
    def test_init_idempotent(self):
        db.init_db(":memory:")
        db.init_db(":memory:")  # should not raise


class _DBMixin(unittest.TestCase):
    """Shared helper: creates a fresh in-memory DB per test."""
    DB = ":memory:"

    def setUp(self):
        # Each test gets its own connection via a fresh temp file
        import tempfile, os
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.dbpath = self._tmp.name
        self._tmp.close()
        db.init_db(self.dbpath)

    def tearDown(self):
        import os
        try:
            os.unlink(self.dbpath)
        except OSError:
            pass

    def _add_timeline(self, name="Test Timeline", persons=None):
        persons = persons or [{"name": "Alice", "color": "#AAA"}]
        return db.upsert_timeline(self.dbpath, name, persons=persons)

    def _add_goal(self, tl_name="Test Timeline", goal_name="My Goal",
                  target=100, current=10, goal_type="linear",
                  start="2025-01-01", end="2025-12-31"):
        return db.upsert_goal(
            self.dbpath,
            timeline_name=tl_name,
            name=goal_name,
            category="career",
            goal_type=goal_type,
            start_date=start,
            end_date=end,
            target_value=target,
            current_value=current,
            unit="units",
            recurrence="daily",
            formula_params={},
        )


class TestPersons(_DBMixin):
    def test_upsert_person(self):
        pid = db.upsert_person(self.dbpath, "Bob", "#FF0000")
        self.assertIsNotNone(pid)

    def test_upsert_person_idempotent(self):
        pid1 = db.upsert_person(self.dbpath, "Bob")
        pid2 = db.upsert_person(self.dbpath, "Bob", "#00FF00")
        self.assertEqual(pid1, pid2)


class TestTimelines(_DBMixin):
    def test_create_timeline(self):
        tl_id = self._add_timeline("My Timeline")
        self.assertIsNotNone(tl_id)

    def test_list_timelines(self):
        self._add_timeline("A")
        self._add_timeline("B")
        timelines = db.get_timelines(self.dbpath)
        names = [t["name"] for t in timelines]
        self.assertIn("A", names)
        self.assertIn("B", names)

    def test_upsert_updates_existing(self):
        self._add_timeline("TL")
        db.upsert_timeline(self.dbpath, "TL", description="updated")
        timelines = db.get_timelines(self.dbpath)
        tl = next(t for t in timelines if t["name"] == "TL")
        self.assertEqual(tl["description"], "updated")

    def test_persons_attached(self):
        db.upsert_timeline(self.dbpath, "TL2",
                           persons=[{"name": "Alice"}, {"name": "Bob"}])
        timelines = db.get_timelines(self.dbpath)
        tl = next(t for t in timelines if t["name"] == "TL2")
        persons_str = tl["persons_str"] or ""
        self.assertIn("Alice", persons_str)
        self.assertIn("Bob", persons_str)

    def test_merge_timelines(self):
        self._add_timeline("P1")
        self._add_timeline("P2")
        combined_id = db.merge_timelines(self.dbpath, ["P1", "P2"], "Combined")
        timelines = db.get_timelines(self.dbpath)
        names = [t["name"] for t in timelines]
        self.assertIn("Combined", names)


class TestGoals(_DBMixin):
    def setUp(self):
        super().setUp()
        self._add_timeline()

    def test_create_goal(self):
        gid = self._add_goal()
        self.assertIsNotNone(gid)

    def test_get_goals_for_timeline(self):
        self._add_goal(goal_name="Goal A")
        self._add_goal(goal_name="Goal B")
        goals = db.get_goals(self.dbpath, "Test Timeline")
        names = [g["name"] for g in goals]
        self.assertIn("Goal A", names)
        self.assertIn("Goal B", names)

    def test_upsert_updates_existing_goal(self):
        self._add_goal(goal_name="G", current=10)
        self._add_goal(goal_name="G", current=50)
        goals = db.get_goals(self.dbpath, "Test Timeline")
        g = next(g for g in goals if g["name"] == "G")
        self.assertAlmostEqual(g["current_value"], 50.0)

    def test_formula_params_roundtrip(self):
        db.upsert_goal(
            self.dbpath, "Test Timeline", "Financial Goal",
            category="finance", goal_type="financial",
            start_date="2025-01-01", end_date="2035-01-01",
            target_value=100_000, current_value=5_000,
            unit="USD", recurrence="monthly",
            formula_params={"annual_rate": 7.0},
        )
        goals = db.get_goals(self.dbpath, "Test Timeline")
        g = next(g for g in goals if g["name"] == "Financial Goal")
        self.assertIn("annual_rate", g["formula_params"])
        self.assertAlmostEqual(g["formula_params"]["annual_rate"], 7.0)

    def test_update_current_value(self):
        self._add_goal(goal_name="G", current=10)
        db.update_goal_current_value(self.dbpath, "Test Timeline", "G", 75.0)
        goals = db.get_goals(self.dbpath, "Test Timeline")
        g = next(g for g in goals if g["name"] == "G")
        self.assertAlmostEqual(g["current_value"], 75.0)


class TestProgress(_DBMixin):
    def setUp(self):
        super().setUp()
        self._add_timeline()
        self._add_goal()

    def test_log_progress(self):
        eid = db.log_progress(self.dbpath, "Test Timeline", "My Goal", 30.0,
                               recorded_date="2025-03-01", notes="good day")
        self.assertIsNotNone(eid)

    def test_progress_history_ordered(self):
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 10, "2025-01-15")
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 20, "2025-02-15")
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 35, "2025-03-15")
        entries = db.get_progress(self.dbpath, "Test Timeline", "My Goal")
        values = [e["value"] for e in entries]
        self.assertEqual(values, [10, 20, 35])

    def test_delta_computed(self):
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 10, "2025-01-15")
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 25, "2025-02-15")
        entries = db.get_progress(self.dbpath, "Test Timeline", "My Goal")
        self.assertAlmostEqual(entries[1]["delta"], 15.0)

    def test_current_value_updated_after_log(self):
        db.log_progress(self.dbpath, "Test Timeline", "My Goal", 77.0, "2025-04-01")
        goals = db.get_goals(self.dbpath, "Test Timeline")
        g = next(g for g in goals if g["name"] == "My Goal")
        self.assertAlmostEqual(g["current_value"], 77.0)


class TestEvents(_DBMixin):
    def setUp(self):
        super().setUp()
        self._add_timeline()

    def test_create_event(self):
        eid = db.upsert_event(
            self.dbpath, "Test Timeline", "Doctor Visit",
            category="health", event_type="one_time",
            start_date="2025-03-15",
            persons=["Alice"],
        )
        self.assertIsNotNone(eid)

    def test_get_events(self):
        db.upsert_event(self.dbpath, "Test Timeline", "Vacation",
                        category="leisure", event_type="duration",
                        start_date="2025-07-01", end_date="2025-07-14")
        events = db.get_events(self.dbpath, "Test Timeline")
        names = [e["name"] for e in events]
        self.assertIn("Vacation", names)

    def test_duration_event_stored(self):
        db.upsert_event(self.dbpath, "Test Timeline", "Conference",
                        category="career", event_type="duration",
                        start_date="2025-09-10", end_date="2025-09-12",
                        duration_hours=48)
        events = db.get_events(self.dbpath, "Test Timeline")
        e = next(ev for ev in events if ev["name"] == "Conference")
        self.assertAlmostEqual(e["duration_hours"], 48.0)


class TestMilestones(_DBMixin):
    def setUp(self):
        super().setUp()
        self._add_timeline()
        self._add_goal()

    def test_create_milestone(self):
        mid = db.upsert_milestone(
            self.dbpath, "Test Timeline", "First Milestone",
            target_date="2025-06-01", goal_name="My Goal",
        )
        self.assertIsNotNone(mid)

    def test_mark_achieved(self):
        db.upsert_milestone(self.dbpath, "Test Timeline", "M1",
                            target_date="2025-06-01")
        db.mark_milestone_achieved(self.dbpath, "Test Timeline", "M1")
        milestones = db.get_milestones(self.dbpath, "Test Timeline")
        m = next(m for m in milestones if m["name"] == "M1")
        self.assertTrue(bool(m["achieved"]))

    def test_milestone_linked_to_goal(self):
        db.upsert_milestone(self.dbpath, "Test Timeline", "M2",
                            target_date="2025-04-01", goal_name="My Goal")
        milestones = db.get_milestones(self.dbpath, "Test Timeline")
        m = next(m for m in milestones if m["name"] == "M2")
        self.assertEqual(m["goal_name"], "My Goal")


class TestExportData(_DBMixin):
    def setUp(self):
        super().setUp()
        self._add_timeline()
        self._add_goal()

    def test_export_returns_all_sections(self):
        data = db.export_timeline_data(self.dbpath, "Test Timeline")
        self.assertIn("timeline", data)
        self.assertIn("goals", data)
        self.assertIn("events", data)
        self.assertIn("milestones", data)
        self.assertIn("progress", data)

    def test_export_unknown_timeline_raises(self):
        with self.assertRaises(ValueError):
            db.export_timeline_data(self.dbpath, "Nonexistent")


if __name__ == "__main__":
    unittest.main(verbosity=2)
