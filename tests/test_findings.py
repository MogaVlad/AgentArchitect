"""Checks for audit findings C3-C9: one finding per problem, stable ids, missing data,
real polygon overlaps and the tools the built-in agents run. Offline; no distances asserted."""
import json
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.app import extract_violations
from models.agent_definition import AgentDefinition
from tools.p118_validator import validate_p118
from tools.registry import ToolRegistry
from tools.structural_checker import detect_anomalies, detect_dead_ends

PLANS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans")


def _plan(name):
    with open(os.path.join(PLANS, name), encoding="utf-8") as f:
        return json.load(f)


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _findings(plan, tools=("p118_validator", "structural_checker")):
    reg = ToolRegistry()
    return extract_violations({t: json.dumps(reg.get_tool(t)({"floor_plan": plan})) for t in tools}, {})


# C3: one tool owns dead ends, and a corridor holding an exit isn't one.
def test_dead_ends_come_from_the_structural_checker_only():
    for name in sorted(os.listdir(PLANS)):
        assert not [v for v in validate_p118(_plan(name)) if "dead_end" in v["rule"]], name
    school = _plan("example_school.json")  # C1 holds two exits; C2 has a door to the library and one to the gym
    assert detect_dead_ends(school) == []
    school["doors"] = [d for d in school["doors"] if "C2" not in d["connects"]]
    assert [(v["rule"], v["location"]) for v in detect_dead_ends(school)] == [("blocked_corridor", "C2")]


def test_the_school_doors_are_on_the_walls_they_open():
    school = _plan("example_school.json")
    walls = {s["id"]: s["polygon"] for s in school["rooms"] + school["corridors"]}
    for door in school["doors"]:
        x, y = door["position"]
        for space in door["connects"]:
            xs, ys = [p[0] for p in walls[space]], [p[1] for p in walls[space]]
            assert x in (min(xs), max(xs)) and min(ys) <= y <= max(ys), (door["id"], space)


# C4: one problem, one finding.
def test_room_that_cannot_reach_an_exit_is_one_critical_finding():
    plan = {
        "rooms": [
            {"id": "R1", "name": "Office", "polygon": _box(2, 2, 7, 7), "area": 25, "occupancy": 5},
            {"id": "R2", "name": "Store", "polygon": _box(10, 2, 14, 7), "area": 20, "occupancy": 2},
            {"id": "R3", "name": "Back room", "polygon": _box(14, 2, 19, 7), "area": 25, "occupancy": 2},
        ],
        "corridors": [{"id": "C1", "name": "Corridor", "polygon": _box(0, 0, 20, 2), "length": 20, "width": 1.8}],
        "doors": [
            {"id": "D1", "connects": ["R1", "C1"], "width": 1.0},
            {"id": "D2", "connects": ["R3", "R3B"], "width": 1.0},  # a door, but to nowhere
        ],
        "exits": [{"id": "E1", "room_id": "C1", "width": 1.2}],
    }
    found = _findings(plan)
    critical = {v["location"]: v["rule"] for v in found if v["severity"] == "critical"}
    assert critical == {"R2": "anomaly_no_doors", "R3": "blocked_room"}
    assert len([v for v in found if v["location"] in ("R2", "R3") and v["severity"] == "critical"]) == 2


def test_duplicates_merge_on_rule_and_location():
    a = {"id": "V001", "rule": "dead_end_corridor", "severity": "minor", "location": "C1"}
    b = {"id": "S001", "rule": "dead_end_corridor", "severity": "major", "location": "C1", "measured_value": 20}
    c = {"id": "S002", "rule": "dead_end_corridor", "severity": "major", "location": "C1",
         "measured_value": 20, "threshold_value": 12}
    lone = {"id": "X1", "rule": "note", "severity": "info"}  # no location: nothing to match it on
    out = extract_violations({"t": [lone, a, b, c, dict(c)]}, {})
    assert out == [c, lone]  # the most severe, then the most informative; ordered by severity


# C5: the same plan gives the same ids, also when runs overlap.
def test_ids_are_stable_and_thread_safe():
    plan = _plan("example_office.json")
    reg = ToolRegistry()
    tools = [reg.get_tool("p118_validator"), reg.get_tool("structural_checker")]
    expected = [[v["id"] for v in t(plan)] for t in tools]
    assert expected[0][0] == "V001" and expected[1][0] == "S001"
    assert all(len(ids) == len(set(ids)) for ids in expected)
    results = []

    def run():
        for _ in range(20):
            results.append([[v["id"] for v in t(plan)] for t in tools])

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 80 and all(r == expected for r in results)


