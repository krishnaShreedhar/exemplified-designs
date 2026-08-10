"""
Constrained shortest-path solver for a single leg (between two consecutive
cities in a chosen TSP order), over the local waypoint graph from
data/road_network.py.

Two distinct kinds of constraint, deliberately handled by different
mechanisms -- this distinction is the main point of this module:

  - PREFERENCES (soft): "I'd like to pass a tourist spot", "prefer safer
    stops". These become weighted terms in the edge cost via
    heuristics.registry.combined_edge_cost. They never make a route
    infeasible -- worst case, they're outweighed by distance.

  - REQUIREMENTS (hard): "never go more than 300 miles without fuel".
    This can't be a cost penalty -- a penalty just makes an infeasible
    route *expensive*, not impossible, and an LLM-driven caller could
    still end up with a route that strands the user. It's enforced
    structurally instead, via state augmentation: the search state is
    (node, miles_since_last_fuel) rather than just (node), and any
    transition that would exceed the limit is never added to the
    frontier -- it's not explored, not scored, not chosen. This is the
    standard "resource-constrained shortest path" technique.

Both Dijkstra and A* are hand-written here (not delegated to a library)
because the point of this exercise is understanding the algorithms, not
just calling one.
"""

import heapq
import math

from data.road_network import get_leg
from heuristics.registry import combined_edge_cost

# A* heuristic uses straight-line distance to the goal, scaled down to
# stay a safe underestimate: data/cities.py coordinates overestimate real
# road distance by up to ~8.5% for some city pairs, and heuristic tag
# discounts can push true edge cost below raw distance too. Scaling by
# less than 1/1.085 keeps the heuristic conservative against both effects
# for the common case; this is an engineering approximation, not a proven
# bound -- see docs/05-heuristics-and-guardrails.md.
ASTAR_HEURISTIC_SCALE = 0.75

# Bucket size (miles) for the fuel-state dimension of the constrained
# search. Smaller = more precise, larger state space. 1 mile is plenty of
# precision for a graph this small.
FUEL_STATE_BUCKET = 1.0


class PathfindingError(ValueError):
    pass


def _build_adjacency(leg: dict) -> dict:
    adjacency = {node: [] for node in leg["nodes"]}
    for u, v, miles, route_type in leg["edges"]:
        adjacency[u].append((v, miles, route_type))
        adjacency[v].append((u, miles, route_type))
    return adjacency


def _heuristic(nodes: dict, node_id: str, goal_id: str) -> float:
    x1, y1 = nodes[node_id]["coords"]
    x2, y2 = nodes[goal_id]["coords"]
    return math.hypot(x1 - x2, y1 - y2) * ASTAR_HEURISTIC_SCALE


def _reconstruct(came_from: dict, end_state) -> list:
    path = [end_state]
    while path[-1] in came_from:
        path.append(came_from[path[-1]])
    path.reverse()
    return [state[0] if isinstance(state, tuple) else state for state in path]


def _summarize_route(nodes: dict, route: list[str], edges_used_miles: list[float]) -> dict:
    stops = [
        {
            "node": node_id,
            "kind": nodes[node_id]["kind"],
            "tags": nodes[node_id].get("tags", []),
            "coords": list(nodes[node_id]["coords"]),
        }
        for node_id in route
    ]
    return {
        "route": route,
        "stops": stops,
        "total_distance_miles": round(sum(edges_used_miles), 1),
    }


def _unconstrained_search(leg: dict, start: str, goal: str, weights: dict, use_astar: bool) -> dict:
    nodes, adjacency = leg["nodes"], _build_adjacency(leg)

    best_cost = {start: 0.0}
    came_from = {}
    edge_miles_used = {start: 0.0}
    frontier = [(0.0, start)]
    visited = set()

    while frontier:
        _priority, node = heapq.heappop(frontier)
        if node in visited:
            continue  # stale queue entry -- a cheaper one for this node was already processed
        visited.add(node)
        if node == goal:
            break
        for neighbor, miles, _route_type in adjacency[node]:
            edge_cost = combined_edge_cost(miles, nodes[neighbor], weights)
            new_cost = best_cost[node] + edge_cost
            if new_cost < best_cost.get(neighbor, math.inf):
                best_cost[neighbor] = new_cost
                came_from[neighbor] = node
                edge_miles_used[neighbor] = miles
                priority = new_cost + (_heuristic(nodes, neighbor, goal) if use_astar else 0.0)
                heapq.heappush(frontier, (priority, neighbor))

    if goal not in best_cost:
        raise PathfindingError(f"No route found between {start!r} and {goal!r}")

    route = _reconstruct(came_from, goal)
    edge_miles = [edge_miles_used[n] for n in route[1:]]
    result = _summarize_route(nodes, route, edge_miles)
    result["total_weighted_cost"] = round(best_cost[goal], 1)
    return result


