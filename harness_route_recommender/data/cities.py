"""
Dummy city graph for the TSP harness.

CITIES is a complete graph: every city has a known distance to every
other city (approximate real-world air miles, rounded, for flavor --
not survey-accurate). TSP requires a complete graph so any subset of
cities can always form a valid round trip.
"""

CITIES = [
    "New York",
    "Chicago",
    "Denver",
    "Austin",
    "Phoenix",
    "Las Vegas",
    "Los Angeles",
    "Seattle",
]

# Upper-triangular pairwise distances (miles). Filled into a full
# symmetric lookup table below so DISTANCES[a][b] == DISTANCES[b][a].
_PAIR_DISTANCES = {
    ("New York", "Chicago"): 713,
    ("New York", "Denver"): 1631,
    ("New York", "Austin"): 1521,
    ("New York", "Phoenix"): 2145,
    ("New York", "Las Vegas"): 2237,
    ("New York", "Los Angeles"): 2451,
    ("New York", "Seattle"): 2408,
    ("Chicago", "Denver"): 920,
    ("Chicago", "Austin"): 972,
    ("Chicago", "Phoenix"): 1453,
    ("Chicago", "Las Vegas"): 1520,
    ("Chicago", "Los Angeles"): 1745,
    ("Chicago", "Seattle"): 1733,
    ("Denver", "Austin"): 775,
    ("Denver", "Phoenix"): 586,
    ("Denver", "Las Vegas"): 628,
    ("Denver", "Los Angeles"): 831,
    ("Denver", "Seattle"): 1021,
    ("Austin", "Phoenix"): 872,
    ("Austin", "Las Vegas"): 1092,
    ("Austin", "Los Angeles"): 1224,
    ("Austin", "Seattle"): 1929,
    ("Phoenix", "Las Vegas"): 256,
    ("Phoenix", "Los Angeles"): 357,
    ("Phoenix", "Seattle"): 1107,
    ("Las Vegas", "Los Angeles"): 236,
    ("Las Vegas", "Seattle"): 867,
    ("Los Angeles", "Seattle"): 954,
}


def _build_distance_table():
    table = {city: {} for city in CITIES}
    for (a, b), miles in _PAIR_DISTANCES.items():
        table[a][b] = miles
        table[b][a] = miles
    for city in CITIES:
        table[city][city] = 0
    return table


DISTANCES = _build_distance_table()


def distance(city_a: str, city_b: str) -> int:
    """Miles between two known cities. Raises KeyError if either is unknown."""
    return DISTANCES[city_a][city_b]


# --- Planar coordinates ------------------------------------------------
#
# Used for (a) drawing the map in the visualizer, and (b) as the basis
# for the A* heuristic in solvers/pathfinding.py. These are NOT accurate
# projected coordinates -- they're a simple equirectangular approximation
# (x = longitude * 53 mi/deg, y = latitude * 69 mi/deg, using ~53 as the
# mid-US cos(latitude)-adjusted miles-per-degree-longitude) of each
# city's real-world lat/long, shifted so the southwest-most point sits
# near the origin. Good enough to make the map look geographically
# sane and to keep straight-line distances in the same ballpark as the
# DISTANCES table above -- not survey-accurate.
COORDINATES = {
    "New York": (2561, 720),
    "Chicago": (1839, 801),
    "Denver": (919, 654),
    "Austin": (1303, 0),
    "Phoenix": (544, 220),
    "Las Vegas": (381, 407),
    "Los Angeles": (217, 261),
    "Seattle": (0, 1196),
}


def coordinates(city: str) -> tuple[int, int]:
    """(x, y) planar position in miles-equivalent units. Raises KeyError if unknown."""
    return COORDINATES[city]