# 03 — Data Model

Everything here is dummy data, generated or hand-authored from scratch
within this project — no external routing API or real map data is used.

## `data/cities.py` — cities, distances, coordinates

Three related pieces:

- **`CITIES`**: 8 US cities, chosen to span a range of distances (from
  Las Vegas↔Los Angeles at 236mi to New York↔Los Angeles at 2451mi).
- **`DISTANCES`**: a hand-authored, symmetric, **complete graph** —
  every city has a known distance to every other city (approximate
  real-world air miles, for flavor, not survey-accurate). TSP needs a
  complete graph because any subset of the 8 cities might get requested
  as a tour, and every pair in that subset needs a direct distance for
  the permutation-cost calculation in `solvers/tsp.py`.
- **`COORDINATES`**: a planar `(x, y)` position per city, in
  miles-equivalent units — a simple equirectangular approximation of each
  city's real lat/long (`x = longitude × ~53 mi/deg`, `y = latitude × 69
  mi/deg`), shifted so the southwest-most point sits near the origin.
  This is *not* survey-accurate, but it's geometrically consistent enough
  that straight-line distances between these coordinates stay in the same
  ballpark as the authored `DISTANCES` table (checked: derived
  coordinate-distance / authored-distance ratio is 0.906–1.085 across all
  28 pairs). Two things depend on this: the A* heuristic
  (`docs/04-pathfinding-algorithms.md`) and the visualization
  (`docs/07-visualization.md`) — both need real 2D geometry, which a
  plain distance table doesn't provide.

## `data/road_network.py` — the per-leg waypoint graph

TSP's `DISTANCES` table only has one number per city pair — it can't
express "there are three ways to get from Denver to Austin, with
different fuel stations and tourist spots along each." That's what this
module generates: for every one of the 28 city pairs, a small local graph
of intermediate waypoints plus a no-stops "direct" edge.

**Why per-leg, not one giant graph.** TSP only ever travels between
consecutive cities in its chosen order, so a Denver↔Austin waypoint is
never useful to a Chicago↔Seattle route. Keeping every leg's graph
separate and small keeps each leg-planning search fast and independent —
which is also why `solvers/pathfinding.py` operates one leg at a time
rather than over one combined national graph.

**Generation, structurally:**

- For a leg of `leg_miles`, the waypoint count is
  `max(1, round(leg_miles / TARGET_STOP_SPACING_MILES) - 1)` where
  `TARGET_STOP_SPACING_MILES = 280` — enough stops that even the longest
  leg (New York↔Los Angeles, 2451mi, 8 waypoints) stays densely covered.
- Waypoints are placed by interpolating along the straight line between
  the two cities' coordinates, then perturbed perpendicular to that line
  ("jitter") so they don't sit in an unrealistically perfect row.
- Each waypoint gets tags: **`fuel_station` unconditionally**, plus
  independent 40% chances each of `tourist_spot` and `rest_stop` (a stop
  can be any combination of these three, including none beyond fuel).
- Edges: a chain of `service_road` edges through every waypoint in order,
  plus one `direct` edge city-to-city with no stops.

**Two invariants this generation deliberately protects, both found by
test failures during development, not designed in up front:**

1. **Every waypoint always has fuel.** An earlier version only guaranteed
   fuel on the *first* waypoint of a leg, leaving long real gaps later in
   the chain (New York↔Los Angeles had two consecutive non-fuel stops
   creating a ~988mi gap). Since a hard fuel-range guardrail
   (`docs/05-heuristics-and-guardrails.md`) depends on there being *some*
   route that stays under any reasonable limit, "every waypoint has fuel"
   turns `TARGET_STOP_SPACING_MILES` from a density preference into an
   actual feasibility guarantee — every leg is satisfiable at
   spacing-and-above fuel limits, checked by
   `tests/test_solvers.py::TestRoadNetwork::test_every_waypoint_has_fuel`
   and a full 28-leg sweep at 400mi.
2. **The triangle inequality holds within a leg**: the `direct` edge is
   never longer than the sum of the `service_road` chain. This sounds
   obvious but isn't automatic — an earlier version computed the direct
   edge from the *authored* `DISTANCES` table while the waypoint chain
   used *coordinate-derived* distances, and those two numbers don't
   always agree (that's the ~9% discrepancy noted above). Occasionally
   the mismatch was large enough that "shortest path with zero preference
   weighting" would nonsensically pick a multi-stop detour over the
   direct route — clearly wrong, and it broke a basic sanity test
   (`plan_leg(..., weights={"tourist_weight": 0, "safety_weight": 0})`
   should always return the direct route). The fix: **both** the direct
   edge and the waypoint chain are computed from the same coordinates
   (`miles_between()`, Euclidean distance in `COORDINATES`/waypoint
   space), so a leg's direct distance can differ slightly (~within 10%)
   from the `DISTANCES` table figure used by the TSP stage — an
   intentional divergence, analogous to "as the crow flies" (TSP's view)
   vs. "actual driving distance" (the pathfinding stage's view) in real
   routing.

**Determinism.** Each leg's random generation is seeded from
`"-".join(sorted((city_a, city_b))) + _SEED_SALT` — sorted so the seed is
order-independent (`get_leg("Denver", "Austin")` and
`get_leg("Austin", "Denver")` return identical data), and salted so this
project's dummy data doesn't collide with any other seeded-RNG code. This
means re-running the harness never changes the road network under your
feet mid-session, and the same leg produces the same waypoints across
runs — important for the tests in `docs/08-running-and-testing.md`,
which assert on specific route shapes.

## Node/edge shape, for reference

`get_leg(city_a, city_b)` returns:

```python
{
    "nodes": {
        "Denver": {"kind": "city", "coords": (919, 654), "tags": [], "has_fuel": True, "tourist_score": 5, "safety_rating": 10},
        "Denver - Austin Stop 1": {"kind": "waypoint", "coords": (...), "tags": ["fuel_station", "tourist_spot"], "has_fuel": True, "tourist_score": 8, "safety_rating": 6},
        ...
    },
    "edges": [
        ("Denver", "Denver - Austin Stop 1", 412.3, "service_road"),
        ("Denver - Austin Stop 1", "Austin", 358.1, "direct"),  # not really -- illustrative
        ("Denver", "Austin", 758.4, "direct"),
        ...
    ],
}
```

Cities always have `has_fuel=True`, `safety_rating=10`, `tourist_score=5`
— they're always a safe, fuel-available stop by construction, which
matters for the fuel-constraint search's correctness (`docs/04`).
