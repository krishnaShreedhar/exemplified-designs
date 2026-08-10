"""
The seam between the model's tool-call requests and real Python code.

parse_tool_call_arguments: turns the model's raw JSON-string arguments
into a dict, raising ValueError (not crashing) on malformed JSON.

dispatch_tool_call: looks up the tool by name, calls the matching real
function, and returns a JSON-serializable dict -- or {"error": ...} if
the underlying call raised ValueError (every solver error in this
codebase -- TSPError, PathfindingError, UnknownLegError -- is a
ValueError subclass, so one except clause here covers all of them). The
model sees the error text as a normal tool result and can react to it
(retry with a corrected argument, or tell the user), instead of the
whole exchange crashing.
"""

import json

from data.cities import CITIES, COORDINATES
from heuristics.gaps import log_gap
from heuristics.registry import describe_heuristics
from solvers.pathfinding import plan_leg
from solvers.trip import plan_full_trip
from solvers.tsp import solve_tsp
from viz.visualize import render_trip


def parse_tool_call_arguments(raw_arguments: str) -> dict:
    try:
        parsed = json.loads(raw_arguments) if raw_arguments else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"Malformed tool call arguments (not valid JSON): {e}")
    if not isinstance(parsed, dict):
        raise ValueError(f"Tool call arguments must be a JSON object, got: {raw_arguments!r}")
    return parsed


def _weights_from_args(args: dict) -> dict:
    weights = {}
    if "tourist_weight" in args:
        weights["tourist_weight"] = args["tourist_weight"]
    if "safety_weight" in args:
        weights["safety_weight"] = args["safety_weight"]
    return weights


def _list_available_cities(args: dict) -> dict:
    return {"cities": [{"name": city, "coords": list(COORDINATES[city])} for city in CITIES]}


def _plan_city_order(args: dict) -> dict:
    return solve_tsp(args["cities"], args.get("start_city"))


def _plan_route_between_cities(args: dict) -> dict:
    return plan_leg(
        args["from_city"],
        args["to_city"],
        algorithm=args.get("algorithm", "astar"),
        weights=_weights_from_args(args),
        max_miles_between_fuel=args.get("max_miles_between_fuel"),
    )


def _plan_full_trip(args: dict) -> dict:
    return plan_full_trip(
        args["cities"],
        start_city=args.get("start_city"),
        algorithm=args.get("algorithm", "astar"),
        weights=_weights_from_args(args),
        max_miles_between_fuel=args.get("max_miles_between_fuel"),
    )


def _list_heuristics(args: dict) -> dict:
    return describe_heuristics()


def _log_unsupported_constraint(args: dict) -> dict:
    return log_gap(args["description"], args.get("example_request", ""))


def _visualize_trip(args: dict) -> dict:
    trip = plan_full_trip(
        args["cities"],
        start_city=args.get("start_city"),
        algorithm=args.get("algorithm", "astar"),
        weights=_weights_from_args(args),
        max_miles_between_fuel=args.get("max_miles_between_fuel"),
    )
    image_path = render_trip(trip)
    return {"image_path": image_path, "trip_summary": {k: v for k, v in trip.items() if k != "legs"}}


_HANDLERS = {
    "list_available_cities": _list_available_cities,
    "plan_city_order": _plan_city_order,
    "plan_route_between_cities": _plan_route_between_cities,
    "plan_full_trip": _plan_full_trip,
    "list_heuristics": _list_heuristics,
    "log_unsupported_constraint": _log_unsupported_constraint,
    "visualize_trip": _visualize_trip,
}


def dispatch_tool_call(name: str, arguments: dict) -> dict:
    handler = _HANDLERS.get(name)
    if handler is None:
        return {"error": f"Unknown tool: {name!r}. Known tools: {sorted(_HANDLERS)}"}
    try:
        return handler(arguments)
    except ValueError as e:
        return {"error": str(e)}
    except KeyError as e:
        return {"error": f"Missing required argument: {e}"}
