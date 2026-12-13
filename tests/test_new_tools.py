"""Exit load, blocked route check, room schedule and new exit check, on small plans whose answers are worked out by hand."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.tool_report import build_tool_report
from tools.exit_load import compute_exit_load
from tools.exit_options import find_exit_options
from tools.registry import ToolRegistry
from tools.room_schedule import build_room_schedule, polygon_area
from tools.route_redundancy import check_route_redundancy


def _sq(x, y, w, h):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def _plan():
    """Two rooms on one corridor; the corridor has two exits (1.0 m and 0.5 m).
    R3 is reached only through R2."""
    return {
        "rooms": [
            {"id": "R1", "name": "A", "type": "office", "polygon": _sq(0, 0, 10, 10), "area": 100, "occupancy": 90},
            {"id": "R2", "name": "B", "type": "office", "polygon": _sq(10, 0, 10, 10), "area": 80, "occupancy": 30},
            {"id": "R3", "name": "C", "type": "storage", "polygon": _sq(20, 0, 5, 10), "area": 50, "occupancy": 0},
        ],
        "corridors": [
            {"id": "C1", "name": "Hall", "polygon": _sq(0, 10, 20, 2), "width": 2, "length": 20, "connects": []},
        ],
        "doors": [
            {"id": "D1", "connects": ["R1", "C1"], "width": 1.0},
            {"id": "D2", "connects": ["R2", "C1"], "width": 1.0},
            {"id": "D3", "connects": ["R3", "R2"], "width": 0.9},
        ],
        "exits": [
            {"id": "E1", "room_id": "C1", "width": 1.0},
            {"id": "E2", "room_id": "C1", "width": 0.5},
        ],
    }


def test_exit_load_shares_people_by_exit_width_and_flags_overload():
    out = compute_exit_load(_plan())
    e1, e2 = out["exits"]
    # 120 people reach C1; E1 is twice as wide as E2, so it takes 2/3 of them.
    assert (e1["load"], e2["load"]) == (80.0, 40.0)
    # 1.0 m fits one lane, which takes 70 people in an office. 0.5 m is too narrow for one.
    assert (e1["capacity"], e2["capacity"]) == (70, 0)
    assert [(v["location"], v["rule"], v["threshold_value"]) for v in out["violations"]] == [
        ("E1", "exit_load", 70), ("E2", "exit_load", 0)]

    plan = _plan()
    plan["exits"][0]["width"], plan["exits"][1]["width"] = 1.6, 0.8  # three lanes and one
    assert compute_exit_load(plan)["violations"] == []


def test_exit_load_lists_rooms_with_no_way_out():
    plan = _plan()
    plan["doors"] = [d for d in plan["doors"] if d["id"] != "D1"]
    assert compute_exit_load(plan)["unreachable_rooms"] == [{"room": "R1", "people": 90}]


def test_blocked_route_check_finds_single_points_of_failure():
    out = check_route_redundancy(_plan())
    by_element = {f["element"]: f for f in out["single_points_of_failure"]}
    # Blocking the corridor cuts everyone off.
    assert by_element["C1"]["rooms_cut_off"] == ["R1", "R2", "R3"]
    # The corridor has two exits, so blocking either one cuts nobody off.
    assert "E1" not in by_element and "E2" not in by_element
    # D2 also cuts off R3 behind R2; D1 only cuts off its own room, so it isn't listed.
    assert by_element["D2"]["rooms_cut_off"] == ["R3"]
    assert "D1" not in by_element
    assert out["elements_checked"] == 1 + 2 + 3


def test_blocked_route_check_ignores_a_door_with_a_parallel_twin():
    plan = _plan()
    plan["doors"].append({"id": "D2b", "connects": ["C1", "R2"], "width": 1.0})
    by_element = {f["element"] for f in check_route_redundancy(plan)["single_points_of_failure"]}
    assert "D2" not in by_element and "D2b" not in by_element


def test_room_schedule_measures_outlines_and_flags_mismatches():
    assert polygon_area(_sq(0, 0, 4, 2.5)) == 10.0
    assert polygon_area([[0, 0], [4, 0], [0, 3]]) == 6.0
    out = build_room_schedule(_plan())
    rows = {r["room"]: r for r in out["rooms"]}
    assert rows["R1"]["difference_percent"] == 0.0
    assert rows["R2"]["difference_percent"] == 25.0          # 100 m² drawn, 80 declared
    assert rows["R1"]["area_per_person_m2"] == round(100 / 90, 2)
    assert rows["R3"]["area_per_person_m2"] is None          # nobody in it
    assert [m["space"] for m in out["area_mismatches"]] == ["R2"]
    assert out["per_floor"] == [{"floor": 0, "rooms": 3, "area_m2": 230.0, "people": 120}]
    assert {t["type"] for t in out["per_type"]} == {"office", "storage"}


def test_new_tools_are_registered_and_listed():
    names = ToolRegistry().list_tool_names()
    for key in ("exit_load", "route_redundancy", "room_schedule", "exit_options"):
        assert key in names


def test_tools_report_includes_the_new_tools():
    plan = _plan()
    extra = {
        "exit_load": compute_exit_load(plan),
        "route_redundancy": check_route_redundancy(plan),
        "room_schedule": build_room_schedule(plan),
    }
    text = build_tool_report("Test agent", [], None, None, plan, None, json.loads(json.dumps(extra)))
    assert "### Load on each exit" in text
    assert "| E1 (Hall (C1)) | 1 m | 80 | 70 | 114.3 % |" in text
    assert "Blocking corridor **C1** cuts off 120 people" in text
    assert "B (R2): outline 100 m², declared 80 m² (25 %)" in text


def test_example_plans_run_through_every_new_tool():
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            plan = json.load(f)
        for fn in (compute_exit_load, check_route_redundancy, build_room_schedule, find_exit_options):
            json.dumps(fn(plan))  # always valid JSON


def test_compliant_example_has_no_exit_overload_or_area_mismatch():
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans")
    with open(os.path.join(folder, "example_compliant.json"), encoding="utf-8") as f:
        plan = json.load(f)
    assert compute_exit_load(plan)["violations"] == []
    assert build_room_schedule(plan)["area_mismatches"] == []


def test_exit_with_no_width_gets_no_capacity_claim():
    plan = _plan()
    del plan["exits"][1]["width"]  # the validator reports it as missing data
    plan["rooms"][0]["occupancy"] = 290  # 320 people reach C1, shared equally: 160 each
    out = compute_exit_load(plan)
    e1, e2 = out["exits"]
    assert (e1["load"], e2["load"]) == (160.0, 160.0)
    assert (e2["width_m"], e2["capacity"], e2["utilisation_percent"]) == (None, None, None)
    assert [v["location"] for v in out["violations"]] == ["E1"]


def _example(name):
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans")
    with open(os.path.join(folder, f"{name}.json"), encoding="utf-8") as f:
        return json.load(f)


def _walls(out):
    return {f"{o['space']} {o['side']}" for o in out["options"]} | set(out["outside_walls_where_an_exit_resolves_nothing"])


def test_new_exit_check_only_uses_walls_that_face_outside():
    walls = _walls(find_exit_options(_plan()))
    # R1's bottom is the corridor and its right side is R2; R3 (shorter row) is open on three sides.
    assert {"R1 top", "R1 left", "R3 right", "C1 bottom"} <= walls
    assert not {"R1 bottom", "R1 right", "R2 left", "R2 right", "R3 left", "C1 top"} & walls
    # Ward A in the hospital: a corridor runs along its right side.
    assert {w for w in _walls(find_exit_options(_example("example_hospital"))) if w.startswith("R2 ")} == {"R2 top"}


def test_new_exit_check_does_not_use_the_end_of_a_gap_between_rooms():
    # In the office, the main corridor looks out between Reception and the Break Room (2 m apart).
    assert "C1 left" not in _walls(find_exit_options(_example("example_office")))


def test_new_exit_check_measures_what_an_exit_removes_and_leaves_the_plan_alone():
    plan = _example("example_office")
    before = json.dumps(plan)
    options = {(o["space"], o["side"]): o for o in find_exit_options(plan)["options"]}
    assert json.dumps(plan) == before
    c2 = options["C2", "top"]
    assert c2["exit_at"] == [31.0, 0.0]
    # From R4's far corner (38, 6) to its door (32, 3), then to the exit: 6.71 + 3.16.
    assert c2["new_travel_m"]["R4"] == 9.87 and "travel_distance at R4" in c2["would_resolve"]
    # It does nothing for the rooms on the other corridor.
    assert not {"R2", "R3", "R6"} & c2["new_travel_m"].keys()
    # An exit in Open Office A would be overloaded itself.
    assert options["R2", "top"]["would_add"] == ["exit_load at NEW"]
