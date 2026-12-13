"""The compliant example plan must stay free of findings: a reference for a plan that passes P118."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.plans import validate_plan
from tools.registry import ToolRegistry

PLAN_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "floor_plans", "example_compliant.json")


def _plan():
    with open(PLAN_PATH, encoding="utf-8") as f:
        return json.load(f)


def test_compliant_plan_is_a_valid_floor_plan():
    validate_plan(_plan())


def test_compliant_plan_has_no_findings_and_passes():
    plan = _plan()
    reg = ToolRegistry()
    findings = reg.get_tool("p118_validator")(plan) + reg.get_tool("structural_checker")(plan)
    assert findings == [], [(f["rule"], f["location"]) for f in findings]
    metrics = reg.get_tool("metrics")({"violations": findings})
    assert metrics["pass_fail"] == "PASS" and metrics["compliance_score"] == 100.0


def test_compliant_plan_every_room_reaches_an_exit_within_limits():
    distances = ToolRegistry().get_tool("pathfinding")(_plan())
    # The corridor has an exit at each end, so every room can escape in two directions: 45 m for an office
    # of level II (P118/1-2025 Art. 3.2.2.9). Stay clear of the 10 % borderline band below it.
    assert distances and all(d < 45.0 * 0.9 for d in distances.values()), distances
