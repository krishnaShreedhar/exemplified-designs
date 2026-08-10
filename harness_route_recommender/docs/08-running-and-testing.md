# 08 — Running and Testing

## Running the agent

```bash
export NVIDIA_API_KEY=your_key_here
python3 agent_harness.py "Plan a trip visiting Denver, Austin, and Seattle \
  starting from Chicago, avoiding more than 300 miles between fuel stops."
```

Or with no arguments, for a REPL:

```bash
python3 agent_harness.py
```

`NVIDIA_MODEL` (env var) overrides the default model
(`nvidia/nemotron-3-ultra-550b-a55b`) without editing code — useful if a
different model handles `tools=` better; see the checklist below.

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

29 tests, no external framework required (stdlib `unittest` only, by
design — nothing to install). Covers `solvers/tsp.py`,
`data/road_network.py`, `heuristics/registry.py`, `solvers/pathfinding.py`,
`solvers/trip.py`, and `tools/dispatch.py` — all without touching the
NVIDIA API, on purpose (see "correctness check" below).

## Correctness check (done, without hitting the API)

**Test the tool function in isolation before trusting an LLM to call it
correctly.** If the tool itself is wrong, no amount of prompt tuning
fixes the final answer — this is worth doing for any harness, not just
this one. `tests/test_solvers.py` separates "is the algorithm correct"
from "does the LLM call it correctly," covering:

- TSP: round trips return to their start city with distance matching the
  sum of their own legs; a 2-city tour equals `2 × distance(a, b)`;
  unknown cities and too-few-cities both raise `TSPError`.
- Road network: every city pair has a generated leg; leg lookup and
  generation are order-independent and deterministic; every waypoint has
  fuel; the direct edge is never longer than the waypoint chain
  (triangle inequality — see `docs/03-data-model.md`).
- Heuristics: cost never drops below `MIN_EDGE_COST` even with every
  discount maxed out; a tagged node is cheaper than an untagged one at
  the same distance; a zero weight fully disables a category.
- Pathfinding: pure-distance search picks the direct edge; Dijkstra and
  A* agree on cost and route; a feasible fuel constraint is satisfied and
  an infeasible one raises; out-of-range parameters, same-city legs, and
  unknown algorithms all raise; every one of the 28 legs stays feasible
  at a 400-mile fuel limit.
- Tool dispatch: known tools return real results; unknown tools, missing
  required arguments, and underlying solver errors all come back as
  `{"error": ...}` dicts, never as uncaught exceptions; malformed JSON
  arguments raise `ValueError` from `parse_tool_call_arguments`.

## Live test transcript (confirmed working)

Query: *"Plan a trip visiting Denver, Austin, and Seattle starting from
Chicago. I want to see tourist spots along the way and never go more than
300 miles without refueling. Show me a map."*

Tool calls made by the model, in order:

1. `list_available_cities({})` — unprompted discovery before planning,
   the same behavior seen in this project's original single-stage
   version.
2. `plan_full_trip({cities: [...], max_miles_between_fuel: 300, ...})` →
   **error**: no route keeps every Chicago→Austin gap under 300 miles.
   This is the hard guardrail from `docs/05-heuristics-and-guardrails.md`
   genuinely rejecting an infeasible request, not silently ignoring it.
3. `plan_full_trip({..., max_miles_between_fuel: 400})` → succeeded. The
   model chose 400 itself (a reasonable next round number) without being
   told what to try.
4. `visualize_trip({..., max_miles_between_fuel: 400})` → returned an
   image path.

Final answer to the user: correctly reported the TSP visit order
(`Chicago → Austin → Denver → Seattle → Chicago`), a per-leg table with
road distance and tourist/fuel/rest waypoints, explicitly **disclosed**
that the 300-mile request was infeasible and it substituted 400 instead
(rather than silently complying or silently failing), and surfaced the
map's file path.

