# Building Agentic AI Harnesses: TSP Route Agent

A practical, from-scratch walkthrough of building an "agent harness" —
the plumbing that lets an LLM decide when to call your code, and turns
the result into a useful answer. This first exercise uses the Traveling
Salesman Problem (TSP) as the task, and NVIDIA's OpenAI-compatible API
(free tier) as the LLM. Later harnesses in this series will build on the
same core loop.

## 1. What "harness" actually means here

Before writing code, it's worth being precise about the term, because
it's easy to think a harness just means "run some code in the
background and hand the LLM the result." That's not quite it.

A **harness** is the orchestration layer around an LLM that:

1. Tells the model what tools/actions it *can* take (a schema — names,
   argument types, descriptions — not code).
2. Lets the model **decide**, based on the user's message, whether and
   which tool to invoke, and with what arguments.
3. **Executes** that request in your real code (deterministic, testable,
   outside the model's control).
4. Feeds the **result** back to the model as new conversation context.
5. **Repeats** until the model has enough information to answer in
   plain language, with a safety cap so it can't loop forever.

The interesting engineering is steps 2–5 — the *loop* — not the tool
itself. In this project the "tool" is a TSP solver, but it could just as
easily be a database query, a web search, or a Slack post. The harness
code barely needs to change.

This pattern is usually called **tool calling** or **function calling**,
and the loop-with-tool-results structure is sometimes called **ReAct**
(Reason + Act) when done via free-text parsing instead of a structured
API.

## 2. Problem framing: TSP, not shortest-path

Two different problems get called "find a route between cities," and
they're solved differently:

| | Shortest path | TSP (this project) |
|---|---|---|
| Question | Best way from A to B? | Best way to visit A, B, C, ... and return to start? |
| Algorithm | Dijkstra / A* | Search over permutations (or heuristics) |
| Constraint | Visit intermediate cities freely | Visit **every** named city **exactly once** |

We built the TSP version: the user names a set of cities, the agent
finds the shortest round trip that visits each one once and returns to
the starting city.

**TSP is NP-hard.** There's no known algorithm that solves it exactly in
polynomial time — the only way to *guarantee* the optimal answer is
(effectively) to check every possible ordering. For `n` cities-to-visit,
that's `(n-1)!` distinct round trips (fixing the start city removes one
degree of freedom). This project uses exact brute force because our
dummy dataset is small (8 cities → at most 5040 permutations for a
7-city trip), and getting the *guaranteed optimal* answer makes the
tutorial's results easy to sanity-check. Real-world TSP (hundreds or
thousands of stops — e.g. delivery routing) uses heuristics
(nearest-neighbor, 2-opt, genetic algorithms, or solvers like OR-Tools)
that trade a small amount of optimality for tractable runtime. Worth
trying as an extension — see §7.

## 3. Files in this project

```
harness_route_recommender/
├── city_data.py          dummy graph: 8 cities, full pairwise distances
├── tsp_solver.py         solve_tsp(): brute-force exact solver
├── tools.py              tool schemas (what the LLM sees) + dispatcher
├── agent_harness.py      the agent loop + CLI entrypoint
├── starter_nvidia_api_script.py   (pre-existing) minimal NVIDIA API call, no tools
└── tmp/                  scratch space, safe to delete
```

### city_data.py — the dummy data

