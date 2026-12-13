"""Travel distance through door and exit positions (audit C1) and the one- vs two-direction limit (C2).
Every expected number is worked out by hand in the comment next to it."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.exit_load import compute_exit_load
from tools.p118_validator import validate_p118
from tools.pathfinding import find_all_travel_distances, find_shortest_exit_path, one_direction_rooms


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _corridor_plan(exits):
    """A 60 m corridor (0..60 x 0..2) with an office in the middle and one at the far east end."""
    return {
        "rooms": [
            {"id": "MID", "polygon": _box(28, 2, 32, 6), "occupancy": 10},
            {"id": "FAR", "polygon": _box(56, 2, 60, 6), "occupancy": 10},
        ],
        "corridors": [{"id": "C1", "polygon": _box(0, 0, 60, 2), "length": 60, "width": 2}],
        "doors": [
            {"id": "D1", "connects": ["MID", "C1"], "width": 1.0, "position": [30, 2]},
            {"id": "D2", "connects": ["FAR", "C1"], "width": 1.0, "position": [58, 2]},
        ],
        "exits": exits,
    }


WEST = {"id": "EW", "room_id": "C1", "width": 1.2, "position": [0, 1]}
EAST = {"id": "EE", "room_id": "C1", "width": 1.2, "position": [60, 1]}


def test_walk_runs_from_far_corner_through_the_door_to_the_exit():
    plan = _corridor_plan([WEST])
    # MID: far corner (28, 6) to door (30, 2) = sqrt(4 + 16) = 4.472, door to exit (0, 1) = sqrt(900 + 1) = 30.017
    # FAR: far corner (56, 6) to door (58, 2) = 4.472, door to exit = sqrt(58² + 1) = 58.009
    assert find_all_travel_distances(plan) == {"MID": 34.49, "FAR": 62.48}
    dist, path = find_shortest_exit_path(plan, "FAR")
    assert round(dist, 2) == 62.48 and path == ["FAR", "C1"]
    # A room holding its own exit is measured from its far corner, not 0.
    plan["exits"] = [{"id": "EF", "room_id": "FAR", "position": [60, 4]}]
    assert find_all_travel_distances(plan)["FAR"] == 4.47  # (56, 2) to (60, 4) = sqrt(16 + 4)


def test_missing_positions_fall_back_to_centroids():
    plan = _corridor_plan([{"id": "EW", "room_id": "C1"}])
    for door in plan["doors"]:
        del door["position"]
    # FAR: far corner to its centroid (58, 4) = sqrt(2² + 2²) = 2.828, centroid to the corridor's
    # centroid (30, 1) = sqrt(28² + 3²) = 28.160, and the exit sits at the corridor's centroid.
    assert find_all_travel_distances(plan)["FAR"] == 30.99


def test_exit_load_sends_each_room_to_its_nearest_exit():
    out = compute_exit_load(_corridor_plan([WEST, EAST]))
    rooms = {e["exit"]: [(r["room"], r["people"], r["distance_m"]) for r in e["rooms"]] for e in out["exits"]}
    # MID: 4.472 + door (30, 2) to either exit = 30.017, a tie, so its 10 people are split by width.
    # FAR: 4.472 + door (58, 2) to the east exit (60, 1) = sqrt(4 + 1) = 2.236.
    assert rooms == {"EE": [("MID", 5.0, 34.49), ("FAR", 10.0, 6.71)], "EW": [("MID", 5.0, 34.49)]}


def test_shorter_limit_only_when_escape_runs_one_way():
    # Exits at both ends: two directions from both rooms, so the 30 m limit of an office of level III applies
    # (no building type is given). MID is 34.49 m away, and 30.02 m even from its door.
    plan = _corridor_plan([WEST, EAST])
    assert one_direction_rooms(plan) == set()
    findings = {v["location"]: v["threshold_value"] for v in validate_p118(plan) if v["rule"] == "travel_distance"}
    assert findings == {"MID": 30.0}

    # Only the west exit: every way out lies on one side of each door, so the 16 m limit applies.
    plan = _corridor_plan([WEST])
    assert one_direction_rooms(plan) == {"MID", "FAR"}

    # Its own exit plus the corridor to another exit: two ways out.
    plan = _corridor_plan([WEST, {"id": "EF", "room_id": "FAR", "position": [60, 4]}])
    assert "FAR" not in one_direction_rooms(plan)

    # Without positions, the old rule: a room with one door has one direction.
    plan = _corridor_plan([WEST, EAST])
    del plan["doors"][0]["position"]
    assert one_direction_rooms(plan) == {"MID"}
