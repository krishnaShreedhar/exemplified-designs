"""
Agentic harness: an NVIDIA-hosted LLM decides when to call route-planning
tools, we execute them, and the model turns the raw result into a
natural-language answer.

The "harness" is this loop:

    user message
        -> model (with tool specs attached)
        -> model either answers directly, or emits tool call(s)
        -> we execute the tool call(s) in Python
        -> tool result(s) fed back to the model as new messages
        -> repeat until the model responds with plain content (no more
           tool calls), or we hit a safety cap on iterations

Route planning here is two-stage (see docs/02-multi-stage-architecture.md):
  1. TSP decides which ORDER to visit the named cities in.
  2. Dijkstra/A* decides the actual road-level ROUTE for each leg between
     consecutive cities in that order, subject to preferences (tourist
     spots, safety) and optional hard constraints (max miles between fuel).
The model can either drive these stages one at a time (plan_city_order,
then plan_route_between_cities per leg) or call plan_full_trip once to
get both -- see tools/specs.py for the full tool descriptions that guide
which it picks.

Run it as:
    export NVIDIA_API_KEY=...
    python agent_harness.py "Plan a trip visiting Denver, Austin, and
        Seattle starting from Chicago, avoiding more than 300 miles
        between fuel stops."

Or with no argument for an interactive prompt.
"""

import json
import os
import sys

from openai import OpenAI

from tools.dispatch import dispatch_tool_call, parse_tool_call_arguments
from tools.specs import TOOL_SPECS

MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
MAX_TOOL_ITERATIONS = 8

SYSTEM_PROMPT = """You are a route-planning assistant. You have access to a \
fixed database of cities, distances, and local road networks (waypoints \
with fuel stations, tourist spots, and rest stops) via tools -- you do not \
know any of this yourself and must not guess it.

Route planning has two stages: (1) TSP decides which order to visit the \
named cities in, and (2) Dijkstra/A* decides the actual road-level route \
for each leg between consecutive cities, honoring soft preferences \
(tourist_weight, safety_weight) and any hard constraint the user states \
(max_miles_between_fuel). Use plan_full_trip for one-call end-to-end \
planning; use plan_city_order and plan_route_between_cities separately \
when you need to inspect or explain a single stage, or re-route one leg.

If you are unsure whether a city name is supported, call \
list_available_cities first. If the user asks what preferences or \
constraints are supported, call list_heuristics before guessing. If the \
user asks for a constraint that isn't supported by any tool (e.g. "avoid \
toll roads"), call log_unsupported_constraint and then tell them plainly \
it isn't supported yet -- never pretend it was applied. If the user asks \
to see, visualize, or get a map of a route, call visualize_trip and share \
the returned file path.

After a tool call returns, explain the result to the user in plain \
language -- the visit order, the route each leg takes, total distance, \
and whether any constraint was satisfied. Do not just dump raw JSON."""


def make_client() -> OpenAI:
    api_key = os.getenv("NVIDIA_API_KEY")
    if not api_key:
        raise SystemExit(
            "NVIDIA_API_KEY is not set. Run:\n"
            "  export NVIDIA_API_KEY=your_key_here\n"
            "before running this script."
        )
    return OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=api_key)


def run_agent(user_query: str, client: OpenAI, verbose: bool = True) -> str:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_query},
    ]

    for iteration in range(MAX_TOOL_ITERATIONS):
        completion = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOL_SPECS,
            tool_choice="auto",
            temperature=0.2,
        )
        message = completion.choices[0].message

        if not message.tool_calls:
            return message.content or ""

        # The assistant's tool-call request must be added to history verbatim
        # before the tool results, or the API will reject the next call.
        messages.append(message.model_dump(exclude_unset=True))

        for tool_call in message.tool_calls:
            name = tool_call.function.name
            try:
                arguments = parse_tool_call_arguments(tool_call.function.arguments)
                result = dispatch_tool_call(name, arguments)
            except ValueError as e:
                result = {"error": str(e)}

            if verbose:
                print(f"  [tool call] {name}({tool_call.function.arguments}) -> {json.dumps(result)}", file=sys.stderr)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": json.dumps(result),
                }
            )

    return (
        "I made too many tool calls without reaching an answer "
        f"(cap: {MAX_TOOL_ITERATIONS}). Something is likely looping."
    )


def main():
    client = make_client()

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        print(run_agent(query, client))
        return

    print("Route-planning agent. Ctrl-C or empty line to quit.")
    while True:
        try:
            query = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not query:
            break
        answer = run_agent(query, client)
        print(f"\nagent> {answer}")


if __name__ == "__main__":
    main()
