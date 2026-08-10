# 05 — Heuristics and Guardrails

## Two mechanisms, not one, and why conflating them is a mistake

It's tempting to implement every kind of "user wants X" as the same kind
of thing — a cost adjustment. This project deliberately keeps two
mechanisms separate, because they answer different questions:

- **Preferences** ("I'd like to pass tourist spots", "prefer safer
  stops") answer *"which of the feasible routes is best?"* — implemented
  as weighted terms in edge cost, via `heuristics/registry.py`'s
  `combined_edge_cost`. A preference can be outweighed by distance; it
  can never make a route impossible.
- **Guardrails** ("never go more than 300 miles without fuel") answer
  *"which routes are even allowed?"* — implemented structurally, via
  state-augmented search in `solvers/pathfinding.py`
  (`docs/04-pathfinding-algorithms.md`). A guardrail excludes routes
  entirely; it cannot be "outweighed."

Implementing a guardrail as a large cost penalty is a common but real
mistake: it doesn't stop the *algorithm* from choosing an infeasible
route if every alternative is somehow costlier — it just makes the
infeasible route look bad, which isn't the same as making it unavailable.
For something safety-critical-flavored like fuel range, "unavailable" is
the actual requirement.

## "How do you add good guardrails without restricting the user?"

Two specific choices in this codebase answer this directly:

1. **Guardrails are opt-in, not default-on.** `max_miles_between_fuel` is
   `None` by default in `plan_leg`/`plan_full_trip` — unconstrained
   search runs unless the caller (the model, on the user's behalf)
   explicitly asks for a limit. A guardrail nobody asked for is just a
   restriction, not a guardrail.
2. **Infeasibility is reported, not silently worked around.**
   `_constrained_search` raises `PathfindingError` with a specific,
   actionable message ("No route ... keeps every gap under N miles ...
   Try raising max_miles_between_fuel") rather than either (a) silently
   returning the closest-but-violating route, or (b) refusing the whole
   query. The live-test transcript in `docs/08-running-and-testing.md`
   shows this working as intended: asked for a genuinely-infeasible
   300-mile limit, the model got the error, retried at 400 (the next
   round number that worked), and *told the user* it had relaxed the
   constraint rather than pretending 300 was honored. That's the harness
   pattern from `docs/01` doing real work — the guardrail's failure mode
   is legible to the model, so the model can recover in a way that's
   honest with the user, instead of the constraint just vanishing.

A restriction that can't be seen or explained (a route that quietly
violates the stated limit) is worse than no guardrail at all, since it
actively misleads. A guardrail that's visible, explained, and adjustable
on request is a guardrail; anything less transparent is just a bug
wearing a guardrail's name.

## The heuristic registry: combining two design styles on purpose

Preferences needed to support two different authoring styles, and this
project uses **both**, combined, rather than picking one:

- **Option B — declarative config** (`heuristics/rules.json`): flat "this
  tag is worth this many cost-miles" entries.
  ```json
  {
    "tourist_spot": {"cost_delta_per_weight": -30, "description": "..."},
    "rest_stop": {"cost_delta_per_weight": -10, "description": "..."},
    "fuel_station": {"cost_delta_per_weight": -5, "description": "..."}
  }
  ```
  Anyone can add a new tag rule by editing this JSON file — no Python
  change, no redeploy. Good for anything that's a flat "presence of tag →
  fixed discount," which covers most simple preferences.
- **Option A — code** (`heuristics/registry.py`'s `CODE_HEURISTICS`):
  named Python functions, for anything that needs real logic beyond a
  single number. The one example here, `_safety_rating_penalty`, applies
  a *continuous* penalty scaled by how far below 10 a node's
  `safety_rating` is — `rules.json` can express "rest_stop is worth -10"
  but can't express "penalty scales continuously with how unsafe the spot
  is," since that needs a numeric field, not a boolean tag.

Both are combined in one function, `combined_edge_cost(base_miles,
dest_node_attrs, weights)`:

```python
cost = base_miles
for tag in dest_node_attrs["tags"]:
    cost += TAG_RULES[tag]["cost_delta_per_weight"] * weights[weight_key_for(tag)]
for heuristic in CODE_HEURISTICS.values():
    cost += heuristic(dest_node_attrs, weights)
return max(cost, MIN_EDGE_COST)
```

**Why combine rather than pick one:** rules.json entries are easy to add
and audit but limited to "tag present → fixed discount"; code heuristics
can express anything but require a code change and code review for every
addition. Most preferences in practice are the simple kind (rules.json);
a few need real logic (code). Supporting both, in one registry a caller
never has to distinguish between, means the *type of change needed*
tracks the *complexity of the actual preference* — not an artificial
constraint of the system.

## `tourist_weight` / `safety_weight`: why two flat knobs, not per-tag weights

Every tag rule is scaled by one of two named weights
(`_TAG_WEIGHT_KEY`: `tourist_spot → tourist_weight`, `rest_stop` and
`fuel_station → safety_weight`), rather than giving every tag its own
independent weight. This is a tool-design choice, not an algorithm
limitation: `tools/specs.py`'s tool parameters expose `tourist_weight`
and `safety_weight` as **flat, named number parameters**, because flat
named parameters are far more reliable for an LLM to fill in correctly
than an open-ended nested `{"tag": weight, ...}` object would be — fewer
degrees of freedom for the model to get wrong, and the parameter names
double as documentation of what's actually tunable (see
`heuristics.registry.describe_heuristics()`, which the `list_heuristics`
tool exposes directly to the model).

## The `MIN_EDGE_COST` invariant

`combined_edge_cost` always returns at least `MIN_EDGE_COST = 1.0`. This
is not a style choice — Dijkstra and A* both assume **non-negative edge
weights**; without that assumption, their optimality guarantees don't
hold, and a large enough discount could in principle create a "cheaper to
loop forever" edge that breaks termination. Every tag discount and code
heuristic in this registry is a *discount* (negative delta) layered on
top of real distance, so the floor only ever bites when discounts nearly
or fully cancel distance — but it must always be enforced, unconditionally,
regardless of how generous a future heuristic's discount is.

## Can the user help upgrade the system by triggering new heuristics?

Indirectly, yes — but not by executing anything at runtime. See
`docs/06-heuristic-lifecycle-experimental.md` for the full plan: user
requests for unsupported constraints are captured (`log_unsupported_constraint`
tool → `heuristics/gaps.py`), reviewed offline, trialed by a developer
(`experimental/heuristic_trial_sandbox.py`), and — if they hold up —
promoted into exactly the two mechanisms described above (a new
`rules.json` entry, or a new `CODE_HEURISTICS` function). The user's
request can genuinely shape what the system supports over time; it just
never runs as live code in the same request that captured it.
