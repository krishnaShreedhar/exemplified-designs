"""
Coordinates-based visualization of a planned trip: every known city for
context, plus the actual chosen route (city order + waypoints) drawn on
top, using the same planar coordinates (data.cities.COORDINATES,
data.road_network waypoint coords) that the A* heuristic and the solvers
already use -- the picture and the solver agree on geometry by
construction, not by coincidence.

Backend is forced to "Agg" (non-interactive, file-only) because this runs
inside a CLI/agent harness with no guaranteed display -- it never tries
to pop up a window, only ever saves a PNG.
"""

import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from data.cities import CITIES, COORDINATES

_OUTPUT_DIR = Path(__file__).parent.parent / "tmp"

_TAG_STYLE = {
    "tourist_spot": {"marker": "*", "color": "#d97706", "size": 160, "z": 5},
    "rest_stop": {"marker": "^", "color": "#059669", "size": 90, "z": 4},
    "fuel_station": {"marker": "s", "color": "#6b7280", "size": 50, "z": 3},
}
_DEFAULT_STOP_STYLE = {"marker": "o", "color": "#6b7280", "size": 40, "z": 3}
_CITY_STYLE = {"marker": "o", "color": "#1d4ed8", "size": 260, "z": 6}
_LEG_COLORS = ["#dc2626", "#7c3aed", "#0891b2", "#65a30d", "#db2777", "#ea580c", "#0284c7"]


def _stop_style(tags: list[str]) -> dict:
    # Priority order when a stop carries multiple tags: pick the most
    # visually distinctive one so tourist/rest markers aren't hidden
    # under the generic fuel-station square.
    for tag in ("tourist_spot", "rest_stop", "fuel_station"):
        if tag in tags:
            return _TAG_STYLE[tag]
    return _DEFAULT_STOP_STYLE


def render_trip(trip: dict, output_path: str | None = None) -> str:
    """
    Draw a plan_full_trip()-shaped result (city_order + legs, each leg a
    plan_leg()-shaped dict with "stops") onto a PNG. Returns the absolute
    path written.
    """
    fig, ax = plt.subplots(figsize=(11, 7))

    # Every known city, for geographic context, even ones not on this trip.
    for city in CITIES:
        x, y = COORDINATES[city]
        ax.scatter(x, y, s=90, c="#d1d5db", zorder=1)
        ax.annotate(city, (x, y), textcoords="offset points", xytext=(6, -12), fontsize=8, color="#6b7280")

    legend_seen = set()
    for i, leg in enumerate(trip["legs"]):
        color = _LEG_COLORS[i % len(_LEG_COLORS)]
        xs = [stop["coords"][0] for stop in leg["stops"]]
        ys = [stop["coords"][1] for stop in leg["stops"]]
        ax.plot(xs, ys, "-", color=color, linewidth=2, zorder=2, label=f"{leg['from']} -> {leg['to']}")

        for stop in leg["stops"]:
            if stop["kind"] == "city":
                style = _CITY_STYLE
            else:
                style = _stop_style(stop["tags"])
            ax.scatter(
                *stop["coords"], marker=style["marker"], c=style["color"], s=style["size"], zorder=style["z"]
            )
            if style is not _DEFAULT_STOP_STYLE and stop["kind"] != "city":
                for tag, tag_style in _TAG_STYLE.items():
                    if tag_style is style and tag not in legend_seen:
                        legend_seen.add(tag)
                        ax.scatter([], [], marker=tag_style["marker"], c=tag_style["color"], label=tag)

    for city in trip["city_order"]:
        x, y = COORDINATES[city]
        ax.annotate(city, (x, y), textcoords="offset points", xytext=(6, 8), fontsize=10, fontweight="bold")

    fuel_note = ""
    if trip.get("max_miles_between_fuel") is not None:
        status = "OK" if trip["fuel_constraint_satisfied"] else "VIOLATED"
        fuel_note = f" | max {trip['max_miles_between_fuel']}mi/fuel: {status}"

    ax.set_title(
        f"Trip: {' -> '.join(trip['city_order'])}\n"
        f"{trip['total_distance_miles']} miles ({trip['algorithm']}){fuel_note}"
    )
    ax.set_xlabel("x (miles-equivalent)")
    ax.set_ylabel("y (miles-equivalent)")
    # Placed outside the axes (not "upper left"/etc inside the plot) because
    # cities cluster near every corner of this dummy map -- an inside legend
    # reliably collides with some city's label depending on which cities are
    # on the trip.
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=8, framealpha=0.9)
    ax.set_aspect("equal", adjustable="datalim")

    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        output_path = str(_OUTPUT_DIR / f"trip_{int(time.time())}.png")
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    return str(Path(output_path).resolve())