This is the harness pattern (`docs/01`) doing genuinely useful multi-step
work: discovery → a failed constrained plan → a self-corrected retry →
visualization → an honest natural-language summary — four tool calls
chained on each other's results, matching the multi-stage architecture
description in `docs/02-multi-stage-architecture.md` almost exactly.

An earlier, single-stage version of this project (TSP only, no waypoints
or constraints) was also confirmed live against two queries — a
straightforward multi-city round trip, and one with informally-spelled
city names (`Pheonix`, `Vegas`, `LA`) that the model self-corrected to
canonical names before calling the solver, without needing an error
round-trip. Both results matched their standalone unit-tested values for
the same inputs.

## What to check when live-testing a harness (general checklist)

Confirmed all-clear for `nvidia/nemotron-3-ultra-550b-a55b` on this
project. Keeping this checklist for the next harness or the next model,
since not every model handles `tools=` this cleanly:

1. **Does the model call the tool at all?** If it just answers in prose
   (possibly guessing distances), the model may not support/attend to
   `tools=` reliably. Try `tool_choice="required"` to force a call for
   testing, or check the provider's model catalog for which models
   support function calling.
2. **Are arguments well-formed?** `parse_tool_call_arguments` raises
   `ValueError` on malformed JSON from the model — surfaced as an
   `{"error": ...}` tool result rather than crashing. If this happens
   often, tighten the tool `description`/parameter docs
   (`tools/specs.py`).
3. **Does it stop looping when it has an answer?** Watch the verbose
   tool-call trace on stderr; if it calls the same tool repeatedly with
   the same arguments, that's a sign the final synthesis step isn't
   recognizing the result as sufficient (often a system-prompt clarity
   issue).
4. **Does it pick the right stage?** With this project's multi-stage tool
   set specifically, check whether the model reaches for `plan_full_trip`
   on simple "plan my trip" asks and the granular tools only for
   inspect/adjust-one-leg asks (`docs/02`) — a model defaulting to
   granular calls for everything usually means the tool descriptions need
   to be more directive about when to prefer the combined tool.
5. **`NVIDIA_MODEL` override**: if the default model doesn't support tool
   calling well, set `NVIDIA_MODEL=<other model>` rather than editing
   code.

## Cleaning up

`tmp/` (gap log, generated map PNGs) is gitignored and safe to delete at
any time — nothing in the codebase depends on its contents persisting
across runs; `data/road_network.py`'s deterministic seeding means it
regenerates identically either way.

## Extension ideas (not yet built)

- **Streaming responses**: `agent_harness.py` uses a non-streaming
  `chat.completions.create` call. Streaming would improve perceived
  latency for the final natural-language answer, but streamed tool calls
  arrive as incremental deltas that must be reassembled by index before
  parsing — more bookkeeping than the non-streaming loop here. Worth
  doing once the non-streaming loop is proven correct, which it now is.
- **Heuristic TSP for larger instances**: swap brute force for
  nearest-neighbor or 2-opt and compare solution quality vs. runtime as
  city count grows past ~10-12 (`docs/02-multi-stage-architecture.md`
  notes brute force's `(n-1)!` growth).
- **Manual ReAct-style parsing**: if a chosen model doesn't support native
  `tools=`, the same loop can be rebuilt by prompting the model to emit a
  structured action (e.g. a fenced JSON block) and parsing it yourself —
  useful for understanding what native tool calling is doing under the
  hood.
- **Multi-turn memory**: the current REPL starts a fresh `messages` list
  per query; a real assistant would carry conversation history across
  turns.
- **Tighter guardrails on TSP input size**: cap the `cities` list length
  before it hits `solve_tsp` — a malicious or confused prompt asking for
  15 cities would make brute force impractical (`n!` growth is
  punishing). Not yet enforced anywhere in this codebase.
- **Automating more of the Option C lifecycle** (`docs/06`): still
  requires the human review gate at promotion, but the trial stage's
  `show_recent_gaps()` could be extended to cluster/rank recurring gap
  descriptions rather than just listing them chronologically.
