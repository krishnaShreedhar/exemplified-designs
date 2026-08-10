# 04 — Pathfinding Algorithms

`solvers/pathfinding.py` implements Dijkstra and A* by hand (`heapq`-based
priority queues), rather than delegating to a library like `networkx`'s
built-in solvers. The point of this exercise is understanding the
algorithms, not just calling one — so this doc goes into the actual
implementation choices, not just "we used Dijkstra."

## Unconstrained search (no fuel limit)

`_unconstrained_search` is standard Dijkstra/A*, generalized to also
handle the heuristic-weighted edge costs from
`docs/05-heuristics-and-guardrails.md`:

- State is just `node` (a city or waypoint name).
- Edge cost between two nodes is `combined_edge_cost(base_miles,
  dest_node_attrs, weights)` — distance plus/minus tag-based and
  code-based adjustments, never below `MIN_EDGE_COST`.
- A* adds `_heuristic(nodes, node, goal)` — straight-line coordinate
  distance to the goal, scaled by `ASTAR_HEURISTIC_SCALE` — to the
  priority used for queue ordering; Dijkstra uses `use_astar=False`,
  which makes the heuristic term always `0.0`, degenerating to plain
  Dijkstra. This is why `tests/test_solvers.py` can assert Dijkstra and
  A* always agree on `total_weighted_cost` and `route` for the same
  query — same underlying algorithm, different priority-ordering
  strategy, both provably optimal under non-negative edge weights.

### A stale-queue-entry bug worth knowing about

A classic Dijkstra/A* implementation bug, found and fixed during this
project: when a cheaper path to a node is found after that node is
already in the frontier, the old (more expensive) queue entry becomes
"stale" — still in the heap, but no longer the best-known path. It must
be skipped when popped, or the algorithm can do wasted work or, worse,
produce wrong results if the skip condition is wrong.

The **incorrect** first attempt compared the popped priority (`cost +
heuristic` for A*) directly against a pure-cost `best_cost` dict:

```python
if priority > best_cost.get(node, math.inf):
    continue  # WRONG
```

Since `cost + heuristic > cost` whenever `heuristic > 0` (true for
essentially every A* queue entry that isn't at the goal), this condition
was true for almost every fresh, valid entry too — not just stale ones —
which would have pruned nearly everything and broken A* (the default
algorithm) specifically. This was caught by re-reading the code before
ever running it, not by a failing test, precisely because it's the kind
of bug that produces "search returns *a* result" rather than an obvious
crash — the dangerous kind.

The **fix**: a `visited` set, checked and updated at pop time:

```python
if node in visited:
    continue  # a cheaper entry for this node was already processed
visited.add(node)
```

This is the standard technique and is correct under the algorithms'
core invariant — non-negative edge weights — because the *first* time a
node is popped, it's guaranteed to be via its cheapest path (Dijkstra) or
cheapest `f = g + h` estimate consistent with an admissible heuristic
(A*). Any later queue entry for the same node can therefore only be
equal or worse, so it's always safe to discard. `combined_edge_cost`'s
`MIN_EDGE_COST` floor exists specifically to keep this invariant intact
(`docs/05-heuristics-and-guardrails.md`).

## A*'s heuristic and why it's deliberately conservative

A* is only guaranteed optimal if its heuristic is **admissible** — never
overestimates the true remaining cost to the goal. Here, the "true"
straight-line coordinate heuristic has two things pushing against
admissibility:

1. **Coordinate-vs-table discrepancy.** `data/cities.py`'s coordinates
   overestimate the authored `DISTANCES` table by up to ~8.5% for some
   city pairs (see `docs/03-data-model.md`).
2. **Heuristic cost discounts.** A tourist-spot or rest-stop tag can push
   a real edge's cost *below* its raw distance (that's the whole point of
   the preference weighting) — so "distance to goal" can overestimate
   "weighted cost to goal" even before accounting for (1).

`ASTAR_HEURISTIC_SCALE = 0.75` scales the straight-line heuristic down to
stay conservative against both effects for the common case. This is
explicitly **an engineering approximation, not a proven bound** — a fully
rigorous admissible heuristic would need to account for the worst-case
combination of every possible tag discount along every possible path,
which isn't worth the complexity for a dummy-data learning project. In
practice this is verified empirically rather than proven: every test in
`tests/test_solvers.py::TestPathfinding::test_dijkstra_and_astar_agree_on_cost_and_route`
and the same assertion embedded across the pathfinding test suite confirm
A* and Dijkstra reach identical costs on this dataset. If you extend the
tag rules with a much larger discount, revisit this scale factor and
re-verify agreement — don't assume 0.75 stays safe indefinitely.

## Constrained search (hard fuel-range requirement)

This is the more interesting half, and the reason this module's docstring
opens with the **preference vs. requirement** distinction:

- **Preferences** (soft): "I'd like to pass a tourist spot." These are
  weighted terms in edge cost (`docs/05`). They never make a route
  infeasible — worst case, they're outweighed by distance.
- **Requirements** (hard): "never go more than N miles without fuel."
  This *cannot* be a cost penalty — a penalty just makes a bad route
  *expensive*, not *impossible*, and a route that technically stays
  reachable via an expensive penalty could still strand the traveler in
  the real scenario. It has to be enforced structurally.

**Mechanism: state-augmented shortest path**, a standard technique for
resource-constrained routing. Instead of searching over states `(node)`,
`_constrained_search` searches over `(node, miles_since_last_fuel)`. Any
transition where `miles_since_last_fuel + edge_miles > max_miles_between_fuel`
is never added to the frontier — not explored, not scored, not chosen —
so an infeasible route is structurally excluded rather than merely
discouraged. `miles_since_last_fuel` resets to `0` whenever the arriving
node `has_fuel`.

Fuel-state is bucketed (`FUEL_STATE_BUCKET = 1.0` mile) to keep the state
space small and finite — `(node, since_fuel)` pairs, not `(node,
continuous-real-number)` pairs — which matters because Dijkstra/A*
correctness and termination depend on a finite state space with
non-negative transition costs.

After the state-augmented search finds a path, `_constrained_search`
**independently recomputes exact (non-bucketed) fuel gaps** along the
final route as a sanity check: walk the route again, track true miles
since the last fuel stop, and confirm the true worst gap really is `<=
max_miles_between_fuel`. This is the `fuel_constraint` field in
`plan_leg()`'s return value (`max_miles_between_fuel`,
`max_gap_actual_miles`, `satisfied`). It's a second, independent
verification against the same claim the search already made — worth
having specifically because the bucketing above is an approximation, and
a search bug or a bucket-rounding edge case should be caught here rather
than silently trusted.

## `plan_leg()` — the public entry point

```python
plan_leg(city_a, city_b, algorithm="astar", weights=None, max_miles_between_fuel=None)
```

Validates: `algorithm` must be `"dijkstra"` or `"astar"`; `city_a !=
city_b`; if given, `max_miles_between_fuel` must be between 10 and 1000
(outside that range is almost certainly a user/model mistake, not a real
request — see `docs/05-heuristics-and-guardrails.md` on why this range
check is itself a small guardrail). Raises `PathfindingError` (a
`ValueError` subclass) on any violation, so `tools/dispatch.py` can turn
it into a normal tool-result error the model can react to, rather than a
crash.
