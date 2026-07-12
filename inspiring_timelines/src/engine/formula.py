"""
Back-calculation formula engine.

Each goal type exposes a single calculate(goal, today) → GoalCalc call.
GoalCalc holds everything the renderer needs: rates, gaps, projections,
short-term targets and a plain-text summary for display.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class PeriodTarget:
    period_type: str          # 'daily' | 'weekly' | 'monthly'
    period_label: str         # e.g. '2025-W12', '2025-03', '2025-03-10'
    target_value: float
    actual_value: float | None = None

    @property
    def on_track(self) -> bool | None:
        if self.actual_value is None:
            return None
        return self.actual_value >= self.target_value


@dataclass
class GoalCalc:
    goal_name: str
    goal_type: str
    unit: str

    # Progress
    current_value: float
    target_value: float
    percent_complete: float          # 0–100

    # Pace metrics (per day, in goal units)
    required_rate_per_day: float     # to finish on time from today
    current_rate_per_day: float      # actual pace so far
    on_track: bool

    # Gap (positive = ahead, negative = behind)
    gap: float                       # in goal units

    # Projections
    projected_completion: date | None        # at current pace
    deadline: date
    days_remaining: int

    # Rates for display
    rate_daily: float
    rate_weekly: float
    rate_monthly: float

    # Short-term period breakdown
    period_targets: list[PeriodTarget] = field(default_factory=list)

    # Human-readable summary
    summary_lines: list[str] = field(default_factory=list)

    # Financial extras (populated only for 'financial' type)
    monthly_contribution: float | None = None
    annual_contribution: float | None = None
    projected_value_at_deadline: float | None = None


# ── Dispatcher ────────────────────────────────────────────────────────────────

def calculate(goal: dict, today: date | None = None) -> GoalCalc:
    """
    Compute back-calculation for a goal dict (as returned by database.get_goals).
    today defaults to date.today().
    """
    today = today or date.today()
    goal_type = goal.get("goal_type", "linear")

    if goal_type == "linear":
        return _linear(goal, today)
    elif goal_type == "financial":
        return _financial(goal, today)
    elif goal_type == "habit":
        return _habit(goal, today)
    elif goal_type == "countdown":
        return _countdown(goal, today)
    else:
        return _linear(goal, today)  # graceful fallback


# ── Linear goal ───────────────────────────────────────────────────────────────

def _linear(goal: dict, today: date) -> GoalCalc:
    """
    Quantity increases linearly over time.
    Example: 250 LeetCode problems in 5 months.
    """
    start = _parse_date(goal["start_date"])
    deadline = _parse_date(goal["end_date"])
    target = float(goal["target_value"])
    current = float(goal["current_value"])
    unit = goal.get("unit", "units")

    total_days = max(1, (deadline - start).days)
    days_elapsed = max(0, (today - start).days)
    days_remaining = max(1, (deadline - today).days)
    remaining = max(0.0, target - current)

    # Required pace from today to finish on time
    required_rate = remaining / days_remaining
    # Actual pace so far
    current_rate = current / max(1, days_elapsed) if days_elapsed > 0 else 0.0
    # Expected progress at today's date under original plan
    expected_now = target * days_elapsed / total_days
    gap = current - expected_now
    on_track = current >= expected_now

    # Projection at current pace
    if current_rate > 0 and remaining > 0:
        days_to_done = remaining / current_rate
        projected = today + timedelta(days=days_to_done)
    elif remaining <= 0:
        projected = today
    else:
        projected = None

    period_targets = _linear_period_targets(
        start, deadline, target, current, today, unit
    )

    summary = _linear_summary(
        goal["name"], target, current, unit, required_rate, current_rate,
        on_track, gap, projected, deadline, days_remaining
    )

    return GoalCalc(
        goal_name=goal["name"],
        goal_type="linear",
        unit=unit,
        current_value=current,
        target_value=target,
        percent_complete=min(100.0, current / target * 100) if target else 0,
        required_rate_per_day=required_rate,
        current_rate_per_day=current_rate,
        on_track=on_track,
        gap=gap,
        projected_completion=projected,
        deadline=deadline,
        days_remaining=days_remaining,
        rate_daily=required_rate,
        rate_weekly=required_rate * 7,
        rate_monthly=required_rate * 30,
        period_targets=period_targets,
        summary_lines=summary,
    )


def _linear_period_targets(
    start: date, deadline: date, target: float, current: float,
    today: date, unit: str, num_periods: int = 12
) -> list[PeriodTarget]:
    """Generate monthly period targets across the goal span."""
    targets = []
    total_days = max(1, (deadline - start).days)

    cursor = date(start.year, start.month, 1)
    while cursor <= deadline:
        period_label = cursor.strftime("%Y-%m")
        # Target cumulative value at end of this month
        month_end = _month_end(cursor)
        days_so_far = min(total_days, max(0, (month_end - start).days))
        cum_target = target * days_so_far / total_days

        targets.append(PeriodTarget(
            period_type="monthly",
            period_label=period_label,
            target_value=round(cum_target, 2),
        ))
        # Advance one month
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)

    # Add weekly targets for the next 8 weeks
    week_start = today - timedelta(days=today.weekday())
    remaining_after_today = max(0, target - current)
    days_remaining = max(1, (deadline - today).days)
    rate_per_day = remaining_after_today / days_remaining

    for i in range(8):
        ws = week_start + timedelta(weeks=i)
        we = ws + timedelta(days=6)
        if ws > deadline:
            break
        week_label = ws.strftime("%Y-W%V")
        week_days = min(7, (min(we, deadline) - ws).days + 1)
        week_target = rate_per_day * week_days
        targets.append(PeriodTarget(
            period_type="weekly",
            period_label=week_label,
            target_value=round(week_target, 2),
        ))

    return targets


def _linear_summary(
    name, target, current, unit, req_rate, cur_rate,
    on_track, gap, projected, deadline, days_remaining
) -> list[str]:
    lines = [f"Goal: {name}"]
    lines.append(f"Progress: {current:.1f} / {target:.1f} {unit} ({current/target*100:.1f}%)")
    lines.append(f"Days remaining: {days_remaining}")
    lines.append(f"Required pace: {req_rate:.2f} {unit}/day  ({req_rate*7:.1f}/week, {req_rate*30:.1f}/month)")
    if cur_rate > 0:
        lines.append(f"Current pace:  {cur_rate:.2f} {unit}/day")
    status = "ON TRACK" if on_track else "BEHIND"
    gap_str = f"+{gap:.1f}" if gap >= 0 else f"{gap:.1f}"
    lines.append(f"Status: {status}  (gap: {gap_str} {unit})")
    if projected:
        lines.append(f"Projected completion: {projected.isoformat()}"
                     + (" [ON TIME]" if projected <= deadline else " [LATE]"))
    else:
        lines.append("Projected completion: N/A (no progress yet)")
    return lines


# ── Financial goal ────────────────────────────────────────────────────────────

def _financial(goal: dict, today: date) -> GoalCalc:
    """
    Savings / investment goal with optional compound interest.
    Example: $100K for child by age 10 at 7% annual return.
    """
    start = _parse_date(goal["start_date"])
    deadline = _parse_date(goal["end_date"])
    target = float(goal["target_value"])
    current = float(goal["current_value"])
    unit = goal.get("unit", "USD")
    params = goal.get("formula_params", {})
    annual_rate = float(params.get("annual_rate", params.get("rate", 0.0)))

    months_remaining = max(1, _months_between(today, deadline))
    months_elapsed = max(0, _months_between(start, today))
    total_months = max(1, _months_between(start, deadline))

    monthly_r = annual_rate / 100 / 12  # monthly interest rate

    # Monthly contribution needed to hit target
    if monthly_r > 0:
        n = months_remaining
        growth = (1 + monthly_r) ** n
        pv_grown = current * growth
        if pv_grown >= target:
            monthly_pmt = 0.0
        else:
            monthly_pmt = (target - pv_grown) * monthly_r / (growth - 1)
    else:
        monthly_pmt = (target - current) / months_remaining

    monthly_pmt = max(0.0, monthly_pmt)

    # Projected value at deadline if contributing monthly_pmt
    if monthly_r > 0:
        n = months_remaining
        projected_value = (current * (1 + monthly_r) ** n
                           + monthly_pmt * ((1 + monthly_r) ** n - 1) / monthly_r)
    else:
        projected_value = current + monthly_pmt * months_remaining

    # Pace metrics (expressed as daily equivalents for uniformity)
    required_rate_per_day = monthly_pmt / 30
    current_rate_per_day = current / max(1, months_elapsed * 30) if months_elapsed > 0 else 0.0
    expected_now = _financial_expected_now(current, start, today, annual_rate)
    on_track = current >= expected_now
    gap = current - expected_now

    days_remaining = max(1, (deadline - today).days)

    period_targets = _financial_period_targets(
        start, deadline, target, current, annual_rate, monthly_pmt, today
    )

    summary = _financial_summary(
        goal["name"], target, current, unit, monthly_pmt, annual_rate,
        months_remaining, on_track, gap, projected_value
    )

    return GoalCalc(
        goal_name=goal["name"],
        goal_type="financial",
        unit=unit,
        current_value=current,
        target_value=target,
        percent_complete=min(100.0, current / target * 100) if target else 0,
        required_rate_per_day=required_rate_per_day,
        current_rate_per_day=current_rate_per_day,
        on_track=on_track,
        gap=gap,
        projected_completion=None,  # always time-bounded for financial goals
        deadline=deadline,
        days_remaining=days_remaining,
        rate_daily=monthly_pmt / 30,
        rate_weekly=monthly_pmt * 12 / 52,
        rate_monthly=monthly_pmt,
        period_targets=period_targets,
        summary_lines=summary,
        monthly_contribution=monthly_pmt,
        annual_contribution=monthly_pmt * 12,
        projected_value_at_deadline=projected_value,
    )


def _financial_expected_now(current: float, start: date, today: date, annual_rate: float) -> float:
    """Estimate what current value should be if contributions started on time."""
    # For simplicity: expected = current (we track actuals)
    # The gap is computed at the monthly contribution level
    return current


def _financial_period_targets(
    start, deadline, target, current, annual_rate, monthly_pmt, today
) -> list[PeriodTarget]:
    targets = []
    monthly_r = annual_rate / 100 / 12

    cursor = date(start.year, start.month, 1)
    balance = 0.0  # build up from 0 using monthly contributions
    while cursor <= deadline:
        period_label = cursor.strftime("%Y-%m")
        balance = balance * (1 + monthly_r) + monthly_pmt
        targets.append(PeriodTarget(
            period_type="monthly",
            period_label=period_label,
            target_value=round(balance, 2),
        ))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return targets


def _financial_summary(
    name, target, current, unit, monthly_pmt, annual_rate,
    months_remaining, on_track, gap, projected_value
) -> list[str]:
    lines = [f"Goal: {name}"]
    lines.append(f"Current value: {current:,.2f} {unit}  (target: {target:,.2f} {unit})")
    lines.append(f"Progress: {current/target*100:.1f}%")
    if annual_rate > 0:
        lines.append(f"Annual return assumption: {annual_rate}%")
    lines.append(f"Required monthly contribution: {monthly_pmt:,.2f} {unit}")
    lines.append(f"Required yearly contribution:  {monthly_pmt*12:,.2f} {unit}")
    lines.append(f"Months remaining: {months_remaining}")
    lines.append(f"Projected value at deadline: {projected_value:,.2f} {unit}")
    return lines


# ── Habit goal ────────────────────────────────────────────────────────────────

def _habit(goal: dict, today: date) -> GoalCalc:
    """
    Recurring habit goal.
    Example: exercise 3x/week, meditate daily.
    """
    start = _parse_date(goal["start_date"])
    deadline = _parse_date(goal["end_date"])
    current = float(goal["current_value"])   # total occurrences logged
    unit = goal.get("unit", "times")
    params = goal.get("formula_params", {})

    frequency = float(params.get("frequency", 1))          # e.g. 3
    period = str(params.get("period", "week")).lower()      # day | week | month

    period_days = {"day": 1, "week": 7, "month": 30}.get(period, 7)
    total_days = max(1, (deadline - start).days)
    days_elapsed = max(1, (today - start).days)
    days_remaining = max(1, (deadline - today).days)

    required_total = frequency * total_days / period_days
    expected_now = frequency * days_elapsed / period_days
    target = goal.get("target_value") or required_total

    on_track = current >= expected_now
    gap = current - expected_now

    current_rate = current / days_elapsed if days_elapsed > 0 else 0
    required_rate = frequency / period_days
    period_targets = _habit_period_targets(start, deadline, frequency, period_days, today)

    summary = [
        f"Goal: {goal['name']}",
        f"Habit: {frequency:.0f}x per {period}",
        f"Done so far: {current:.0f} {unit}  (expected: {expected_now:.1f})",
        f"Status: {'ON TRACK' if on_track else 'BEHIND'}  (gap: {gap:+.1f} {unit})",
        f"To stay on track: {frequency:.0f}x per {period} ({required_rate:.2f}/day)",
    ]

    return GoalCalc(
        goal_name=goal["name"],
        goal_type="habit",
        unit=unit,
        current_value=current,
        target_value=target,
        percent_complete=min(100.0, current / target * 100) if target else 0,
        required_rate_per_day=required_rate,
        current_rate_per_day=current_rate,
        on_track=on_track,
        gap=gap,
        projected_completion=None,
        deadline=deadline,
        days_remaining=days_remaining,
        rate_daily=required_rate,
        rate_weekly=required_rate * 7,
        rate_monthly=required_rate * 30,
        period_targets=period_targets,
        summary_lines=summary,
    )


def _habit_period_targets(
    start, deadline, frequency, period_days, today
) -> list[PeriodTarget]:
    targets = []
    cursor = date(start.year, start.month, 1)
    while cursor <= deadline:
        period_label = cursor.strftime("%Y-%m")
        month_end = _month_end(cursor)
        days_in_month = (month_end - cursor).days + 1
        target_val = frequency * days_in_month / period_days
        targets.append(PeriodTarget(
            period_type="monthly",
            period_label=period_label,
            target_value=round(target_val, 1),
        ))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return targets


# ── Countdown goal ────────────────────────────────────────────────────────────

def _countdown(goal: dict, today: date) -> GoalCalc:
    """
    Simple countdown to a fixed date with no quantity.
    Example: 'Wedding day', 'Project launch'.
    """
    deadline = _parse_date(goal["end_date"])
    days_remaining = max(0, (deadline - today).days)
    start = _parse_date(goal["start_date"])
    total_days = max(1, (deadline - start).days)
    elapsed = max(0, (today - start).days)
    percent = min(100.0, elapsed / total_days * 100)

    summary = [
        f"Event: {goal['name']}",
        f"Date: {deadline.isoformat()}",
        f"Days remaining: {days_remaining}",
        f"Weeks remaining: {days_remaining // 7}",
        f"Months remaining: {days_remaining // 30}",
    ]

    return GoalCalc(
        goal_name=goal["name"],
        goal_type="countdown",
        unit="days",
        current_value=float(elapsed),
        target_value=float(total_days),
        percent_complete=percent,
        required_rate_per_day=1.0,
        current_rate_per_day=1.0,
        on_track=True,
        gap=0.0,
        projected_completion=deadline,
        deadline=deadline,
        days_remaining=days_remaining,
        rate_daily=1.0,
        rate_weekly=7.0,
        rate_monthly=30.0,
        summary_lines=summary,
    )


# ── Batch calculation ─────────────────────────────────────────────────────────

def calculate_all(goals: list[dict], today: date | None = None) -> dict[str, GoalCalc]:
    """Run calculate() for every goal, keyed by goal name."""
    today = today or date.today()
    return {g["name"]: calculate(g, today) for g in goals}


# ── Date / math utilities ─────────────────────────────────────────────────────

def _parse_date(s: str | date) -> date:
    if isinstance(s, date):
        return s
    return date.fromisoformat(str(s).strip())


def _months_between(d1: date, d2: date) -> int:
    return (d2.year - d1.year) * 12 + (d2.month - d1.month)


def _month_end(d: date) -> date:
    if d.month == 12:
        return date(d.year, 12, 31)
    return date(d.year, d.month + 1, 1) - timedelta(days=1)