def _fuel_state_key(node: str, since_fuel: float) -> tuple:
    return (node, round(since_fuel / FUEL_STATE_BUCKET) * FUEL_STATE_BUCKET)


def _constrained_search(
    leg: dict, start: str, goal: str, weights: dict, use_astar: bool, max_miles_between_fuel: float
) -> dict:
    nodes, adjacency = leg["nodes"], _build_adjacency(leg)

    start_state = _fuel_state_key(start, 0.0)
    best_cost = {start_state: 0.0}
    came_from = {}
    edge_miles_used = {}
    frontier = [(0.0, start_state)]
    goal_state_found = None
    visited = set()

    while frontier:
        _priority, state = heapq.heappop(frontier)
        if state in visited:
            continue  # stale queue entry -- a cheaper one for this state was already processed
        visited.add(state)
        node, since_fuel = state
        if node == goal:
            goal_state_found = state
            break

        for neighbor, miles, _route_type in adjacency[node]:
            new_since_fuel = since_fuel + miles
            if new_since_fuel > max_miles_between_fuel:
                continue  # infeasible: would run out of fuel mid-edge
            if nodes[neighbor].get("has_fuel"):
                new_since_fuel = 0.0

            edge_cost = combined_edge_cost(miles, nodes[neighbor], weights)
            new_cost = best_cost[state] + edge_cost
            new_state = _fuel_state_key(neighbor, new_since_fuel)

            if new_cost < best_cost.get(new_state, math.inf):
                best_cost[new_state] = new_cost
                came_from[new_state] = state
                edge_miles_used[new_state] = miles
                h = _heuristic(nodes, neighbor, goal) if use_astar else 0.0
                heapq.heappush(frontier, (new_cost + h, new_state))

    if goal_state_found is None:
        raise PathfindingError(
            f"No route between {start!r} and {goal!r} keeps every gap "
            f"under {max_miles_between_fuel} miles between fuel stops. "
            "Try raising max_miles_between_fuel."
        )

    full_state_path = [goal_state_found]
    while full_state_path[-1] in came_from:
        full_state_path.append(came_from[full_state_path[-1]])
    full_state_path.reverse()

    route = [s[0] for s in full_state_path]
    edge_miles = [edge_miles_used[s] for s in full_state_path[1:]]

    result = _summarize_route(nodes, route, edge_miles)
    result["total_weighted_cost"] = round(best_cost[goal_state_found], 1)

    # Recompute exact (non-bucketed) fuel gaps along the final route as an
    # independent sanity check on the bucketed state search above.
    gaps = []
    since = 0.0
    for node_id, miles in zip(route[1:], edge_miles):
        since += miles
        gaps.append(since)
        if nodes[node_id].get("has_fuel"):
            since = 0.0
    max_gap = max(gaps) if gaps else 0.0

    result["fuel_constraint"] = {
        "max_miles_between_fuel": max_miles_between_fuel,
        "max_gap_actual_miles": round(max_gap, 1),
        "satisfied": max_gap <= max_miles_between_fuel + 1e-6,
    }
    return result


def plan_leg(
    city_a: str,
    city_b: str,
    algorithm: str = "astar",
    weights: dict | None = None,
    max_miles_between_fuel: float | None = None,
) -> dict:
    """
    Plan a single leg between two cities over the local waypoint graph.

    algorithm: "dijkstra" or "astar".
    weights: soft heuristic weights, see heuristics.registry.DEFAULT_WEIGHTS.
    max_miles_between_fuel: if set, a hard guardrail -- every stretch of the
        route between fuel-capable stops (including start/end cities, which
        always have fuel) must be <= this many miles. None = unconstrained.
    """
    if algorithm not in ("dijkstra", "astar"):
        raise PathfindingError(f"Unknown algorithm {algorithm!r}, expected 'dijkstra' or 'astar'")
    if city_a == city_b:
        raise PathfindingError("from_city and to_city must differ")

    leg = get_leg(city_a, city_b)
    use_astar = algorithm == "astar"

    if max_miles_between_fuel is None:
        result = _unconstrained_search(leg, city_a, city_b, weights or {}, use_astar)
        result["fuel_constraint"] = None
    else:
        if not (10 <= max_miles_between_fuel <= 1000):
            raise PathfindingError("max_miles_between_fuel must be between 10 and 1000")
        result = _constrained_search(leg, city_a, city_b, weights or {}, use_astar, max_miles_between_fuel)

    result["from"] = city_a
    result["to"] = city_b
    result["algorithm"] = algorithm
    return result
