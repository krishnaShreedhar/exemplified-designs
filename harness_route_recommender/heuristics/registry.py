"""
Heuristic registry: Option A (code) + Option B (declarative config) combined
into one weighted edge-cost function used by solvers/pathfinding.py.

- TAG_RULES (Option B, heuristics/rules.json): flat "this tag is worth this
  many cost-miles" deltas. Anyone can add a new tag rule by editing the JSON
  file -- no Python change, no redeploy.
- CODE_HEURISTICS (Option A): named Python functions for anything that needs
  real logic beyond a flat per-tag number -- here, a continuous penalty based
  on a node's safety_rating rather than a single on/off tag.

Both are combined by combined_edge_cost() into a single non-negative cost
per edge, scaled by user-tunable weights. Keeping the result non-negative is
not a style choice: Dijkstra and A* both assume non-negative edge weights,
and a heuristic discount that pushes cost below zero would silently break
their optimality guarantees (a "cheaper to loop forever" edge). MIN_EDGE_COST
enforces the floor.
"""

import json
from pathlib import Path

MIN_EDGE_COST = 1.0

_RULES_PATH = Path(__file__).parent / "rules.json"
TAG_RULES: dict = json.loads(_RULES_PATH.read_text())

# Which tunable weight scales which tag's discount. Kept explicit (rather
# than "every tag gets its own weight") because that's what's exposed as
# flat tool parameters (tourist_weight, safety_weight) -- flat, named
# number parameters are far more reliable for an LLM to fill in correctly
# than an open-ended nested weights object.
_TAG_WEIGHT_KEY = {
    "tourist_spot": "tourist_weight",
    "rest_stop": "safety_weight",
    "fuel_station": "safety_weight",
}

DEFAULT_WEIGHTS = {
    "tourist_weight": 1.0,
    "safety_weight": 1.0,
}


def _safety_rating_penalty(node_attrs: dict, weights: dict) -> float:
    """Continuous penalty for low safety_rating (0-10 scale), scaled by safety_weight.

    Why this needs code, not a tag rule: safety_rating is a number, not a
    boolean tag -- a rules.json entry can say "rest_stop is worth -10" but
    can't say "penalty scales continuously with how unsafe the node is."
    """
    rating = node_attrs.get("safety_rating", 10)
    weight = weights.get("safety_weight", DEFAULT_WEIGHTS["safety_weight"])
    return (10 - rating) * weight * 3


CODE_HEURISTICS = {
    "safety_rating_penalty": _safety_rating_penalty,
}


def combined_edge_cost(base_miles: float, dest_node_attrs: dict, weights: dict | None = None) -> float:
    """
    Cost of traversing an edge that ends at dest_node_attrs, given base
    distance in miles and a weights dict (missing keys fall back to
    DEFAULT_WEIGHTS). Always >= MIN_EDGE_COST.
    """
    weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    cost = base_miles

    for tag in dest_node_attrs.get("tags", []):
        rule = TAG_RULES.get(tag)
        if not rule:
            continue
        weight_key = _TAG_WEIGHT_KEY.get(tag, "safety_weight")
        cost += rule["cost_delta_per_weight"] * weights.get(weight_key, 1.0)

    for heuristic in CODE_HEURISTICS.values():
        cost += heuristic(dest_node_attrs, weights)

    return max(cost, MIN_EDGE_COST)


def describe_heuristics() -> dict:
    """Everything a caller (model or human) needs to know about what's tunable."""
    return {
        "tag_rules": TAG_RULES,
        "code_heuristics": {
            name: (fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else ""
            for name, fn in CODE_HEURISTICS.items()
        },
        "default_weights": DEFAULT_WEIGHTS,
        "tunable_weights": list(DEFAULT_WEIGHTS.keys()),
        "note": (
            "tourist_weight and safety_weight scale both the tag-based "
            "discounts above and the safety_rating_penalty code heuristic. "
            "0 disables a category; higher values favor it more strongly."
        ),
    }
