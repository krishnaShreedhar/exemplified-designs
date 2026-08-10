# 02 — Multi-Stage Architecture

## Two different problems, both called "find a route"

| | Shortest path | TSP |
|---|---|---|
| Question | Best way from A to B? | Best way to visit A, B, C, ... and return to start? |
| Algorithm | Dijkstra / A* | Search over permutations (or heuristics for large instances) |
| Constraint | Visit intermediate points freely | Visit **every named city exactly once** |

Early on, this project only did TSP, over a complete graph of direct
city-to-city distances. That's fine as long as "the route" means "the
order of cities" — but a real trip also has waypoints: which fuel
stations, which tourist stops, which rest areas you actually pass. That's
a *routing* question, not an *ordering* question, and needs the other
algorithm family (Dijkstra/A*) to answer well.

## Why two levels, not one combined search

The tempting-but-wrong approach: for every candidate TSP permutation of
the requested cities, run a full constrained shortest-path search on
every leg, and pick the permutation whose *total* constrained cost is
lowest. This is correct but wasteful — it reruns leg-level search
`(n-1)!` times when only the *chosen* permutation's legs actually need
detailed routing.

This project splits the work into two levels instead:

1. **TSP stage** (`solvers/tsp.py`) decides visit **order**, using a
   simplified/relaxed cost model: direct city-to-city distances from
   `data/cities.py`'s `DISTANCES` table. This is the same complete-graph
   TSP as before — brute-force exact, fine up to ~10-12 cities (see
   `docs/03-data-model.md`).
2. **Pathfinding stage** (`solvers/pathfinding.py`) decides the actual
   road-level **route** for each leg — but only for the `n-1` consecutive
   pairs in the order the TSP stage already chose, not for every
   permutation. This is where Dijkstra/A*, preferences, and the hard fuel
   constraint apply (see `docs/04-pathfinding-algorithms.md` and
   `docs/05-heuristics-and-guardrails.md`).

This is an intentional approximation: the TSP stage doesn't know about
waypoint-level preferences, so in principle a different visit order might
turn out to have a *lower total weighted cost* once waypoints are
factored in, and this design wouldn't find it. In practice, waypoint-level
weighting is a comparatively small perturbation on top of the direct
city-to-city distances, so an order that's optimal in direct-distance
terms is a very good order in weighted-route terms too, at the cost of a
much cheaper search. This tradeoff — "order cheaply on a relaxed
objective, then solve the expensive part for only the order you actually
picked" — is standard in two-stage/hierarchical route optimization.

## The multi-stage question: does the harness have multiple stages of calls?

Yes, and the model itself drives that, not fixed application code. There
are seven tools (`tools/specs.py`), which fall into three groups:

- **Discovery**: `list_available_cities`, `list_heuristics` — cheap,
  read-only, used to ground the model before it commits to a plan.
- **Granular staged tools**: `plan_city_order` (TSP only) and
  `plan_route_between_cities` (one leg's Dijkstra/A* only). Using these
  together means the model calls `plan_city_order` once, then
  `plan_route_between_cities` once per consecutive pair in the returned
  order — genuinely multiple sequential tool calls building on each
  other's output, the clearest example of the "loop" in
  `docs/01-harness-fundamentals.md` actually doing multi-step reasoning.
- **Combined convenience tool**: `plan_full_trip` — runs both stages
  server-side in one call (it's literally `solve_tsp` then `plan_leg` in
  a loop; see `solvers/trip.py`). One tool call gets a complete answer.

Plus `log_unsupported_constraint` (§06) and `visualize_trip` (§07), which
can follow any of the above.

## How does the model decide which path to take?

Entirely from the tool `description` fields in `tools/specs.py` — there's
no separate routing logic in `agent_harness.py` forcing a choice. The
descriptions explicitly say when to prefer which:

> `plan_full_trip`: "Prefer this over calling plan_city_order and
> plan_route_between_cities separately whenever the user just wants a
> full trip planned. Use the separate granular tools instead when you
> need to inspect or adjust one stage independently, e.g. re-routing a
> single leg after the order is already fixed, or explaining the two
> stages separately."

In practice (see the live-test transcript in `docs/08-running-and-testing.md`),
a "plan a trip visiting X, Y, Z" query reliably goes straight to
`plan_full_trip` — it's the obviously cheaper path for a full-trip ask,
and the description says so directly. The granular tools exist for
follow-up questions like "actually, avoid the fuel stop on the Denver→
Seattle leg and just show me that leg again" — re-running the whole trip
would be needlessly expensive and would recompute legs nothing asked to
change.

Both paths were kept and documented (rather than only shipping the
convenience tool) specifically so this comparison is visible: run the
same query against both and see the difference in tool-call count,
latency, and how much control the model has to correct one piece without
redoing everything.

## Why both, concretely

If you only had the granular tools: every simple "plan my trip" query
costs `1 + (n-1)` tool round-trips instead of 1, and the model has to get
the sequencing right itself (call `plan_city_order`, then read the
returned order, then issue the right number of `plan_route_between_cities`
calls in the right pairs) — more surface area for it to mess up.

If you only had the combined tool: there's no way to cheaply answer "why
did it choose this order" or "just re-route this one leg" without
recomputing the entire trip, and the two conceptually distinct
sub-problems (§ordering vs. §routing) are invisible to anyone reading the
tool-call trace, which defeats a lot of the point of this being a
*learning* exercise about the two algorithms.
