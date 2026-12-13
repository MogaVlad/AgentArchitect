"""The P118/1-2025 rules, on small plans whose answers are worked out by hand.

The limits in the comments come from the standard's own tables:
office (table 60), in metres for two directions / one direction:
level I-II 45 / 23, III 30 / 16, IV 16 / 10, V 10 / 6. One lane takes 70 people (table 51).
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api.app as api_app
from models.floor_plan import FloorPlan
from tools import p118_rules as p118
from tools.pathfinding import one_direction_rooms
from tools.p118_validator import validate_p118
from tools.structural_checker import detect_anomalies, detect_dead_ends


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _plan(people=20, corridor=20, exits=("west",), use="office", level="III", room=(4, 4), **corridor_extra):
    """One room at the east end of a corridor 2 m wide, with exits at its ends."""
    w, h = room
    at = {"west": [0, 1], "east": [corridor, 1]}
    return {
        "building_use": use, "fire_stability_level": level,
        "rooms": [{"id": "R1", "name": "Room", "polygon": _box(corridor - w, 2, corridor, 2 + h), "area": w * h, "occupancy": people}],
        "corridors": [{"id": "C1", "name": "Hall", "polygon": _box(0, 0, corridor, 2), "length": corridor, "width": 2,
                       "emergency_lighting": True, **corridor_extra}],
        "doors": [{"id": "D1", "connects": ["R1", "C1"], "width": 1.1, "position": [corridor - w / 2, 2]}],
        "exits": [{"id": f"E{i}", "room_id": "C1", "width": 1.1, "position": at[e]} for i, e in enumerate(exits, 1)],
    }


def _found(plan, rule=None):
    return [v for v in validate_p118(plan) if rule in (None, v["rule"])]


def test_lanes_of_people():
    assert [p118.flows(w) for w in (0.79, 0.8, 1.09, 1.1, 1.59, 1.6, 2.1, 2.5, 4)] == [0, 1, 1, 2, 2, 3, 4, 5, 5]
    office = p118.limits_for({"building_use": "office", "fire_stability_level": "II"})
    assert [p118.flows_needed(n, office) for n in (0, 1, 70, 71, 140, 141)] == [0, 1, 1, 2, 2, 3]
    assert p118.width_for(0) == 0.8 and p118.width_for(3) == 1.6 and p118.width_for(9) == 2.5


def test_every_building_type_has_five_levels_that_never_get_longer():
    for use, u in p118.USES.items():
        assert len(u.two_directions) == len(u.one_direction) == 5, use
        for row in (u.two_directions, u.one_direction):
            assert list(row) == sorted(row, reverse=True), use
        assert all(one <= two for one, two in zip(u.one_direction, u.two_directions)), use


def test_the_page_offers_the_building_types_the_rules_know():
    with open("web/src/wording.ts", encoding="utf-8") as f:
        block = re.search(r"BUILDING_USES[^{]*\{(.*?)\n\}", f.read(), re.DOTALL).group(1)
    assert re.findall(r"^\s+(\w+):", block, re.MULTILINE) == list(p118.USES)


@pytest.mark.parametrize("level,severity", [("II", None), ("III", "critical")])
def test_the_limit_follows_the_building(level, severity):
    # Farthest corner (16, 6) to the door (18, 2) = 4.47, door to the west exit (0, 1) = 18.03: 22.50 m,
    # one direction. Level II allows 23, level III 16 (and from the door it is still 18.03).
    found = _found(_plan(level=level), "travel_distance")
    assert [(v["severity"], v["measured_value"], v["threshold_value"]) for v in found] == (
        [(severity, 22.5, 16.0)] if severity else [])
    if not severity:  # within 10 % of the limit
        near = _found(_plan(level=level), "borderline_travel_distance")
        assert [(v["severity"], v["measured_value"], v["threshold_value"]) for v in near] == [("info", 22.5, 23.0)]


def test_a_route_that_is_short_enough_only_from_the_door_must_be_confirmed():
    # Door to exit (0, 1): sqrt(13² + 1) = 13.04, within 16. From the corner: 4.47 + 13.04 = 17.51.
    found = _found(_plan(corridor=15), "travel_distance")
    assert [(v["severity"], v["measured_value"]) for v in found] == [("minor", 17.51)]
    assert "13.0 m" in found[0]["description"] and "fire-resistant" in found[0]["description"]


def test_a_deep_room_with_one_door_is_limited_inside_too():
    # Exits on both sides of the door, so 30 m applies, but the walk to the only door is
    # sqrt(2² + 18²) = 18.11 m in one direction, over 16.
    plan = _plan(corridor=20, exits=("west", "east"), room=(4, 18))
    found = _found(plan, "travel_distance")
    assert [(v["severity"], v["measured_value"], v["threshold_value"]) for v in found] == [("critical", 18.11, 16.0)]


def test_how_many_exits():
    def count(**kw):
        return [(v["measured_value"], v["threshold_value"]) for v in _found(_plan(**kw), "exit_count")]
    assert count(people=10, corridor=60) == []            # up to 10 people: one exit, any length
    assert _found(_plan(people=10, corridor=60), "travel_distance") == []
    assert count(people=99, corridor=15) == []            # under 100 people and a short route
    assert count(people=99, corridor=60) == [(1.0, 2.0)]  # the route is too long for one exit
    assert count(people=100, corridor=15) == [(1.0, 2.0)]
    assert count(people=3, corridor=10, use="hospital") == [(1.0, 2.0)]
    assert count(people=3, exits=()) == [(0.0, 1.0)]
    assert count(people=300, corridor=60, exits=("west", "east")) == []


def test_room_doors_must_fit_everyone():
    # 140 people need 2 lanes; the 1.10 m door has 2. One more person needs a third.
    assert _found(_plan(people=140, exits=("west", "east")), "room_exit_capacity") == []
    found = _found(_plan(people=141, exits=("west", "east")), "room_exit_capacity")
    assert [(v["location"], v["measured_value"], v["threshold_value"]) for v in found] == [("R1", 141.0, 140.0)]
    plan = _plan(people=141, exits=("west", "east"))
    plan["exits"].append({"id": "E3", "room_id": "R1", "width": 0.8, "position": [20, 4]})
    assert _found(plan, "room_exit_capacity") == []       # the room's own exit counts


def test_corridors_are_as_wide_as_the_people_who_use_them():
    def width(people, w):
        return [(v["rule"], v["threshold_value"]) for v in _found(_plan(people=people, width=w)) if "corridor_width" in v["rule"]]
    assert width(70, 0.9) == [] and width(70, 0.79) == [("corridor_width", 0.8)]
    assert width(71, 1.0) == [("corridor_width", 1.1)]
    assert width(71, 1.15) == [("borderline_corridor_width", 1.1)]


def test_the_only_door_of_a_nearly_empty_room_is_not_an_escape_route():
    narrow = _plan(people=5)
    narrow["doors"][0]["width"] = 0.7
    assert _found(narrow, "door_width") == []
    narrow["rooms"][0]["occupancy"] = 6
    assert [v["severity"] for v in _found(narrow, "door_width")] == ["major"]


def test_emergency_lighting_says_whether_it_is_missing_or_unknown():
    assert _found(_plan(), "emergency_lighting") == []
    assert [v["severity"] for v in _found(_plan(emergency_lighting=False), "emergency_lighting")] == ["major"]
    assert [v["severity"] for v in _found(_plan(emergency_lighting=None), "emergency_lighting")] == ["minor"]


def test_a_crowded_room_is_pointed_out():
    plan = _plan(people=200, room=(20, 40), exits=("west", "east"))    # 800 m², 4 m² each
    assert [v["location"] for v in _found(plan, "crowded_room")] == ["R1"]
    plan["rooms"][0]["occupancy"] = 199
    assert _found(plan, "crowded_room") == []


def test_a_plan_that_does_not_describe_the_building_is_told_which_limits_were_used():
    plan = _plan()
    del plan["building_use"], plan["fire_stability_level"]
    found = _found(plan, "missing_data")
    assert len(found) == 1 and "an office building of level III" in found[0]["description"]
    assert _found(_plan(use="Castle"), "missing_data") and not _found(_plan(), "missing_data")
    assert _found(_plan(use="Office", level="iii"), "missing_data") == []


def test_dead_ends_may_be_as_long_as_one_direction_allows():
    def dead_end(length):
        plan = _plan(people=20)
        plan["corridors"].append({"id": "C2", "name": "Spur", "polygon": _box(0, 2, 2, 2 + length), "length": length,
                                  "width": 2, "connects": ["C1"], "emergency_lighting": True})
        return [(v["rule"], v["severity"], v.get("threshold_value")) for v in detect_dead_ends(plan)]
    assert dead_end(14) == []
    assert dead_end(15) == [("borderline_dead_end_corridor", "info", 16.0)]
    assert dead_end(17) == [("dead_end_corridor", "major", 16.0)]


def test_people_may_leave_a_corridor_through_a_room():
    """Art. 2.5.1.3 (3): escape through an adjoining room is allowed within the one-direction length."""
    def spur(length, doors, extra_exit=True):
        plan = _plan(people=20)
        plan["corridors"].append({"id": "C2", "name": "Spur", "polygon": _box(20, 2, 20 + length, 4), "length": length,
                                  "width": 2, "emergency_lighting": True})
        if extra_exit:
            plan["exits"].append({"id": "E9", "room_id": "R1", "width": 1.1, "position": [18, 6]})
        plan["doors"] += [{"id": f"X{i}", "connects": ["C2", s], "width": 1.1, "position": [20, 3]} for i, s in enumerate(doors)]
        return [(v["rule"], v["severity"]) for v in detect_dead_ends(plan)]
    assert spur(10, ["R1"]) == []                                        # out through the room
    assert spur(17, ["R1"]) == [("dead_end_corridor", "major")]          # too long for one direction (16 m)
    assert spur(10, []) == [("blocked_corridor", "major")]               # no door at all
    assert spur(10, ["R1"], extra_exit=False) == []                      # room, then the corridor with the exit


def test_a_room_whose_only_way_out_is_another_room_gets_the_shorter_limit():
    plan = _plan(corridor=40, exits=("west", "east"), room=(10, 6))
    inner = {"id": "R2", "name": "Store", "polygon": _box(30, 8, 40, 12), "area": 40, "occupancy": 8}
    plan["rooms"].append(inner)
    plan["doors"].append({"id": "D2", "connects": ["R2", "R1"], "width": 1.1, "position": [35, 8]})
    # The room in between has an exit at each end, so it is the passage itself that counts.
    plan["exits"] += [{"id": "E8", "room_id": "R1", "width": 1.1, "position": [30, 5]},
                      {"id": "E9", "room_id": "R1", "width": 1.1, "position": [40, 5]}]
    assert "R2" in one_direction_rooms(plan) and "R1" not in one_direction_rooms(plan)


def test_rooms_on_different_floors_do_not_overlap():
    plan = _plan()
    plan["rooms"].append({**plan["rooms"][0], "id": "R2", "floor": 1})
    assert not [v for v in detect_anomalies(plan) if v["rule"] == "anomaly_overlapping_spaces"]
    plan["rooms"][1]["floor"] = 0
    assert [v["location"] for v in detect_anomalies(plan) if v["rule"] == "anomaly_overlapping_spaces"] == ["R1, R2"]


def test_the_building_facts_survive_loading_and_the_parser(monkeypatch):
    plan = {"id": "p", "name": "P", **_plan()}
    again = FloorPlan.from_dict(plan).to_dict()
    assert (again["building_use"], again["fire_stability_level"]) == ("office", "III")
    assert again["corridors"][0]["emergency_lighting"] is True
    # The model left them out or got them wrong: the drawing decides.
    with open("data/floor_plans/example_school.json", encoding="utf-8") as f:
        drawing = json.load(f)
    answer = {k: v for k, v in drawing.items() if k != "fire_stability_level"} | {"building_use": "hotel"}
    monkeypatch.setattr(api_app, "sources", api_app.SourceStore(api_app.PLANS_DIR))
    parsed = api_app.extract_parsed_plan({}, {"parsed_plan": answer}, "example_school.json")["parsed_plan"]
    assert (parsed["building_use"], parsed["fire_stability_level"]) == ("school", "II")


def test_every_article_names_the_standard():
    for name in os.listdir("data/floor_plans"):
        with open(os.path.join("data/floor_plans", name), encoding="utf-8") as f:
            plan = json.load(f)
        for v in validate_p118(plan) + detect_dead_ends(plan):
            assert v["article"] == "N/A" or re.fullmatch(r"P118/1-2025 Art\. \d+(\.\d+)+", v["article"]), v
