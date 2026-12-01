"""Exit load, blocked route check and room schedule, on small plans whose answers are worked out by hand."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.tool_report import build_tool_report
from tools.exit_load import compute_exit_load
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
    assert (e1["capacity"], e2["capacity"]) == (80.0, 40.0)
    assert out["violations"] == []

    plan = _plan()
    plan["rooms"][0]["occupancy"] = 91  # 121 people: E1 gets 80.7 > 80
    out = compute_exit_load(plan)
    assert [v["location"] for v in out["violations"]] == ["E1", "E2"]
    assert out["violations"][0]["rule"] == "exit_load"
    assert out["violations"][0]["threshold_value"] == 80.0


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
    for key in ("exit_load", "route_redundancy", "room_schedule"):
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
    assert "| E1 (Hall (C1)) | 1 m | 80 | 80 | 100 % |" in text
    assert "Blocking corridor **C1** cuts off 120 people" in text
    assert "B (R2): outline 100 m², declared 80 m² (25 %)" in text


def test_example_plans_run_through_every_new_tool():
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            plan = json.load(f)
        for fn in (compute_exit_load, check_route_redundancy, build_room_schedule):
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
