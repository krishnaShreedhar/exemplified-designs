"""
Stage 2 of the "trial -> promotion" lifecycle for new heuristics (Option
C). Full plan and rationale: docs/06-heuristic-lifecycle-experimental.md.

The three stages, and where each lives:
  1. CAPTURE   heuristics/gaps.py -- log_unsupported_constraint tool,
               wired into the live agent loop. Dumb, safe, always on.
  2. TRIAL     this file -- a developer (or a developer using an agent as
               a coding assistant) reads the gap log, writes a *candidate*
               heuristic function by hand, and uses trial_heuristic() here
               to see how it actually changes routes on the real road
               network -- offline, manual, one leg/query at a time.
  3. PROMOTE   if a trial looks good, the developer hand-edits
               heuristics/rules.json (a new tag rule, Option B) or adds a
               named function to heuristics/registry.py's CODE_HEURISTICS
               (Option A), same as any other code change -- reviewed,
               tested (tests/test_solvers.py), committed.

This file is NEVER imported by agent_harness.py or tools/dispatch.py --
there is no code path from a live user query to a candidate function
defined here running. That's intentional: the agent can request stage 1
(logging a gap) but stage 2 is a deliberate, offline, human-in-the-loop
step. Run this file directly: `python3 -m experimental.heuristic_trial_sandbox`

Trial technique: plan_leg() always calls the real
heuristics.registry.combined_edge_cost, which reads registry.CODE_HEURISTICS.
To see a candidate's real effect through the *actual* Dijkstra/A* code
(not a reimplementation that could quietly drift from it), trial_heuristic()
temporarily registers the candidate into CODE_HEURISTICS, calls plan_leg(),
and removes it in a finally block. This mutates shared module state for the
duration of one Python call in one manual script run -- never inside the
agent loop, never left in place, never concurrent with anything else.
"""

from heuristics import registry
from heuristics.gaps import GAPS_LOG_PATH
from solvers.pathfinding import plan_leg


def show_recent_gaps(limit: int = 10) -> None:
    """Print the most recent logged constraint gaps, if any -- the usual starting point for stage 2."""
    if not GAPS_LOG_PATH.exists():
        print(f"No gap log yet at {GAPS_LOG_PATH} -- nothing logged via log_unsupported_constraint so far.")
        return

    lines = GAPS_LOG_PATH.read_text().strip().splitlines()
    print(f"{len(lines)} logged gap(s), most recent {min(limit, len(lines))}:\n")
    for line in lines[-limit:]:
        print(" ", line)


def trial_heuristic(name: str, candidate_fn, from_city: str, to_city: str, **plan_leg_kwargs) -> dict:
    """
    Compare a leg's planned route with vs. without `candidate_fn` applied,
    using the real plan_leg() search both times.

    candidate_fn: same signature as entries in registry.CODE_HEURISTICS --
        (node_attrs: dict, weights: dict) -> float cost delta (can be
        negative, e.g. a discount; combined_edge_cost still floors total
        edge cost at MIN_EDGE_COST so this can't create a negative-cost edge).

    Returns {"baseline": <plan_leg result>, "with_candidate": <plan_leg result>, "route_changed": bool}.
    """
    baseline = plan_leg(from_city, to_city, **plan_leg_kwargs)

    if name in registry.CODE_HEURISTICS:
        raise ValueError(f"{name!r} already exists in CODE_HEURISTICS -- pick a distinct trial name")

    registry.CODE_HEURISTICS[name] = candidate_fn
    try:
        with_candidate = plan_leg(from_city, to_city, **plan_leg_kwargs)
    finally:
        del registry.CODE_HEURISTICS[name]

    return {
        "baseline": baseline,
        "with_candidate": with_candidate,
        "route_changed": baseline["route"] != with_candidate["route"],
    }


def _example_candidate_scenic_river(node_attrs: dict, weights: dict) -> float:
    """
    Example candidate: a hypothetical future 'scenic_river' tag, discounted
    like tourist_spot but scaled by a not-yet-real 'scenic_weight'. This is
    a stand-in for "a developer read a few gap-log entries mentioning river
    routes and wants to see what a real rule would do before adding one."
    Since no waypoint in the dummy data actually carries a 'scenic_river'
    tag yet, this example always returns 0 -- it's here to show the
    trial_heuristic() call shape, not a real discount. See
    docs/06-heuristic-lifecycle-experimental.md for a worked example with
    a tag that does exist.
    """
    if "scenic_river" not in node_attrs.get("tags", []):
        return 0.0
    return -20.0 * weights.get("scenic_weight", 1.0)


def _example_candidate_extra_tourist_boost(node_attrs: dict, weights: dict) -> float:
    """
    Example candidate that DOES have a visible effect on the existing dummy
    data: an extra discount for waypoints that are tourist_spot AND
    rest_stop simultaneously (a "worth stopping and staying safe" combo),
    on top of the two discounts each tag already gets independently.
    """
    tags = node_attrs.get("tags", [])
    if "tourist_spot" in tags and "rest_stop" in tags:
        return -15.0 * weights.get("tourist_weight", 1.0)
    return 0.0


def main():
    print("=== Stage 1: recent logged gaps ===")
    show_recent_gaps()

    print("\n=== Stage 2: trialing a candidate heuristic ===")
    print("Candidate: extra discount for waypoints that are both tourist_spot and rest_stop.\n")

    # New York <-> Los Angeles has several multi-tag waypoints, so it's a
    # good leg to see this candidate actually move the route.
    result = trial_heuristic(
        "trial_extra_tourist_boost",
        _example_candidate_extra_tourist_boost,
        "New York",
        "Los Angeles",
        algorithm="astar",
    )
    print("Baseline route:      ", result["baseline"]["route"])
    print("With candidate route:", result["with_candidate"]["route"])
    print("Route changed:", result["route_changed"])
    print(
        "Baseline cost:", result["baseline"]["total_weighted_cost"],
        "| With candidate cost:", result["with_candidate"]["total_weighted_cost"],
    )
    print(
        "\nIf this kind of change looks right across several trials, promote it: "
        "add a real function to heuristics/registry.py's CODE_HEURISTICS (Option A) "
        "or, if it's a flat per-tag number, a new entry in heuristics/rules.json (Option B)."
    )


if __name__ == "__main__":
    main()
