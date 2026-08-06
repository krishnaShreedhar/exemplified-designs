"""
Minimal agentic harness: an NVIDIA-hosted LLM decides when to call the
TSP solver as a tool, we execute it, and the model turns the raw result
into a natural-language answer.

The "harness" is this loop:

    user message
        -> model (with tool specs attached)
        -> model either answers directly, or emits tool call(s)
        -> we execute the tool call(s) in Python
        -> tool result(s) fed back to the model as new messages
        -> repeat until the model responds with plain content (no more
           tool calls), or we hit a safety cap on iterations

Run it as:
    export NVIDIA_API_KEY=...
    python agent_harness.py "What's the fastest round trip visiting
        Denver, Austin, and Seattle starting from Chicago?"

Or with no argument for an interactive prompt.
"""

import json
import os
import sys

from openai import OpenAI

from tools import TOOL_SPECS, dispatch_tool_call, parse_tool_call_arguments

MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
MAX_TOOL_ITERATIONS = 6

SYSTEM_PROMPT = """You are a route-planning assistant. You have access to a \
fixed database of cities and the distances between them, via tools -- you \
do not know these distances yourself and must not guess them.

When the user asks for the best route to visit a set of cities (a full \
round trip that returns to the start), call the solve_tsp tool rather than \
reasoning about distances yourself. If you are unsure whether a city name \
is supported, call list_available_cities first.

After a tool call returns, explain the result to the user in plain \
language: the order of cities to visit and the total distance. Do not \
just dump raw JSON."""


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

    print("TSP route agent. Ctrl-C or empty line to quit.")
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
