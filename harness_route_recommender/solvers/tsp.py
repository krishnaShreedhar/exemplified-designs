"""
Exact brute-force TSP solver.

This is the "dumb but correct" part of the harness on purpose: the point
of this exercise is the agent plumbing around it, not solver cleverness.
Brute force is fine for ~8-10 cities (this dummy dataset has 8); it stops
scaling well before ~12 cities (11! = 39.9M permutations).
"""

import itertools

from data.cities import CITIES, DISTANCES


class TSPError(ValueError):
    """Raised for invalid TSP requests (unknown city, too few cities, etc)."""


def solve_tsp(cities: list[str], start_city: str | None = None) -> dict:
    """
    Find the shortest round trip that visits every city in `cities`
    exactly once and returns to the starting city.

    Args:
        cities: city names to visit. Must be known cities (see CITIES).
                Duplicates are ignored; at least 2 distinct cities required.
        start_city: which city the tour starts (and ends) at. Defaults to
                    the first entry in `cities` if not given.

    Returns:
        dict with keys: route (list[str], start city repeated at the end),
        total_distance_miles (int), legs (list of {from, to, miles}).

    Raises:
        TSPError: if a city name is unknown or fewer than 2 distinct
                  cities are given.
    """
    unique_cities = list(dict.fromkeys(cities))  # de-dupe, preserve order

    unknown = [c for c in unique_cities if c not in DISTANCES]
    if unknown:
        raise TSPError(
            f"Unknown city name(s): {unknown}. Known cities: {CITIES}"
        )

    if len(unique_cities) < 2:
        raise TSPError("Need at least 2 distinct cities to form a tour.")

    if start_city is None:
        start_city = unique_cities[0]
    elif start_city not in unique_cities:
        raise TSPError(
            f"start_city '{start_city}' must be one of the cities to visit: "
            f"{unique_cities}"
        )

    remaining = [c for c in unique_cities if c != start_city]

    best_order = None
    best_distance = None

    for perm in itertools.permutations(remaining):
        tour = (start_city, *perm, start_city)
        total = sum(
            DISTANCES[tour[i]][tour[i + 1]] for i in range(len(tour) - 1)
        )
        if best_distance is None or total < best_distance:
            best_distance = total
            best_order = tour

    legs = [
        {"from": best_order[i], "to": best_order[i + 1], "miles": DISTANCES[best_order[i]][best_order[i + 1]]}
        for i in range(len(best_order) - 1)
    ]

    return {
        "route": list(best_order),
        "total_distance_miles": best_distance,
        "legs": legs,
    }