TSP needs a **complete graph**: a known distance between *every* pair of
cities, because any subset of them might get requested as a tour. We
hardcoded 8 US cities and a symmetric distance table (approximate real
air-mile distances, for flavor — not survey-accurate; it's dummy data).
`DISTANCES` is built once at import time into a nested dict:
`DISTANCES["Chicago"]["Denver"] == 920`.

### tsp_solver.py — the actual algorithm

`solve_tsp(cities, start_city=None)`:

1. De-duplicates the requested cities, validates they're all known.
2. Fixes the tour to start/end at `start_city` (defaults to the first
   city given).
3. Uses `itertools.permutations` over the *remaining* cities, computes
   total round-trip distance for each ordering, and keeps the best.
4. Returns the route, total distance, and a leg-by-leg breakdown.

Errors (unknown city, too few cities) raise `TSPError` rather than
crashing — deliberately, because the caller (the tool dispatcher) needs
to turn failures into a message the LLM can react to, not a stack trace.

### tools.py — the seam between LLM and code

This is the file that makes the harness pattern concrete. It has two
parallel things that must stay in sync:

- **`TOOL_SPECS`**: JSON-schema descriptions of each tool — `solve_tsp`
  and `list_available_cities` — sent to the model as the `tools=`
  parameter. The model never sees Python; it only sees these schemas
  plus their natural-language `description` fields, which is *how* it
  decides when to call what. Writing a good `description` is closer to
  prompt engineering than API design — vague descriptions lead to the
  model either never calling the tool or calling it inappropriately.
- **`dispatch_tool_call(name, arguments)`**: takes the tool name and
  parsed arguments the model produced, calls the matching real Python
  function, and returns a JSON-serializable result — or `{"error": ...}`
  on failure, which gets handed back to the model as a normal tool
  result so it can recover (e.g., retry with a corrected city name)
  instead of the whole exchange crashing.

`list_available_cities` exists so the model has a way to check/correct
city names instead of guessing — a second, deliberately simple tool to
show that a harness usually manages *several* tools, and the model
picks among them based on the query, not just "call the one tool."

### agent_harness.py — the loop itself

The core loop, stripped of error handling, is:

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

Things worth noticing:

- **`tool_choice="auto"`** lets the model decide whether to call a tool
  at all — it might just answer directly (e.g. "what cities do you
  support?" could be answered from `list_available_cities`'s result, or
  the model might already know from the system prompt / prior turns).
- The assistant's **tool-call request message must be appended to
  history before the tool result**, exactly as the API returned it — the
  API will reject the next call otherwise, because tool results need to
  reference a tool_call_id that the model itself emitted.
- There's a **`MAX_TOOL_ITERATIONS`** cap (6). Without it, a
  model that keeps calling tools without ever producing a final answer
  would loop forever — a real failure mode worth defending against, not
  a hypothetical.
- `agent_harness.py` prints each tool call and its result to `stderr`
  (`verbose=True`) — deliberately visible, so you can *see* the harness
  making decisions rather than treating it as a black box. This is the
  single most useful debugging habit for agent work: always log what
  the model chose to call and with what arguments, even in "production."

## 4. Running it

```bash
export NVIDIA_API_KEY=your_key_here
python agent_harness.py "What's the fastest round trip visiting Denver, Austin, and Seattle starting from Chicago?"
```

Or with no arguments, for a REPL:

```bash
python agent_harness.py
```

**Confirmed working live** against `nvidia/nemotron-3-ultra-550b-a55b`.
Two runs worth noting:

1. `"What's the fastest round trip visiting Denver, Austin, and Seattle
   starting from Chicago?"` — the model called `list_available_cities`
   unprompted before calling `solve_tsp`, then correctly folded the
   start city into the visit list. Result: `Chicago → Austin → Denver →
   Seattle → Chicago`, 4,501 miles — matches the value from the
   standalone unit test for the same input.
2. `"Plan a trip visiting Denver, Pheonix, and Vegas, starting in LA."`
   — informal/misspelled names (`Pheonix`, `Vegas`, `LA`). The model
   self-corrected all three to canonical names (`Phoenix`, `Las Vegas`,
   `Los Angeles`) before calling `solve_tsp`, without needing an error
   round-trip. Result: 1,807 miles — also matches the unit-tested value
   for this city set.

So: this model does support native tool calling reliably, chooses
tools sensibly (discovery before solving), and does light normalization
of user input before invoking a tool — none of which was explicitly
prompted for beyond the system prompt's general instructions.

## 5. Correctness check (done, without hitting the API)

The solver and tool dispatcher were unit-tested directly in Python
(no LLM involved) to separate "is the algorithm correct" from "does the
LLM call it correctly":

- A 4-city tour with a fixed start returns to the start city and its
  total distance matches the sum of its own leg distances.
- A 2-city tour equals `2 × distance(a, b)` (there's only one possible
  route).
- An unknown city name comes back as `{"error": ...}` from
  `dispatch_tool_call`, not an exception.
- Fewer than 2 distinct cities raises `TSPError`.
- `list_available_cities` returns the full city list.

This is worth doing for any harness: **test the tool function in
isolation before trusting an LLM to call it correctly.** If the tool
itself is wrong, no amount of prompt tuning fixes the final answer.

## 6. What to check when live-testing a harness (general checklist)

Confirmed all-clear for `nvidia/nemotron-3-ultra-550b-a55b` on this
project (§4). Keeping this checklist for the next harness / next model,
since not every model handles `tools=` this cleanly:

1. **Does the model call the tool at all?** If it just answers in prose
   (possibly guessing distances), the model may not support/attend to
   `tools=` reliably. Try `tool_choice="required"` to force a call for
   testing, or check NVIDIA's model catalog docs for which models
   support function calling.
2. **Are arguments well-formed?** `parse_tool_call_arguments` will raise
   `ValueError` on malformed JSON from the model — logged as an
   `{"error": ...}` tool result rather than crashing. If this happens
   often, tighten the tool `description`/parameter docs.
3. **Does it stop looping when it has an answer?** Watch the verbose
   tool-call trace on stderr; if it calls `solve_tsp` repeatedly with
   the same arguments, that's a sign the final synthesis step isn't
   recognizing the result as sufficient (often a system-prompt clarity
   issue).
4. **NVIDIA_MODEL override**: if `nvidia/nemotron-3-ultra-550b-a55b`
   doesn't support tool calling well, set `NVIDIA_MODEL=<other model>`
   (read from env in `agent_harness.py`) rather than editing code.

## 7. Extensions to try next (not yet built)

- **Streaming + tool calls**: the starter script streams tokens, but
  streamed tool calls arrive as incremental deltas that must be
  reassembled by index before parsing — more bookkeeping than the
  non-streaming version here. Worth doing once the non-streaming loop
  is proven correct.
- **Heuristic solver for larger instances**: swap brute force for
  nearest-neighbor or 2-opt and compare solution quality vs. runtime as
  city count grows past ~10.
  - **Manual ReAct-style parsing**: if a chosen model doesn't support native
  `tools=`, the same loop can be rebuilt by prompting the model to emit
  a structured action (e.g., a fenced JSON block) and parsing it
  yourself — useful to understand what native tool calling is doing
  under the hood.
- **Multi-turn memory**: the current REPL starts a fresh `messages` list
  per query; a real assistant would carry conversation history across
  turns.
- **Guardrails**: cap `cities` list length before it hits the solver (a
  malicious or confused prompt asking for 15 cities would make brute
  force impractical) — `n! ` growth is punishing.
