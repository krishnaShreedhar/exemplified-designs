# 07 — Visualization

`viz/visualize.py`'s `render_trip()` draws a planned trip onto a PNG: every
known city for geographic context, plus the actual chosen route (visit
order and every leg's waypoints) drawn on top.

## Why the picture and the solvers can't disagree

The visualization deliberately reuses the exact same coordinate system
the solvers already use — `data.cities.COORDINATES` for cities, and each
leg's own `nodes[...]["coords"]` (from `data/road_network.py`, see
`docs/03-data-model.md`) for waypoints. There's no separate "layout
engine" computing where things should appear on screen; the picture is
built directly from the same numbers `solvers/pathfinding.py` searched
over. This matters because a visualization with independently-derived
positions could show a route that looks geometrically wrong (crossing
itself, a "shortcut" that isn't in the data) even when the underlying
route is correct — the numbers would just disagree with the picture. Here
they can't, by construction.

## What gets drawn

- Every known city (`data.cities.CITIES`), light gray, for context — even
  ones not on the current trip, so the trip's shape relative to the whole
  network is visible.
- Each leg of the trip in a distinct color (`_LEG_COLORS`, cycling),
  connecting its actual stop sequence (`leg["stops"]`, from
  `plan_leg()`'s result) — not just city-to-city, but through every
  waypoint the search actually chose.
- Waypoints styled by tag, with a fixed priority when a stop has multiple
  tags (`tourist_spot` ★ > `rest_stop` ▲ > `fuel_station` ■), so the most
  visually distinctive marker wins rather than stacking or hiding.
- Cities on the trip get bold labels; cities not on the trip get smaller
  gray labels — both entered are always visible, but the ones the user
  cares about stand out.
- A title summarizing the trip: visit order, total distance, algorithm,
  and (if a fuel constraint was set) whether it was satisfied.

## Design choices worth calling out

- **`matplotlib.use("Agg")`** is set before importing `pyplot` —
  non-interactive, file-only backend. This runs inside a CLI/agent
  harness with no guaranteed display; it must never try to pop up a
  window.
- **Legend placed outside the axes** (`bbox_to_anchor=(1.02, 1.0)`) rather
  than inside the plot at a fixed corner. An in-plot legend reliably
  collided with some city's label depending on which cities happened to
  be on the trip (this dummy map's 8 cities cluster near every corner) —
  found by literally looking at generated images during development, a
  reminder that "run the code and look at the actual output" catches
  things a purely textual review won't.
- Output goes to `tmp/trip_<timestamp>.png` by default (gitignored,
  `docs/08-running-and-testing.md` covers cleanup), or an explicit path
  if the caller provides one — `render_trip(trip, output_path=...)`.

## How the model uses this

The `visualize_trip` tool (`tools/specs.py` / `tools/dispatch.py`) takes
the same arguments as `plan_full_trip`, internally calls `plan_full_trip`
to get a trip, then `render_trip` to draw it, and returns the saved file
path plus a compact trip summary (legs omitted, since the model already
has the map). The tool description tells the model to call this "when
the user asks to see, visualize, or get a picture/map of a route" and to
share the returned path — confirmed working live in
`docs/08-running-and-testing.md`'s test transcript, where the model
correctly called `visualize_trip` after the user asked to "show me a
map" and surfaced the file path in its final answer.
