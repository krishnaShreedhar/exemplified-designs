"""
Local, no-LLM correctness tests: is the algorithm right, independent of
whether a model calls it correctly. See docs/07-running-and-testing.md.

No external test framework -- stdlib unittest only, so `python3 -m
unittest discover -s tests` (run from the project root) just works with
nothing to install.
"""

import itertools
import unittest

from data.cities import CITIES, DISTANCES
from data.road_network import LEGS, get_leg
from heuristics.registry import DEFAULT_WEIGHTS, MIN_EDGE_COST, combined_edge_cost, describe_heuristics
from solvers.pathfinding import PathfindingError, plan_leg
from solvers.trip import plan_full_trip
from solvers.tsp import TSPError, solve_tsp
from tools.dispatch import dispatch_tool_call, parse_tool_call_arguments


class TestTSPSolver(unittest.TestCase):
    def test_round_trip_returns_to_start(self):
        result = solve_tsp(["Chicago", "Denver", "Austin", "Seattle"], start_city="Chicago")
        self.assertEqual(result["route"][0], "Chicago")
        self.assertEqual(result["route"][-1], "Chicago")
        self.assertEqual(result["total_distance_miles"], sum(leg["miles"] for leg in result["legs"]))

    def test_two_city_tour_is_double_the_distance(self):
        result = solve_tsp(["Denver", "Austin"])
        self.assertEqual(result["total_distance_miles"], 2 * DISTANCES["Denver"]["Austin"])

    def test_unknown_city_raises(self):
        with self.assertRaises(TSPError):
            solve_tsp(["Denver", "Nowhere"])

    def test_too_few_cities_raises(self):
        with self.assertRaises(TSPError):
            solve_tsp(["Denver"])

    def test_duplicate_cities_are_deduped(self):
        result = solve_tsp(["Denver", "Austin", "Denver"])
        self.assertEqual(sorted(set(result["route"])), sorted({"Denver", "Austin"}))


class TestRoadNetwork(unittest.TestCase):
    def test_every_city_pair_has_a_leg(self):
        expected = len(list(itertools.combinations(CITIES, 2)))
        self.assertEqual(len(LEGS), expected)

    def test_leg_lookup_is_order_independent(self):
        self.assertEqual(get_leg("Denver", "Austin"), get_leg("Austin", "Denver"))

    def test_leg_generation_is_deterministic(self):
        self.assertEqual(get_leg("New York", "Los Angeles"), get_leg("New York", "Los Angeles"))

    def test_every_waypoint_has_fuel(self):
        # Generation-time guarantee that makes fuel-range guardrails satisfiable
        # (see data/road_network.py _assign_tags docstring).
        for a, b in itertools.combinations(CITIES, 2):
            leg = get_leg(a, b)
            for node_id, attrs in leg["nodes"].items():
                if attrs["kind"] == "waypoint":
                    self.assertTrue(attrs["has_fuel"], f"{node_id} on leg {a}<->{b} lacks fuel")

    def test_direct_edge_is_never_longer_than_the_waypoint_chain(self):
        # Triangle inequality: "no detour" must always be the shortest option
        # within a leg, since both are derived from the same coordinates.
        for a, b in itertools.combinations(CITIES, 2):
            leg = get_leg(a, b)
            direct = next(m for u, v, m, kind in leg["edges"] if kind == "direct")
            chain_total = sum(m for u, v, m, kind in leg["edges"] if kind == "service_road")
            self.assertLessEqual(direct, chain_total)


class TestHeuristicsRegistry(unittest.TestCase):
    def test_cost_never_goes_below_the_floor(self):
        # A node carrying every discount-worthy tag at once must still floor at MIN_EDGE_COST.
        attrs = {"tags": ["tourist_spot", "rest_stop", "fuel_station"], "safety_rating": 10}
        cost = combined_edge_cost(0.1, attrs, {"tourist_weight": 100, "safety_weight": 100})
        self.assertGreaterEqual(cost, MIN_EDGE_COST)

    def test_tagged_node_is_cheaper_than_untagged_at_same_distance(self):
        plain = combined_edge_cost(100, {"tags": [], "safety_rating": 10}, DEFAULT_WEIGHTS)
        touristy = combined_edge_cost(100, {"tags": ["tourist_spot"], "safety_rating": 10}, DEFAULT_WEIGHTS)
        self.assertLess(touristy, plain)

    def test_zero_weight_disables_a_category(self):
        with_tag = combined_edge_cost(100, {"tags": ["tourist_spot"], "safety_rating": 10}, {"tourist_weight": 0, "safety_weight": 1})
        without_tag = combined_edge_cost(100, {"tags": [], "safety_rating": 10}, {"tourist_weight": 0, "safety_weight": 1})
        self.assertEqual(with_tag, without_tag)

    def test_describe_heuristics_shape(self):
        described = describe_heuristics()
        self.assertIn("tag_rules", described)
        self.assertIn("code_heuristics", described)
        self.assertIn("tunable_weights", described)