# C6: per-exit capacity is the exit_load tool's job; the building total stays.
def test_validator_checks_capacity_for_the_building_only():
    plan = {
        "rooms": [{"id": "HALL", "name": "Hall", "polygon": _box(0, 0, 20, 20), "occupancy": 150}],
        "corridors": [],
        "doors": [],
        "exits": [{"id": "E1", "room_id": "HALL", "width": 1.2}, {"id": "E2", "room_id": "C9", "width": 1.2}],
    }
    capacity = [v for v in validate_p118(plan) if v["rule"] == "exit_capacity"]
    assert capacity == []  # 150 people need 3 lanes and the two exits have 2 each; E1 alone couldn't take them
    plan["rooms"][0]["occupancy"] = 281  # 5 lanes
    assert [v["location"] for v in validate_p118(plan) if v["rule"] == "exit_capacity"] == ["building"]


# C7: a missing width is reported, not assumed.
def test_missing_widths_are_reported_not_assumed():
    plan = {
        "building_use": "office", "fire_stability_level": "II",
        "rooms": [{"id": "R1", "name": "Office", "polygon": _box(0, 2, 5, 7), "area": 25, "occupancy": 60}],
        "corridors": [{"id": "C1", "name": "Corridor", "polygon": _box(0, 0, 10, 2), "length": 10}],
        "doors": [{"id": "D1", "connects": ["R1", "C1"]}],
        "exits": [{"id": "E1", "room_id": "C1"}],
    }
    found = validate_p118(plan)
    missing = {v["location"]: v for v in found if v["rule"] == "missing_data"}
    assert sorted(missing) == ["C1", "D1", "E1"]
    assert all(v["severity"] == "minor" and v["article"] == "N/A" and "width" in v["description"]
               for v in missing.values())
    assert not [v for v in found if v["rule"] in ("door_width", "corridor_width", "exit_capacity")]
    assert not [v for v in detect_anomalies(plan) if v["rule"] == "anomaly_zero_width_corridor"]
    for name in sorted(os.listdir(PLANS)):  # every example plan gives every width
        assert not [v for v in validate_p118(_plan(name)) if v["rule"] == "missing_data"], name


# C8: overlaps are measured on the outlines, not their bounding boxes.
def test_overlap_check_uses_the_real_outlines():
    l_room = [[0, 0], [10, 0], [10, 4], [4, 4], [4, 10], [0, 10]]  # an L, notch at top right
    notch = _box(4, 4, 10, 10)  # a corridor that fills the notch: shares two walls
    plan = {
        "rooms": [{"id": "R1", "name": "L room", "polygon": l_room, "area": 64, "occupancy": 5},
                  {"id": "R2", "name": "Copy", "polygon": l_room, "area": 64, "occupancy": 5},
                  {"id": "R3", "name": "Strip", "polygon": _box(0, 0, 10, 2), "area": 20, "occupancy": 1}],
        "corridors": [{"id": "C1", "name": "Notch", "polygon": notch, "length": 6, "width": 6},
                      {"id": "C2", "name": "Corner", "polygon": _box(10, 10, 12, 12), "length": 2, "width": 2},
                      {"id": "C3", "name": "Diagonal", "polygon": [[9, 3], [11, 5], [9, 7]], "length": 2, "width": 2}],
        "doors": [], "exits": [],
    }
    overlaps = {v["location"] for v in detect_anomalies(plan) if v["rule"] == "anomaly_overlapping_spaces"}
    # Overlapping: the copy, the strip inside the L (its corners all on the L's walls), and the
    # triangle, which cuts into the L's arm and the notch. Not overlapping: the notch next to
    # the L (shared walls), and C2, which only touches the notch at a corner.
    assert overlaps == {"R1, R2", "R1, R3", "R2, R3", "R1, C3", "R2, C3", "C1, C3"}


# C9: the built-in agents run the finished tools, and the tool report shows them.
def test_agents_run_the_new_tools_and_the_report_shows_them():
    egress = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    advisor = AgentDefinition.load_from_json("data/agents/exit_placement_advisor.json")
    assert {"exit_load", "route_redundancy", "room_schedule"} <= set(egress.tools)
    assert "exit_load" in advisor.tools

    from tests.test_api import RAW_ERRORS, _FailingClient, _client, _office_json
    import api.app as api_app
    from engine.runner import AgentRunner

    client, _ = _client()
    api_app._runner = AgentRunner(_FailingClient(RAW_ERRORS["service_error"]))
    plan = json.loads(_office_json(name="Tool Report"))
    plan["rooms"][1]["occupancy"] = 70  # 147 people, and the 1.2 m exit takes 140
    crowded = json.dumps(plan)
    added = client.post("/api/plans", json={"filename": "x.json", "content": crowded}).json()
    res = client.post("/api/agents/egress_validator/run", json={"plan_id": added["id"]})
    result = json.loads(res.text.splitlines()[-1])
    assert result["answer_source"] == "tools"
    for heading in ("### Load on each exit", "### If one route were blocked", "### Room schedule"):
        assert heading in result["response"]
    assert any(v["rule"] == "exit_load" for v in result["violations"])
