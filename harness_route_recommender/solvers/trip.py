"""
Combined convenience solver: TSP city ordering + per-leg pathfinding,
composed into one call.

This is deliberately built ON TOP of solvers/tsp.py and
solvers/pathfinding.py rather than duplicating their logic -- it exists
so the harness can offer both a granular multi-stage tool set (the model
calls plan_city_order, then plan_route_between_cities once per leg) and a
single-call convenience tool (plan_full_trip) without maintaining two
separate implementations. See docs/02-multi-stage-architecture.md for why
both are offered.
"""

from solvers.pathfinding import plan_leg
from solvers.tsp import solve_tsp


def plan_full_trip(
    cities: list[str],
    start_city: str | None = None,
    algorithm: str = "astar",
    weights: dict | None = None,
    max_miles_between_fuel: float | None = None,
) -> dict:
    """
    Plan an entire multi-city trip: TSP visit order, then a detailed
    waypoint-level route for every consecutive leg in that order.

    Raises TSPError (unknown/too-few cities) or PathfindingError (bad
    algorithm, same-city leg, infeasible fuel constraint on some leg) --
    both are ValueError subclasses, so callers that just want "a route
    error" can catch ValueError.
    """
    tsp_result = solve_tsp(cities, start_city)
    route = tsp_result["route"]  # includes the return-to-start repeat

    legs = [
        plan_leg(a, b, algorithm=algorithm, weights=weights, max_miles_between_fuel=max_miles_between_fuel)
        for a, b in zip(route[:-1], route[1:])
    ]

    total_distance = round(sum(leg["total_distance_miles"] for leg in legs), 1)
    total_weighted_cost = round(sum(leg["total_weighted_cost"] for leg in legs), 1)

    fuel_satisfied = None
    if max_miles_between_fuel is not None:
        fuel_satisfied = all(leg["fuel_constraint"]["satisfied"] for leg in legs)

    return {
        "city_order": route,
        "tsp_total_distance_miles": tsp_result["total_distance_miles"],
        "legs": legs,
        "total_distance_miles": total_distance,
        "total_weighted_cost": total_weighted_cost,
        "max_miles_between_fuel": max_miles_between_fuel,
        "fuel_constraint_satisfied": fuel_satisfied,
        "algorithm": algorithm,
    }
