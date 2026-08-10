# 01 — Harness Fundamentals

## What "harness" actually means here

It's easy to think a harness just means "run some code in the background
and hand the LLM the result." That's not quite it — the "background
execution" part is the least interesting piece.

A **harness** is the orchestration layer around an LLM that:

1. Tells the model what tools/actions it *can* take (a schema — names,
   argument types, descriptions — not code).
2. Lets the model **decide**, based on the user's message, whether and
   which tool to invoke, and with what arguments.
3. **Executes** that request in your real code (deterministic, testable,
   outside the model's control).
4. Feeds the **result** back to the model as new conversation context.
5. **Repeats** until the model has enough information to answer in plain
   language, with a safety cap so it can't loop forever.

The interesting engineering is steps 2–5 — the *loop* — not any one tool.
In this project the tools happen to be route-planning solvers, but the
loop is exactly the same shape if the tools were a database query, a web
search, or a Slack post. This is usually called **tool calling** or
**function calling**, and the loop-with-tool-results structure is
sometimes called **ReAct** (Reason + Act) when done via free-text parsing
instead of a structured API.

## The loop, stripped down

```python
messages = [system_prompt, user_message]

while True:
    response = client.chat.completions.create(
        model=MODEL, messages=messages, tools=TOOL_SPECS, tool_choice="auto"
    )
    message = response.choices[0].message

    if not message.tool_calls:
        return message.content   # model is done, plain-language answer

    messages.append(message)     # the tool-call request itself
    for call in message.tool_calls:
        result = dispatch_tool_call(call.function.name, parse(call.function.arguments))
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    # loop again — model now sees the tool result and responds
```

This is `run_agent()` in `agent_harness.py`, with error handling added.
Things worth noticing:

- **`tool_choice="auto"`** lets the model decide whether to call a tool at
  all — it might just answer directly if it already has enough context
  (e.g. from an earlier tool result in the same conversation).
- The assistant's **tool-call request message must be appended to history
  before the tool result**, exactly as the API returned it — the API will
  reject the next call otherwise, because tool results reference a
  `tool_call_id` that the model itself emitted.
- **`MAX_TOOL_ITERATIONS`** (currently 8) caps the loop. Without it, a
  model that keeps calling tools without ever producing a final answer
  would loop forever — a real failure mode worth defending against, not a
  hypothetical. It was raised from the original 6 when this project grew
  a second solving stage (§02) plus visualization, since a single query
  can now legitimately need `list_available_cities` → `plan_full_trip` →
  `visualize_trip`, i.e. 3 tool calls before the final answer — 6 no
  longer had much headroom.
- `agent_harness.py` prints each tool call and its result to `stderr`
  (`verbose=True`) — deliberately visible, so you can *see* the harness
  making decisions rather than treating it as a black box. This is the
  single most useful debugging habit for agent work: always log what the
  model chose to call and with what arguments, even in "production."

## The seam: `tools/specs.py` and `tools/dispatch.py`

These two files are where "harness" becomes concrete, and they must stay
in sync:

- **`tools/specs.py`** (`TOOL_SPECS`): JSON-schema descriptions of every
  tool, sent to the model as the `tools=` parameter. The model **never
  sees Python** — only these schemas plus their natural-language
  `description` fields, which is *how* it decides when to call what.
  Writing a good `description` is closer to prompt engineering than API
  design: vague descriptions lead to the model either never calling the
  tool, calling it at the wrong time, or filling in arguments incorrectly.
  See `docs/02-multi-stage-architecture.md` for how this project's seven
  tool descriptions actively steer the model between the granular and
  convenience paths.
- **`tools/dispatch.py`** (`dispatch_tool_call`): takes the tool name and
  parsed arguments the model produced, calls the matching real Python
  function, and returns a JSON-serializable dict — or `{"error": ...}` on
  failure. This is fed back to the model as a normal tool result, so it
  can *react* (retry with a corrected city name, tell the user a
  constraint is infeasible, etc.) instead of the whole exchange crashing.
  Every solver error in this codebase (`TSPError`, `PathfindingError`,
  `UnknownLegError`) is a `ValueError` subclass specifically so
  `dispatch_tool_call` can catch all of them with one `except` clause.

## Why route planning specifically

TSP and shortest-path are good vehicles for learning the harness pattern
because they're easy to verify independently of the LLM (see
`docs/08-running-and-testing.md` — "test the tool in isolation before
trusting an LLM to call it correctly"), have a natural notion of hard vs.
soft constraints once you add real-world detail (fuel range vs. scenery
preference — see `docs/05-heuristics-and-guardrails.md`), and produce
results that are easy to sanity-check visually (`docs/07-visualization.md`).
