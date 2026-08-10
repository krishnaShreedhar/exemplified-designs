"""
Tool schemas: the ONLY thing the model ever sees of this codebase. Each
entry here is JSON Schema plus natural-language descriptions -- no Python
leaks through. The descriptions are how the model decides *which* tool to
call and *when*; see docs/02-multi-stage-architecture.md for how these
seven tools relate to each other and why both a granular set and a
combined convenience tool exist.

Naming mirrors the two-level solving architecture:
  - plan_city_order        -> TSP only (visit order)
  - plan_route_between_cities -> Dijkstra/A* only (one leg)
  - plan_full_trip          -> both, one call (convenience)
"""

_WEIGHT_PARAMS = {
    "tourist_weight": {
        "type": "number",
        "description": "How strongly to favor routes passing tourist spots. 0 disables, 1.0 is default, higher = stronger preference.",
        "default": 1.0,
    },
    "safety_weight": {
        "type": "number",
        "description": "How strongly to favor routes with safe rest stops / fuel stations and away from low safety-rated waypoints. 0 disables, 1.0 is default.",
        "default": 1.0,
    },
    "max_miles_between_fuel": {
        "type": "number",
        "description": (
            "HARD constraint (not a preference): every stretch of the route between fuel-capable "
            "stops must be at most this many miles. Omit for no fuel constraint. If set, must be "
            "between 10 and 1000. Use this for 'never go more than N miles without fuel' requests -- "
            "it structurally excludes infeasible routes rather than merely penalizing them."
        ),
    },
    "algorithm": {
        "type": "string",
        "enum": ["astar", "dijkstra"],
        "description": (
            "Search algorithm for leg-level routing. 'astar' (default) is faster via a distance-to-goal "
            "heuristic; 'dijkstra' explores more broadly and is a useful ground-truth comparison. Both "
            "always agree on the optimal cost -- pick 'dijkstra' only if explicitly asked to compare or "
            "to avoid heuristic-related doubt."
        ),
        "default": "astar",
    },
}


def _leg_params(*, required_fuel_and_algo=True) -> dict:
    props = dict(_WEIGHT_PARAMS)
    return props


TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "list_available_cities",
            "description": (
                "List every city known to the route planner, with planar coordinates. Call this if "
                "you're unsure whether a city name the user gave is supported (e.g. to check/correct "
                "spelling) or the user asks what cities are available."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_city_order",
            "description": (
                "Stage 1 of route planning: given a set of cities to visit, find the optimal VISIT ORDER "
                "-- a full round trip that visits each city exactly once and returns to the start -- using "
                "exact TSP over city-to-city distances. This decides order only; it does NOT plan the "
                "actual road-level route between consecutive cities (use plan_route_between_cities for "
                "that, or plan_full_trip to get both in one call). Use this alone only when the user cares "
                "about visit order / overall distance and not waypoint-level routing detail."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "City names to visit (at least 2 distinct, known cities).",
                    },
                    "start_city": {
                        "type": "string",
                        "description": "City the round trip starts and ends at. Defaults to the first entry in cities.",
                    },
                },
                "required": ["cities"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_route_between_cities",
            "description": (
                "Stage 2 of route planning: plan the detailed road route for a SINGLE leg between two "
                "specific cities, using Dijkstra or A* over local waypoints (fuel stations, tourist spots, "
                "rest stops). Use this after plan_city_order has fixed a visit order, once per consecutive "
                "pair in that order -- or directly, when the user only asks about one point-to-point leg."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "from_city": {"type": "string", "description": "Starting city of this leg."},
                    "to_city": {"type": "string", "description": "Ending city of this leg."},
                    **_leg_params(),
                },
                "required": ["from_city", "to_city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_full_trip",
            "description": (
                "Convenience tool: plans an ENTIRE multi-city trip end-to-end in one call -- optimal visit "
                "order (TSP) AND a detailed waypoint-level road route for every leg (Dijkstra/A*), applying "
                "the same preferences and fuel constraint throughout. Prefer this over calling "
                "plan_city_order and plan_route_between_cities separately whenever the user just wants a "
                "full trip planned. Use the separate granular tools instead when you need to inspect or "
                "adjust one stage independently, e.g. re-routing a single leg after the order is already "
                "fixed, or explaining the two stages separately."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "City names to visit (at least 2 distinct, known cities).",
                    },
                    "start_city": {
                        "type": "string",
                        "description": "City the round trip starts and ends at. Defaults to the first entry in cities.",
                    },
                    **_leg_params(),
                },
                "required": ["cities"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_heuristics",
            "description": (
                "List every routing preference (soft, tunable via tourist_weight / safety_weight) and hard "
                "constraint (max_miles_between_fuel) currently supported, with human-readable descriptions "
                "of what each does. Call this if the user asks what kinds of preferences or constraints are "
                "supported, or before guessing at weight values for an unusual request."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "log_unsupported_constraint",
            "description": (
                "Record a routing preference or constraint the user asked for that is NOT supported by any "
                "current tool (e.g. 'avoid toll roads', 'prefer scenic byways', 'only travel during "
                "daylight'). This only logs the request for future review -- it does NOT apply the "
                "constraint. After calling this, tell the user plainly that the constraint isn't supported "
                "yet; never imply it was applied to their route."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {
                        "type": "string",
                        "description": "Plain description of the unsupported constraint or preference.",
                    },
                    "example_request": {
                        "type": "string",
                        "description": "The user's original phrasing, if useful context for later review.",
                    },
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "visualize_trip",
            "description": (
                "Generate a coordinates-based map image (PNG) of a planned trip: every known city for "
                "context, the chosen visit order, and the waypoint-level route for each leg, color-coded "
                "with markers for tourist spots / rest stops / fuel stations. Call this when the user asks "
                "to see, visualize, or get a picture/map of a route. Returns a local file path to the saved "
                "image -- tell the user the path so they can open it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "City names to visit (at least 2 distinct, known cities).",
                    },
                    "start_city": {
                        "type": "string",
                        "description": "City the round trip starts and ends at. Defaults to the first entry in cities.",
                    },
                    **_leg_params(),
                },
                "required": ["cities"],
            },
        },
    },
]
