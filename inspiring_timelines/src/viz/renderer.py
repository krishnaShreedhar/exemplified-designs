"""
Interactive timeline renderer.

Generates a single self-contained HTML file using Plotly.
Layout:
  Row 1 (60%): Gantt timeline — goals (with progress fill), events, milestones
  Row 2 (40%): Goal progress chart — actual vs. required cumulative progress

All Plotly JS is embedded so the HTML is fully offline-capable.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from ..engine.formula import GoalCalc, calculate_all

# ── Category colour palette ───────────────────────────────────────────────────
_CATEGORY_COLORS: dict[str, str] = {
    "career":    "#4A90D9",
    "family":    "#7ED321",
    "health":    "#E94B6E",
    "finance":   "#F5A623",
    "leisure":   "#9B59B6",
    "learning":  "#1ABC9C",
    "personal":  "#2ECC71",
    "general":   "#95A5A6",
}

_EVENT_SHAPE = "diamond"
_MILESTONE_SHAPE = "star"
_GOAL_OPACITY_BG = 0.18
_GOAL_OPACITY_FG = 0.75


def _cat_color(category: str) -> str:
    return _CATEGORY_COLORS.get(category.lower(), "#95A5A6")


# ── Public API ────────────────────────────────────────────────────────────────

def render(
    goals: list[dict],
    events: list[dict],
    milestones: list[dict],
    progress_map: dict[str, list[dict]],
    timeline_name: str = "Timeline",
    output_path: str | Path = "timeline.html",
    today: date | None = None,
) -> Path:
    """
    Render an interactive Plotly HTML timeline.

    Args:
        goals: list of goal dicts from database.get_goals()
        events: list of event dicts from database.get_events()
        milestones: list of milestone dicts from database.get_milestones()
        progress_map: {goal_name: [progress_entry_dicts]}
        timeline_name: Title shown in the HTML
        output_path: where to write the HTML file
        today: override today (for testing)

    Returns:
        Path to the written HTML file.
    """
    today = today or date.today()
    output_path = Path(output_path)

    calcs = calculate_all(goals, today)
    fig = _build_figure(goals, events, milestones, progress_map, calcs, timeline_name, today)
    html = _assemble_html(fig, calcs, timeline_name, today)
    output_path.write_text(html, encoding="utf-8")
    return output_path


# ── Figure builder ────────────────────────────────────────────────────────────

def _build_figure(
    goals, events, milestones, progress_map, calcs, timeline_name, today
) -> go.Figure:
    fig = make_subplots(
        rows=2, cols=1,
        row_heights=[0.58, 0.42],
        subplot_titles=("📅 Timeline Overview", "📈 Goal Progress"),
        vertical_spacing=0.12,
    )

    # ── Gantt rows (goals + events + milestones) ──────────────────────────────
    all_dates: list[date] = [today]
    y_labels: list[str] = []  # for axis ordering

    _add_goal_traces(fig, goals, calcs, today, all_dates, y_labels)
    _add_event_traces(fig, events, today, all_dates)
    _add_milestone_traces(fig, milestones, today, all_dates)

    # ── Progress chart ────────────────────────────────────────────────────────
    _add_progress_traces(fig, goals, progress_map, calcs, today, all_dates)

    # ── Today marker (vertical line) ──────────────────────────────────────────
    _add_today_marker(fig, today, all_dates)

    # ── Layout ────────────────────────────────────────────────────────────────
    _apply_layout(fig, timeline_name, today, all_dates)

    return fig


# ── Goal traces ───────────────────────────────────────────────────────────────

def _add_goal_traces(fig, goals, calcs, today, all_dates, y_labels):
    for g in goals:
        name = g["name"]
        cat = g.get("category", "general")
        color = _cat_color(cat)
        start = _pd(g["start_date"])
        end = _pd(g["end_date"])
        calc = calcs.get(name)

        all_dates += [start, end]
        y_labels.append(name)

        # Background bar (full duration, faint)
        fig.add_trace(go.Bar(
            name=name,
            orientation="h",
            y=[name],
            x=[(end - start).days],
            base=[_to_ms(start)],
            marker=dict(color=color, opacity=_GOAL_OPACITY_BG),
            hoverinfo="skip",
            showlegend=False,
        ), row=1, col=1)

        # Progress fill
        if calc and calc.current_value > 0 and calc.target_value > 0:
            progress_days = (end - start).days * min(1.0, calc.current_value / calc.target_value)
            hover = (
                f"<b>{name}</b><br>"
                f"Progress: {calc.current_value:.1f} / {calc.target_value:.1f} {calc.unit}<br>"
                f"{calc.percent_complete:.1f}% complete<br>"
                f"{'✅ On track' if calc.on_track else '⚠️ Behind'}<br>"
                f"<br>".join(calc.summary_lines[3:5])
            )
            fig.add_trace(go.Bar(
                name=f"{name} (progress)",
                orientation="h",
                y=[name],
                x=[progress_days],
                base=[_to_ms(start)],
                marker=dict(color=color, opacity=_GOAL_OPACITY_FG),
                hovertemplate=hover + "<extra></extra>",
                showlegend=False,
            ), row=1, col=1)

        # Target marker (deadline tick)
        fig.add_trace(go.Scatter(
            x=[_to_ms(end)],
            y=[name],
            mode="markers",
            marker=dict(symbol="line-ns", size=14, color=color, line_width=2),
            hovertemplate=f"<b>Deadline</b>: {end}<extra></extra>",
            showlegend=False,
            name=name,
        ), row=1, col=1)


# ── Event traces ──────────────────────────────────────────────────────────────

def _add_event_traces(fig, events, today, all_dates):
    seen_cats: set[str] = set()
    for e in events:
        cat = e.get("category", "general")
        color = _cat_color(cat)
        label = f"[{cat.title()}]" if cat not in seen_cats else None
        seen_cats.add(cat)

        start = _pd(e["start_date"])
        end = _pd(e["end_date"]) if e.get("end_date") else start + timedelta(days=1)
        all_dates += [start, end]
        event_y = f"✦ {e['name']}"

        persons = e.get("persons_str", "") or ""
        hover = (
            f"<b>{e['name']}</b><br>"
            f"Type: {e.get('event_type','')}<br>"
            f"Date: {start}"
            + (f" → {end}" if e.get("end_date") else "")
            + (f"<br>People: {persons}" if persons else "")
            + (f"<br>{e.get('notes','')}" if e.get("notes") else "")
        )

        if e.get("end_date"):
            # Duration bar
            fig.add_trace(go.Bar(
                name=e["name"],
                orientation="h",
                y=[event_y],
                x=[(end - start).days],
                base=[_to_ms(start)],
                marker=dict(color=color, opacity=0.55, pattern_shape="/"),
                hovertemplate=hover + "<extra></extra>",
                showlegend=bool(label),
                legendgroup=cat,
                legendgrouptitle_text=label,
            ), row=1, col=1)
        else:
            # Point marker
            fig.add_trace(go.Scatter(
                x=[_to_ms(start)],
                y=[event_y],
                mode="markers",
                marker=dict(symbol=_EVENT_SHAPE, size=12, color=color),
                hovertemplate=hover + "<extra></extra>",
                showlegend=False,
                name=e["name"],
            ), row=1, col=1)


# ── Milestone traces ──────────────────────────────────────────────────────────

def _add_milestone_traces(fig, milestones, today, all_dates):
    for m in milestones:
        target_date = _pd(m["target_date"])
        all_dates.append(target_date)
        achieved = bool(m.get("achieved", 0))
        color = "#2ECC71" if achieved else "#F39C12"
        label = f"★ {m['name']}"
        hover = (
            f"<b>Milestone: {m['name']}</b><br>"
            f"Date: {target_date}<br>"
            f"{'✅ Achieved' if achieved else '⏳ Pending'}"
            + (f"<br>Goal: {m.get('goal_name','')}" if m.get("goal_name") else "")
        )
        fig.add_trace(go.Scatter(
            x=[_to_ms(target_date)],
            y=[label],
            mode="markers+text",
            marker=dict(symbol=_MILESTONE_SHAPE, size=16, color=color),
            text=["★"],
            textposition="top center",
            hovertemplate=hover + "<extra></extra>",
            showlegend=False,
            name=m["name"],
        ), row=1, col=1)


# ── Progress chart ────────────────────────────────────────────────────────────

def _add_progress_traces(fig, goals, progress_map, calcs, today, all_dates):
    for g in goals:
        name = g["name"]
        calc = calcs.get(name)
        if not calc or calc.goal_type in ("countdown",):
            continue

        cat = g.get("category", "general")
        color = _cat_color(cat)
        entries = progress_map.get(name, [])

        # Actual progress line
        if entries:
            xs = [_to_ms(_pd(e["recorded_date"])) for e in entries]
            ys = [e["value"] for e in entries]
            all_dates += [_pd(e["recorded_date"]) for e in entries]
            fig.add_trace(go.Scatter(
                x=xs, y=ys,
                mode="lines+markers",
                name=f"{name} (actual)",
                line=dict(color=color, width=2),
                marker=dict(size=6),
                hovertemplate=f"<b>{name}</b><br>Date: %{{x|%Y-%m-%d}}<br>Value: %{{y:.1f}} {calc.unit}<extra></extra>",
            ), row=2, col=1)

        # Required-pace reference line
        start = _pd(g["start_date"])
        end = _pd(g["end_date"])
        ref_xs = [_to_ms(start), _to_ms(min(end, today)), _to_ms(end)]
        if calc.goal_type == "financial":
            # Build cumulative from period targets
            pt = [p for p in calc.period_targets if p.period_type == "monthly"]
            if pt:
                ref_xs = [_to_ms(_parse_period_label(p.period_label)) for p in pt]
                ref_ys = [p.target_value for p in pt]
            else:
                ref_ys = [0, calc.target_value * ((today - start).days / max(1, (end - start).days)), calc.target_value]
        else:
            ref_ys = [
                0,
                calc.target_value * (today - start).days / max(1, (end - start).days),
                calc.target_value,
            ]
        fig.add_trace(go.Scatter(
            x=ref_xs, y=ref_ys,
            mode="lines",
            name=f"{name} (target pace)",
            line=dict(color=color, width=1, dash="dash"),
            opacity=0.5,
            hovertemplate=f"<b>{name} target</b><br>%{{y:.1f}} {calc.unit}<extra></extra>",
        ), row=2, col=1)


# ── Today marker ──────────────────────────────────────────────────────────────

def _add_today_marker(fig, today, all_dates):
    today_ms = _to_ms(today)
    for row in (1, 2):
        fig.add_vline(
            x=today_ms, line_width=1.5, line_dash="dot", line_color="gray",
            annotation_text="Today", annotation_position="top right",
            row=row, col=1,
        )


# ── Layout ────────────────────────────────────────────────────────────────────

def _apply_layout(fig, title, today, all_dates):
    valid_dates = sorted(d for d in all_dates if d is not None)
    if not valid_dates:
        valid_dates = [today - timedelta(days=30), today + timedelta(days=365)]

    min_date = valid_dates[0] - timedelta(days=14)
    max_date = valid_dates[-1] + timedelta(days=14)

    fig.update_layout(
        title=dict(
            text=f"<b>{title}</b>",
            font=dict(size=22),
            x=0.5,
        ),
        height=820,
        barmode="overlay",
        paper_bgcolor="#FAFAFA",
        plot_bgcolor="#FAFAFA",
        font=dict(family="Inter, Arial, sans-serif", size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom", y=-0.18,
            xanchor="left", x=0,
            bgcolor="rgba(255,255,255,0.8)",
            bordercolor="#DDD", borderwidth=1,
        ),
        hovermode="closest",
        margin=dict(l=200, r=40, t=80, b=120),
    )

    # Row 1 x-axis (time)
    fig.update_xaxes(
        type="date",
        range=[min_date.isoformat(), max_date.isoformat()],
        showgrid=True, gridcolor="#EEE",
        row=1, col=1,
    )
    # Row 1 y-axis
    fig.update_yaxes(
        autorange="reversed",
        showgrid=False,
        tickfont=dict(size=11),
        row=1, col=1,
    )
    # Row 2 x-axis
    fig.update_xaxes(
        type="date",
        range=[min_date.isoformat(), max_date.isoformat()],
        showgrid=True, gridcolor="#EEE",
        row=2, col=1,
    )
    fig.update_yaxes(
        showgrid=True, gridcolor="#EEE",
        row=2, col=1,
    )


# ── HTML assembler ────────────────────────────────────────────────────────────

def _assemble_html(fig: go.Figure, calcs: dict[str, GoalCalc], title: str, today: date) -> str:
    plotly_div = fig.to_html(
        full_html=False,
        include_plotlyjs="cdn",
        config={"responsive": True, "scrollZoom": True},
    )

    cards_html = _build_summary_cards(calcs, today)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: Inter, Arial, sans-serif; background: #F5F6FA; color: #2D3436; }}
    header {{ background: #2D3436; color: #FFF; padding: 18px 32px; display: flex; align-items: center; gap: 16px; }}
    header h1 {{ font-size: 1.4rem; font-weight: 600; }}
    header .date-badge {{ background: #636E72; border-radius: 12px; padding: 4px 12px; font-size: 0.82rem; }}
    .chart-wrapper {{ padding: 16px 24px; }}
    .section-title {{ font-size: 1.05rem; font-weight: 600; color: #636E72;
                      letter-spacing: 0.05em; text-transform: uppercase;
                      margin: 24px 0 12px; padding: 0 24px; }}
    .cards {{ display: flex; flex-wrap: wrap; gap: 14px; padding: 0 24px 32px; }}
    .card {{ background: #FFF; border-radius: 10px; padding: 16px 20px; min-width: 280px;
             flex: 1 1 300px; border-left: 4px solid var(--accent);
             box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
    .card h3 {{ font-size: 0.95rem; margin-bottom: 8px; color: var(--accent); }}
    .card .badge {{ display: inline-block; border-radius: 8px; padding: 2px 8px;
                   font-size: 0.75rem; font-weight: 600; margin-bottom: 8px; }}
    .badge.on-track {{ background: #DFFFEB; color: #27AE60; }}
    .badge.behind   {{ background: #FFEAEA; color: #E74C3C; }}
    .card ul {{ list-style: none; font-size: 0.82rem; line-height: 1.8; color: #636E72; }}
    .card ul li span {{ color: #2D3436; font-weight: 500; }}
    .progress-bar-wrap {{ background: #EEE; border-radius: 6px; height: 8px; margin: 8px 0; overflow: hidden; }}
    .progress-bar {{ height: 8px; border-radius: 6px; background: var(--accent); }}
    footer {{ text-align: center; padding: 20px; font-size: 0.78rem; color: #B2BEC3; }}
  </style>
</head>
<body>
  <header>
    <h1>📆 {title}</h1>
    <span class="date-badge">Today: {today.isoformat()}</span>
  </header>

  <div class="chart-wrapper">
    {plotly_div}
  </div>

  <div class="section-title">Goal Back-Calculations</div>
  <div class="cards">
    {cards_html}
  </div>

  <footer>Generated by Inspiring Timelines · {today.isoformat()}</footer>
</body>
</html>"""


