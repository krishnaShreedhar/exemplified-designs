"""
Gap logging: stage 1 of the "trial -> promotion" lifecycle for handling
constraints the current heuristic registry doesn't cover (see
docs/06-heuristic-lifecycle-experimental.md for the full plan).

This is deliberately dumb: append a structured record to a JSONL file.
No code runs on the user's behalf, nothing is auto-applied. A future
session (a developer, or an agent explicitly tasked with the review step)
reads this log, looks for recurring patterns, and promotes real requests
into heuristics/rules.json (Option B) or heuristics/registry.py (Option A).
"""

import json
import time
from pathlib import Path

from heuristics.registry import CODE_HEURISTICS, TAG_RULES

GAPS_LOG_PATH = Path(__file__).parent.parent / "tmp" / "heuristic_gaps.jsonl"

_KNOWN_TERMS = set(TAG_RULES) | set(CODE_HEURISTICS) | {"tourist_weight", "safety_weight"}


def _closest_known_terms(description: str) -> list[str]:
    words = {w.strip(".,!?").lower() for w in description.split()}
    return sorted(t for t in _KNOWN_TERMS if any(part in words for part in t.split("_")))


def log_gap(description: str, example_request: str = "") -> dict:
    """
    Record a routing constraint that isn't currently supported. Returns a
    confirmation dict (not an error) -- this call always "succeeds" from
    the model's point of view, since refusing to log a gap just loses the
    signal that would otherwise help extend the system.
    """
    GAPS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "description": description,
        "example_request": example_request,
        "closest_known_terms": _closest_known_terms(description),
    }
    with GAPS_LOG_PATH.open("a") as f:
        f.write(json.dumps(record) + "\n")

    return {
        "logged": True,
        "message": (
            "This constraint isn't in the current heuristic registry. "
            "It's been logged for review -- if this keeps coming up, it's "
            "a candidate for a real heuristics/rules.json entry or a "
            "heuristics/registry.py function."
        ),
        "closest_known_terms": record["closest_known_terms"],
    }
