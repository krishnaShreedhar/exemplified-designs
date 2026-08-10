# 06 — Heuristic Lifecycle (Experimental / "Option C")

`docs/05-heuristics-and-guardrails.md` covers the two ways a preference
is actually implemented today: Option A (code, `CODE_HEURISTICS`) and
Option B (declarative config, `rules.json`). This doc covers a third,
different kind of thing: **what happens when a user asks for a
preference that isn't supported by either, yet** — "avoid toll roads,"
"prefer scenic byways," "only stop at chain restaurants." Call this
**Option C**.

## Why Option C is a lifecycle plan, not a feature

The tempting version of Option C is: let the model write a new heuristic
function on the fly and run it. This project deliberately does **not**
do that, for reasons worth stating plainly rather than assuming:

- **Trust.** A cost function that runs inside Dijkstra/A* has real power
  — it directly decides which routes are found. Letting model-generated
  code run in that position, unreviewed, in the same request that
  produced it, means a single bad or adversarial completion can silently
  corrupt every route the search returns, with no human ever having
  looked at the code that did it.
- **The `MIN_EDGE_COST` invariant** (`docs/05`) has to hold for *every*
  heuristic, always, or Dijkstra/A*'s optimality and termination
  guarantees break. That's easy to enforce by review for a small,
  hand-written registry; it is not something you can safely delegate to
  arbitrary generated code without re-deriving the same guarantees for
  code you didn't write and can't fully audit before it runs.
- **Reproducibility.** `docs/03-data-model.md` leans hard on deterministic
  generation so results are stable and testable. A heuristic that changes
  per-request based on model output (even the *same* request, since LLM
  output isn't guaranteed deterministic) undermines that same property
  for the routing logic, not just the data.

So instead: Option C is a **three-stage, mostly-offline lifecycle**,
where the "trial" stage is real and runnable, but only ever run
**manually, by a developer, outside the live agent loop.**

## Stage 1 — Capture (live, in the agent loop)

**Tool**: `log_unsupported_constraint` → `heuristics/gaps.py`'s
`log_gap()`.

When the model encounters a request it has no tool/parameter for, it
calls this instead of guessing or silently ignoring the ask. `log_gap()`
is deliberately dumb: it appends one JSON record to
`tmp/heuristic_gaps.jsonl` —

```json
{
  "timestamp": "2026-08-09T23:19:39",
  "description": "avoid toll roads",
  "example_request": "no tolls please",
  "closest_known_terms": []
}
```

— and returns a confirmation the model can relay honestly to the user
("that's not supported yet, but I've noted it"). `closest_known_terms`
does a trivial substring match against existing tag/weight names, purely
so a developer skimming the log later has a quick signal for "is this
close to something that already exists, or genuinely new." **No code
runs on the user's behalf here.** This call always "succeeds" from the
model's point of view — refusing to log a gap just loses the signal that
would otherwise help extend the system, and logging carries no risk since
it only ever writes a plain data record.

## Stage 2 — Trial (offline, manual, developer-only)

**File**: `experimental/heuristic_trial_sandbox.py`. Never imported by
`agent_harness.py` or `tools/dispatch.py` — there is no code path from a
live user query to anything in this file running. Run it directly:
`python3 -m experimental.heuristic_trial_sandbox`.

The workflow this file supports:

1. A developer (possibly using an AI coding assistant, but as a *tool*
   they direct — not as the live agent responding to end users) reads
   recent entries from `heuristic_gaps.jsonl` via `show_recent_gaps()`.
2. They hand-write a **candidate heuristic function**, matching
   `CODE_HEURISTICS`'s exact signature: `(node_attrs: dict, weights:
   dict) -> float`.
3. They call `trial_heuristic(name, candidate_fn, from_city, to_city,
   **plan_leg_kwargs)`, which runs the **real** `plan_leg()` search twice
   — once without the candidate (baseline), once with it — and returns
   both results plus whether the route changed.

**How the trial actually exercises the real algorithm**, not a
reimplementation: `trial_heuristic` temporarily inserts the candidate
into the live `heuristics.registry.CODE_HEURISTICS` dict, calls
`plan_leg()` (the same function the production tools call), and removes
the candidate in a `finally` block:

```python
registry.CODE_HEURISTICS[name] = candidate_fn
try:
    with_candidate = plan_leg(from_city, to_city, **plan_leg_kwargs)
finally:
    del registry.CODE_HEURISTICS[name]
```

This mutates shared module state, which is normally worth being careful
about — but it's scoped tightly and deliberately: one in-process
dictionary key, for the duration of one Python call, in one manually-run
script, never inside the agent loop, never left in place afterward (see
`tests/test_solvers.py` — no test depends on `CODE_HEURISTICS`'s exact
contents after another test ran, and a dedicated check confirms
`trial_heuristic` leaves `CODE_HEURISTICS` exactly as it found it). Doing
it this way — reusing the real search rather than approximating it —
means what a developer sees in the trial is *exactly* what production
code would do if the candidate were promoted, not a guess.

A developer would typically run several trials — different city pairs,
different weight values — before forming an opinion on whether a
candidate behaves sensibly (does it actually change routes the way it
should? does it interact oddly with existing tags? does it ever push cost
in a surprising direction?).

## Stage 3 — Promotion (manual, reviewed, tested)

If a trialed candidate looks right, promoting it is an ordinary code
change, using whichever of Option A/B fits:

- **Flat per-tag number** → add an entry to `heuristics/rules.json`. No
  Python change needed.
- **Real logic** (continuous, conditional, multi-tag interaction) → add a
  named function to `heuristics/registry.py`'s `CODE_HEURISTICS` dict,
  following the existing `_safety_rating_penalty` pattern.

Either way, this goes through the same process as any other code change
in this project: hand-reviewed, covered by `tests/test_solvers.py` (add a
test asserting the new rule's effect, the way
`TestHeuristicsRegistry.test_tagged_node_is_cheaper_than_untagged_at_same_distance`
does for the existing tags), and committed normally. Nothing about
promotion is automated — that's the point. Stage 2 de-risks the decision
by showing real behavior first; stage 3 is still a human choosing to
make it permanent.

## Why this shape, not a more automated one

A more ambitious version of Option C might auto-generate candidate
functions from the gap log's `description` text (using an LLM), or
auto-promote a candidate after N trials look good, or even let the
*live* agent apply a trialed-but-unpromoted heuristic for one request on
request. All of these were considered and rejected for this project,
for the same underlying reason: every one of them moves the human review
gate later (or removes it), and the review gate is precisely what makes
it safe to let cost functions — which directly control what routes get
found — evolve at all. The lifecycle here optimizes for "the system can
visibly grow to support what users actually keep asking for" while
keeping "something can silently start choosing bad or unsafe routes"
off the table entirely. If the gap log shows the same request recurring
often enough to be worth the review cost, that's a signal for a
developer to act on — not a threshold that should trigger anything
automatically.
