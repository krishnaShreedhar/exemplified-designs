"""
Unit tests for the formula engine.
All tests are self-contained and deterministic (fixed 'today' date).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))

import unittest
from datetime import date

from src.engine.formula import calculate, _months_between, _month_end


class TestLinearGoal(unittest.TestCase):
    def _goal(self, current=45, target=250, start="2025-01-01", end="2025-06-01"):
        return {
            "name": "LeetCode Practice",
            "goal_type": "linear",
            "start_date": start,
            "end_date": end,
            "target_value": target,
            "current_value": current,
            "unit": "problems",
            "recurrence": "daily",
            "formula_params": {},
        }

    def test_percent_complete(self):
        calc = calculate(self._goal(current=125, target=250), today=date(2025, 3, 1))
        self.assertAlmostEqual(calc.percent_complete, 50.0, places=1)

    def test_on_track_when_ahead(self):
        # 5 months total, 3 months elapsed → expect ~150/250
        # If current=170, should be on track
        calc = calculate(self._goal(current=170), today=date(2025, 4, 1))
        self.assertTrue(calc.on_track)

    def test_behind_when_slow(self):
        # Only 10 done in 2 months when ~83 expected
        calc = calculate(self._goal(current=10), today=date(2025, 3, 1))
        self.assertFalse(calc.on_track)
        self.assertLess(calc.gap, 0)

    def test_required_rate_weekly(self):
        calc = calculate(self._goal(current=0, target=250, start="2025-01-01", end="2025-06-01"),
                         today=date(2025, 1, 1))
        # 151 days total, 250/151 ≈ 1.66/day → ~11.6/week
        self.assertAlmostEqual(calc.rate_weekly, calc.rate_daily * 7, places=5)

    def test_projected_completion_at_zero_pace(self):
        calc = calculate(self._goal(current=0), today=date(2025, 3, 1))
        self.assertIsNone(calc.projected_completion)

    def test_projected_completion_fast_pace(self):
        # 200 done in 1 month, 50 remaining at fast pace → finishes early
        calc = calculate(self._goal(current=200, target=250,
                                    start="2025-01-01", end="2025-06-01"),
                         today=date(2025, 2, 1))
        self.assertIsNotNone(calc.projected_completion)
        self.assertLess(calc.projected_completion, date(2025, 6, 1))

    def test_already_complete(self):
        calc = calculate(self._goal(current=250, target=250), today=date(2025, 4, 1))
        self.assertGreaterEqual(calc.percent_complete, 100.0)

    def test_period_targets_contain_monthly(self):
        calc = calculate(self._goal(), today=date(2025, 3, 1))
        monthly = [p for p in calc.period_targets if p.period_type == "monthly"]
        self.assertGreater(len(monthly), 0)
        # Values should increase monotonically
        values = [p.target_value for p in monthly]
        self.assertEqual(values, sorted(values))

    def test_summary_lines_not_empty(self):
        calc = calculate(self._goal(), today=date(2025, 3, 1))
        self.assertGreater(len(calc.summary_lines), 3)


class TestFinancialGoal(unittest.TestCase):
    def _goal(self, current=5000, target=100_000, rate=7.0,
               start="2025-01-01", end="2035-01-01"):
        return {
            "name": "Child Education Fund",
            "goal_type": "financial",
            "start_date": start,
            "end_date": end,
            "target_value": target,
            "current_value": current,
            "unit": "USD",
            "recurrence": "monthly",
            "formula_params": {"annual_rate": rate},
        }

    def test_monthly_contribution_positive(self):
        calc = calculate(self._goal(), today=date(2025, 1, 1))
        self.assertGreater(calc.monthly_contribution, 0)

    def test_monthly_less_without_interest(self):
        # With compound interest, you need less per month than simple savings
        calc_compound = calculate(self._goal(rate=7.0), today=date(2025, 1, 1))
        calc_simple = calculate(self._goal(rate=0.0), today=date(2025, 1, 1))
        self.assertLess(calc_compound.monthly_contribution, calc_simple.monthly_contribution)

    def test_zero_contribution_when_already_enough(self):
        # Already at target
        calc = calculate(self._goal(current=100_000), today=date(2025, 1, 1))
        self.assertEqual(calc.monthly_contribution, 0.0)

    def test_projected_value_near_target(self):
        calc = calculate(self._goal(), today=date(2025, 1, 1))
        # Projected value should be >= target (we solved for it)
        self.assertGreaterEqual(calc.projected_value_at_deadline, 99_000)

    def test_annual_equals_monthly_times_12(self):
        calc = calculate(self._goal(), today=date(2025, 1, 1))
        self.assertAlmostEqual(calc.annual_contribution, calc.monthly_contribution * 12, places=2)

    def test_period_targets_increasing(self):
        calc = calculate(self._goal(), today=date(2025, 1, 1))
        monthly = [p for p in calc.period_targets if p.period_type == "monthly"]
        values = [p.target_value for p in monthly]
        self.assertEqual(values, sorted(values))


class TestHabitGoal(unittest.TestCase):
    def _goal(self, current=12, freq=3, period="week",
               start="2025-01-01", end="2025-12-31"):
        return {
            "name": "Exercise Habit",
            "goal_type": "habit",
            "start_date": start,
            "end_date": end,
            "target_value": 0,  # computed internally
            "current_value": current,
            "unit": "sessions",
            "recurrence": "weekly",
            "formula_params": {"frequency": freq, "period": period},
        }

    def test_on_track_when_matching_frequency(self):
        # 1 month elapsed (≈30 days), 3/week → expect ≈13 sessions
        calc = calculate(self._goal(current=13), today=date(2025, 2, 1))
        self.assertTrue(calc.on_track)

    def test_behind_when_zero(self):
        calc = calculate(self._goal(current=0), today=date(2025, 3, 1))
        self.assertFalse(calc.on_track)

    def test_required_rate_daily(self):
        calc = calculate(self._goal(), today=date(2025, 3, 1))
        # 3 per week = 3/7 per day ≈ 0.429
        self.assertAlmostEqual(calc.rate_daily, 3 / 7, places=2)


class TestCountdownGoal(unittest.TestCase):
    def _goal(self, end="2025-12-31", start="2025-01-01"):
        return {
            "name": "Wedding Day",
            "goal_type": "countdown",
            "start_date": start,
            "end_date": end,
            "target_value": 0,
            "current_value": 0,
            "unit": "days",
            "recurrence": "daily",
            "formula_params": {},
        }

    def test_days_remaining(self):
        calc = calculate(self._goal(), today=date(2025, 7, 1))
        self.assertEqual(calc.days_remaining, (date(2025, 12, 31) - date(2025, 7, 1)).days)

    def test_always_on_track(self):
        calc = calculate(self._goal(), today=date(2025, 7, 1))
        self.assertTrue(calc.on_track)


class TestHelpers(unittest.TestCase):
    def test_months_between(self):
        self.assertEqual(_months_between(date(2025, 1, 1), date(2025, 7, 1)), 6)
        self.assertEqual(_months_between(date(2025, 1, 1), date(2026, 1, 1)), 12)
        self.assertEqual(_months_between(date(2025, 1, 1), date(2025, 1, 1)), 0)

    def test_month_end(self):
        self.assertEqual(_month_end(date(2025, 1, 15)), date(2025, 1, 31))
        self.assertEqual(_month_end(date(2025, 2, 1)), date(2025, 2, 28))
        self.assertEqual(_month_end(date(2024, 2, 1)), date(2024, 2, 29))  # leap year
        self.assertEqual(_month_end(date(2025, 12, 1)), date(2025, 12, 31))


if __name__ == "__main__":
    unittest.main(verbosity=2)