def _build_summary_cards(calcs: dict[str, GoalCalc], today: date) -> str:
    cards = []
    for name, calc in calcs.items():
        accent = _CATEGORY_COLORS.get("career", "#4A90D9")
        badge_cls = "on-track" if calc.on_track else "behind"
        badge_txt = "✅ On track" if calc.on_track else "⚠️ Behind"

        pct = calc.percent_complete
        progress_bar = f"""
        <div class="progress-bar-wrap">
          <div class="progress-bar" style="width:{min(100,pct):.1f}%"></div>
        </div>"""

        rate_lines = ""
        if calc.goal_type == "linear":
            rate_lines = f"""
            <li>Daily needed: <span>{calc.rate_daily:.2f} {calc.unit}</span></li>
            <li>Weekly needed: <span>{calc.rate_weekly:.1f} {calc.unit}</span></li>
            <li>Monthly needed: <span>{calc.rate_monthly:.1f} {calc.unit}</span></li>"""
        elif calc.goal_type == "financial":
            rate_lines = f"""
            <li>Monthly contribution: <span>{calc.monthly_contribution:,.2f} {calc.unit}</span></li>
            <li>Yearly contribution: <span>{calc.annual_contribution:,.2f} {calc.unit}</span></li>
            <li>Projected value: <span>{calc.projected_value_at_deadline:,.2f} {calc.unit}</span></li>"""
        elif calc.goal_type == "habit":
            rate_lines = f"""
            <li>Required pace: <span>{calc.rate_daily:.2f}/day ({calc.rate_weekly:.1f}/week)</span></li>"""
        elif calc.goal_type == "countdown":
            rate_lines = f"""
            <li>Weeks left: <span>{calc.days_remaining // 7}</span></li>
            <li>Months left: <span>{calc.days_remaining // 30}</span></li>"""

        proj = (f"<li>Projected: <span>{calc.projected_completion.isoformat()}</span></li>"
                if calc.projected_completion and calc.goal_type != "countdown" else "")
        gap_str = f"{calc.gap:+.1f} {calc.unit}" if calc.goal_type != "countdown" else ""

        card = f"""
    <div class="card" style="--accent:{accent}">
      <h3>{name}</h3>
      <span class="badge {badge_cls}">{badge_txt}</span>
      <p style="font-size:0.82rem;color:#636E72;margin-bottom:6px">
        {calc.current_value:.1f} / {calc.target_value:.1f} {calc.unit} · {pct:.1f}%
      </p>
      {progress_bar}
      <ul>
        <li>Deadline: <span>{calc.deadline.isoformat()}</span></li>
        <li>Days left: <span>{calc.days_remaining}</span></li>
        {f'<li>Gap: <span>{gap_str}</span></li>' if gap_str else ''}
        {rate_lines}
        {proj}
      </ul>
    </div>"""
        cards.append(card)
    return "\n".join(cards)


# ── Date utilities ────────────────────────────────────────────────────────────

def _pd(s: str | None) -> date:
    if not s:
        return date.today()
    return date.fromisoformat(str(s).strip())


def _to_ms(d: date) -> str:
    """Return date as ISO string for Plotly date axes."""
    return d.isoformat()


def _parse_period_label(label: str) -> date:
    """Parse '2025-03' → date(2025,3,1) for period labels."""
    try:
        parts = label.split("-")
        if len(parts) == 2:
            return date(int(parts[0]), int(parts[1]), 1)
        return date.fromisoformat(label)
    except Exception:
        return date.today()
