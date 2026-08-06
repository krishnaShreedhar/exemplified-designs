"""
Tool definitions for the TSP agent harness.

Each tool has two halves, and keeping them in sync is the whole game:
  1. A JSON-schema "spec" the LLM reads to decide *whether* and *how*
     to call the tool (names, types, descriptions -- no code).
  2. A Python function that actually does the work when called.

TOOL_SPECS is passed to the chat completion as `tools=...`.
dispatch_tool_call() maps a model-issued tool call back to real code.
"""

import json

from city_data import CITIES
from tsp_solver import TSPError, solve_tsp

TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "list_available_cities",
            "description": (
                "List every city known to the route-planning system. "
                "Call this if the user's requested city names are unclear, "
                "possibly misspelled, or you're not sure they're supported."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "solve_tsp",
            "description": (
                "Compute the shortest possible round trip that visits every "
                "given city exactly once and returns to the starting city "
                "(the classic Traveling Salesman Problem). Only call this "
                "with city names confirmed to exist in the system -- use "
                "list_available_cities first if unsure."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Names of the cities to visit, at least 2.",
                    },
                    "start_city": {
                        "type": "string",
                        "description": (
                            "City the trip starts and ends at. Must be one "
                            "of the entries in `cities`. Defaults to the "
                            "first city in the list if omitted."
                        ),
                    },
                },
                "required": ["cities"],
            },
        },
    },
]


def dispatch_tool_call(name: str, arguments: dict) -> dict:
    """
    Execute a tool call requested by the model and return a JSON-serializable
    result. Errors are returned as {"error": "..."} rather than raised, so
    the calling loop can hand them back to the model as a tool result and
    let it recover (e.g. retry with a corrected city name) instead of
    crashing the whole conversation.
    """
    try:
        if name == "list_available_cities":
            return {"cities": CITIES}

        if name == "solve_tsp":
            return solve_tsp(
                cities=arguments["cities"],
                start_city=arguments.get("start_city"),
            )

        return {"error": f"Unknown tool: {name}"}

    except TSPError as e:
        return {"error": str(e)}
    except (KeyError, TypeError) as e:
        return {"error": f"Bad arguments for {name}: {e}"}


def parse_tool_call_arguments(raw_arguments: str) -> dict:
    """Tool call arguments arrive from the API as a JSON string; parse defensively."""
    try:
        return json.loads(raw_arguments)
    except json.JSONDecodeError as e:
        raise ValueError(f"Model returned invalid JSON arguments: {raw_arguments!r}") from e