class TestPathfinding(unittest.TestCase):
    def test_pure_distance_prefers_the_direct_edge(self):
        result = plan_leg("Denver", "Austin", algorithm="dijkstra", weights={"tourist_weight": 0, "safety_weight": 0})
        self.assertEqual(result["route"], ["Denver", "Austin"])

    def test_dijkstra_and_astar_agree_on_cost_and_route(self):
        astar = plan_leg("Denver", "Austin", algorithm="astar")
        dijkstra = plan_leg("Denver", "Austin", algorithm="dijkstra")
        self.assertAlmostEqual(astar["total_weighted_cost"], dijkstra["total_weighted_cost"], places=6)
        self.assertEqual(astar["route"], dijkstra["route"])

    def test_feasible_fuel_constraint_is_satisfied(self):
        result = plan_leg("New York", "Los Angeles", algorithm="astar", max_miles_between_fuel=350)
        self.assertTrue(result["fuel_constraint"]["satisfied"])

    def test_infeasible_fuel_constraint_raises(self):
        with self.assertRaises(PathfindingError):
            plan_leg("New York", "Los Angeles", algorithm="astar", max_miles_between_fuel=50)

    def test_out_of_range_fuel_constraint_raises(self):
        with self.assertRaises(PathfindingError):
            plan_leg("Denver", "Austin", max_miles_between_fuel=5)

    def test_same_city_raises(self):
        with self.assertRaises(PathfindingError):
            plan_leg("Denver", "Denver")

    def test_unknown_algorithm_raises(self):
        with self.assertRaises(PathfindingError):
            plan_leg("Denver", "Austin", algorithm="bogus")

    def test_every_leg_is_feasible_at_400_miles(self):
        for a, b in itertools.combinations(CITIES, 2):
            result = plan_leg(a, b, algorithm="astar", max_miles_between_fuel=400)
            self.assertTrue(result["fuel_constraint"]["satisfied"], f"{a}<->{b} failed at 400mi")


class TestFullTrip(unittest.TestCase):
    def test_composition_matches_its_parts(self):
        tsp_only = solve_tsp(["Chicago", "Denver", "Austin"], start_city="Chicago")
        trip = plan_full_trip(["Chicago", "Denver", "Austin"], start_city="Chicago")
        self.assertEqual(trip["city_order"], tsp_only["route"])
        self.assertEqual(len(trip["legs"]), len(tsp_only["route"]) - 1)

    def test_fuel_constraint_propagates_to_every_leg(self):
        trip = plan_full_trip(["Chicago", "Denver", "Seattle"], max_miles_between_fuel=400)
        self.assertTrue(trip["fuel_constraint_satisfied"])
        self.assertTrue(all(leg["fuel_constraint"]["satisfied"] for leg in trip["legs"]))


class TestToolDispatch(unittest.TestCase):
    def test_list_available_cities(self):
        result = dispatch_tool_call("list_available_cities", {})
        self.assertEqual(len(result["cities"]), len(CITIES))

    def test_unknown_tool_returns_error_not_exception(self):
        result = dispatch_tool_call("not_a_real_tool", {})
        self.assertIn("error", result)

    def test_missing_required_argument_returns_error_not_exception(self):
        result = dispatch_tool_call("plan_city_order", {})
        self.assertIn("error", result)

    def test_solver_error_surfaces_as_dict_not_exception(self):
        result = dispatch_tool_call("plan_route_between_cities", {"from_city": "Denver", "to_city": "Nowhere"})
        self.assertIn("error", result)

    def test_malformed_json_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_tool_call_arguments("{not valid json")


if __name__ == "__main__":
    unittest.main()
