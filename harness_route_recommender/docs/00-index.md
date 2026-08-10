# Building Agentic AI Harnesses: Route-Planning Agent

A practical, from-scratch walkthrough of building an "agent harness" —
the plumbing that lets an LLM decide when to call your code, and turns
the result into a useful answer — using route planning as the task and
NVIDIA's OpenAI-compatible API (free tier) as the LLM.

This started as a single-stage exercise (TSP only) and grew into a
two-stage one (TSP for visit order + Dijkstra/A* for road-level routing,
with tunable preferences and hard constraints) as the scenario got more
realistic. The docs below are split by topic so each can go deep without
one file trying to cover everything.

## Reading order

1. **[01 — Harness Fundamentals](01-harness-fundamentals.md)** — what
   "harness" actually means, the tool-calling loop, and why this pattern
   generalizes past route planning.
2. **[02 — Multi-Stage Architecture](02-multi-stage-architecture.md)** —
   TSP vs. shortest-path, why routing is two stages not one, how the
   model decides which tools to call, and the granular-vs-convenience
   tool tradeoff.
3. **[03 — Data Model](03-data-model.md)** — the dummy cities/distances
   and the generated per-leg road network (waypoints, tags, determinism).
4. **[04 — Pathfinding Algorithms](04-pathfinding-algorithms.md)** — the
   hand-written Dijkstra and A*, why A*'s heuristic needed a conservative
   scale-down, and the state-augmented search behind the hard fuel
   constraint.
5. **[05 — Heuristics and Guardrails](05-heuristics-and-guardrails.md)**
   — preferences vs. requirements as two different mechanisms, the
   combined code+config heuristic registry, and "guardrails without
   restricting the user."
6. **[06 — Heuristic Lifecycle (Experimental)](06-heuristic-lifecycle-experimental.md)**
   — the trial → promotion plan for letting users effectively propose new
   heuristics over time, without ever running model-authored code live.
7. **[07 — Visualization](07-visualization.md)** — the coordinates-based
   trip map, and why it draws from the same geometry the solvers use.
8. **[08 — Running and Testing](08-running-and-testing.md)** — how to run
   the harness and its test suite, live-test results, and a checklist for
   testing a harness against a new model.

## Project layout

```
harness_route_recommender/
├── agent_harness.py         the agent loop + CLI entrypoint
├── data/
│   ├── cities.py             8 cities, distances, planar coordinates
│   └── road_network.py       generated per-leg waypoint graphs
├── solvers/
│   ├── tsp.py                 exact brute-force TSP (visit order)
│   ├── pathfinding.py         Dijkstra/A* (per-leg road routing)
│   └── trip.py                 combines the two into one call
├── heuristics/
│   ├── rules.json              declarative tag-based cost rules
│   ├── registry.py             code + config heuristics, combined
│   └── gaps.py                  logs unsupported constraint requests
├── tools/
│   ├── specs.py                 JSON-schema tool definitions (what the model sees)
│   └── dispatch.py               tool name -> real function, with error handling
├── viz/
│   └── visualize.py              coordinates-based trip map (PNG)
├── experimental/
│   └── heuristic_trial_sandbox.py  offline-only heuristic trial tool
├── tests/
│   └── test_solvers.py           no-LLM correctness tests
├── docs/                          this directory
└── tmp/                           scratch space (gitignored), safe to delete
```
