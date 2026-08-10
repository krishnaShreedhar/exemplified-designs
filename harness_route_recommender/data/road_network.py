"""
Dummy road network: for every city-pair leg, a small local graph of
intermediate waypoints (fuel stations, tourist spots, rest stops) plus
a "direct" no-stops edge using the exact figure from cities.DISTANCES.

Why per-leg, not one giant graph: TSP only ever needs to travel between
consecutive cities in its chosen order, so each leg's waypoints are only
useful to routes between that specific pair -- there's no reason for a
Denver<->Austin waypoint to connect to a Chicago<->Seattle waypoint. This
keeps every leg-planning search small and independent, which is also why
solvers/pathfinding.py operates one leg at a time.

Generation is deterministic (seeded RNG) so re-running the harness
doesn't change the road network under your feet mid-session.
"""

import math
import random

from data.cities import CITIES, COORDINATES, DISTANCES

TAGS = ("fuel_station", "tourist_spot", "rest_stop")

# Target spacing between consecutive stops (cities or waypoints) along a
# leg, in miles. Keeps every leg -- including the longest ones -- dense
# enough with fuel_station options that a reasonable max-fuel-range
# constraint (e.g. 300mi) stays satisfiable. This is a generation-time
# guarantee, not something the solver enforces.
TARGET_STOP_SPACING_MILES = 280

_SEED_SALT = "harness_route_recommender-road-network-v1"


def _rng_for_leg(city_a: str, city_b: str) -> random.Random:
    key = "-".join(sorted((city_a, city_b))) + _SEED_SALT
    return random.Random(key)


def _waypoint_count(leg_miles: float) -> int:
    return max(1, round(leg_miles / TARGET_STOP_SPACING_MILES) - 1)


def _interpolate(a_xy, b_xy, frac):
    return (a_xy[0] + (b_xy[0] - a_xy[0]) * frac, a_xy[1] + (b_xy[1] - a_xy[1]) * frac)


def _perpendicular_jitter(a_xy, b_xy, magnitude, sign):
    dx, dy = b_xy[0] - a_xy[0], b_xy[1] - a_xy[1]
    length = math.hypot(dx, dy) or 1.0
    # unit vector perpendicular to the city-to-city line
    px, py = -dy / length, dx / length
    return (px * magnitude * sign, py * magnitude * sign)


def _assign_tags(rng: random.Random) -> list[str]:
    # Every generated waypoint carries fuel_station -- this is what makes
    # the ~TARGET_STOP_SPACING_MILES spacing an actual feasibility
    # guarantee for the hard fuel-range guardrail, rather than just a
    # density target. tourist_spot / rest_stop are layered on top
    # independently (a stop can be both, one, or neither of these two),
    # so heuristic variety doesn't come at the cost of fuel coverage.
    tags = ["fuel_station"]
    if rng.random() < 0.4:
        tags.append("tourist_spot")
    if rng.random() < 0.4:
        tags.append("rest_stop")
    return tags


def _node_attrs(rng: random.Random, tags: list[str]) -> dict:
    has_fuel = "fuel_station" in tags
    tourist_score = rng.randint(6, 10) if "tourist_spot" in tags else rng.randint(0, 3)
    safety_rating = rng.randint(7, 10) if "rest_stop" in tags else rng.randint(3, 9)
    return {"tags": tags, "has_fuel": has_fuel, "tourist_score": tourist_score, "safety_rating": safety_rating}


def _build_leg(city_a: str, city_b: str) -> dict:
    """
    Returns {"nodes": {node_id: attrs}, "edges": [(u, v, miles, route_type)]}
    for the leg between city_a and city_b (order-independent).
    """
    rng = _rng_for_leg(city_a, city_b)
    leg_miles = DISTANCES[city_a][city_b]
    a_xy, b_xy = COORDINATES[city_a], COORDINATES[city_b]

    n = _waypoint_count(leg_miles)
    nodes = {
        city_a: {"kind": "city", "coords": a_xy, "tags": [], "has_fuel": True, "tourist_score": 5, "safety_rating": 10},
        city_b: {"kind": "city", "coords": b_xy, "tags": [], "has_fuel": True, "tourist_score": 5, "safety_rating": 10},
    }

    segment_spacing = leg_miles / (n + 1)

    waypoint_ids = []
    for i in range(1, n + 1):
        frac = i / (n + 1)
        base_xy = _interpolate(a_xy, b_xy, frac)
        # Jitter scales to the *segment* spacing, not the whole leg -- a
        # magnitude tied to leg_miles would let individual segments balloon
        # far past TARGET_STOP_SPACING_MILES on long legs even though the
        # waypoint *count* was chosen to keep spacing tight.
        jitter_mag = 0.15 * segment_spacing * rng.uniform(0.5, 1.0)
        sign = 1 if i % 2 == 1 else -1
        jx, jy = _perpendicular_jitter(a_xy, b_xy, jitter_mag, sign)
        coords = (base_xy[0] + jx, base_xy[1] + jy)

        tags = _assign_tags(rng)
        node_id = f"{city_a} - {city_b} Stop {i}"
        nodes[node_id] = {"kind": "waypoint", "coords": coords, **_node_attrs(rng, tags)}
        waypoint_ids.append(node_id)

    def miles_between(u, v):
        ux, uy = nodes[u]["coords"]
        vx, vy = nodes[v]["coords"]
        return round(math.hypot(ux - vx, uy - vy), 1)

    chain = [city_a, *waypoint_ids, city_b]
    edges = [
        (chain[i], chain[i + 1], miles_between(chain[i], chain[i + 1]), "service_road")
        for i in range(len(chain) - 1)
    ]
    # The direct highway: no stops. Deliberately computed from the same
    # coordinates as the waypoint chain (not the DISTANCES table) so the
    # triangle inequality holds within this leg -- "no detour" must always
    # be the shortest option, or "prefer distance only" searches could
    # nonsensically pick a route via stops over a nonstop one. This means
    # a leg's direct distance can differ slightly (~within 10%) from the
    # DISTANCES table figure used by the TSP ordering stage -- an
    # intentional divergence, analogous to "as the crow flies" vs "actual
    # driving distance" in real routing. See docs/03-data-model.md.
    edges.append((city_a, city_b, miles_between(city_a, city_b), "direct"))

    return {"nodes": nodes, "edges": edges}


def _build_all_legs() -> dict:
    legs = {}
    for i, a in enumerate(CITIES):
        for b in CITIES[i + 1:]:
            legs[frozenset((a, b))] = _build_leg(a, b)
    return legs


LEGS = _build_all_legs()


class UnknownLegError(ValueError):
    pass


def get_leg(city_a: str, city_b: str) -> dict:
    """{"nodes": {...}, "edges": [...]} for the road network between two cities."""
    key = frozenset((city_a, city_b))
    if city_a not in CITIES or city_b not in CITIES:
        raise UnknownLegError(f"Unknown city in leg request: {city_a!r}, {city_b!r}. Known cities: {CITIES}")
    if key not in LEGS:
        raise UnknownLegError(f"No road network generated for leg {city_a} <-> {city_b}")
    return LEGS[key]
