"""The saved answers of the example plans must fit what the tools measure today.

When one of these fails after a change to a tool, an agent or an example plan, record the
answers again: py -3.13 scripts/record_saved_answers.py (see the script; it calls the model).
"""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import api.app as api_app
from engine.cache import ResponseCache
from engine.runner import AgentRunner

PLANS = ["example_office", "example_hospital", "example_school", "example_borderline", "example_compliant"]
BUILDS_ON_FINDINGS = ["evacuation_diagnoser", "exit_placement_advisor"]


def _as_browser(value):
    """What JSON.parse and JSON.stringify do to numbers: 20.0 comes back as 20."""
    return json.loads(json.dumps(value), parse_float=lambda s: int(float(s)) if float(s).is_integer() else float(s))


@pytest.fixture
def run(monkeypatch):
    runner = AgentRunner(object())
    runner.use_model = False
    monkeypatch.setattr(api_app, "_runner", runner)
    client = TestClient(api_app.app)

    def _run(agent_id, **body):
        lines = client.post(f"/api/agents/{agent_id}/run", json=body).text.strip().splitlines()
        return json.loads(lines[-1])

    return _run


def _problems(v):
    return {(x["rule"], x["location"], x["severity"], x.get("measured_value")) for x in v}


@pytest.mark.parametrize("plan", PLANS)
def test_the_whole_review_has_saved_answers_that_match_the_tools(run, plan):
    check = run("egress_validator", plan_id=plan)
    results = [check] + [
        run(a, plan_id=plan, violations=_as_browser(check["violations"])) for a in BUILDS_ON_FINDINGS
    ]
    for result in results:
        assert result["answer_source"] == "saved"
        # Every step shows the same findings and score as the check it builds on.
        assert _problems(result["violations"]) == _problems(check["violations"])
        assert result["metrics"] == check["metrics"]

        text, m = result["response"], check["metrics"]
        for score in re.findall(r"(\d+(?:\.\d+)?)\s*/\s*100", text):
            assert float(score) == m["compliance_score"]
        wrong = "FAIL" if m["pass_fail"] == "PASS" else "PASS"
        assert not re.search(rf"\b{wrong}\b", text)

    # The validator's report states the totals itself.
    for severity in ("critical", "major"):
        for count in re.findall(rf"{severity}[^\n\d(]*?:[*\s]*(\d+)", check["response"], re.IGNORECASE):
            assert int(count) == check["metrics"][f"{severity}_count"], severity


@pytest.mark.parametrize("plan", PLANS)
def test_the_validator_answer_was_recorded_for_the_current_findings(run, plan):
    cache, agent = ResponseCache(), api_app._get_agent("egress_validator")
    inputs = api_app._build_inputs(agent, api_app.RunRequest(plan_id=plan))
    path = cache._cache_path(agent.id, cache._input_hash(inputs))
    with open(path, encoding="utf-8") as f:
        recorded = json.load(f)["tool_results"]["findings"]
    assert _problems(recorded) == _problems(run("egress_validator", plan_id=plan)["violations"])


def test_the_model_is_told_the_totals_the_page_shows():
    agent = api_app._get_agent("egress_validator")
    inputs = api_app._build_inputs(agent, api_app.RunRequest(plan_id="example_borderline"))
    summary = api_app.findings_summary(AgentRunner(object())._run_tools(agent, inputs, lambda _: None), inputs)
    assert "Status: FAIL" in summary and "critical 2, major 5, minor 2, info 2" in summary
    assert api_app.findings_summary({"dxf_parser": "{}"}, {"floor_plan": "x.dxf"}) == ""
