"""The online demo (Vercel): read-only, saved answers only, the model never called."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import api.app as api_app
from api.sources import SourceStore
from engine.runner import AgentRunner


class _NoModel:
    """Fails the test if anything asks the model."""

    def __getattr__(self, name):
        raise AssertionError(f"the demo must not call the model ({name})")


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(api_app, "DEMO", True)
    monkeypatch.setattr(api_app, "MODEL_ON", False)
    monkeypatch.setattr(api_app, "sources", SourceStore(api_app.PLANS_DIR))
    run = AgentRunner(_NoModel())
    run.use_model = False
    monkeypatch.setattr(api_app, "_runner", run)
    return TestClient(api_app.app)


def _run(client, agent_id, **body):
    res = client.post(f"/api/agents/{agent_id}/run", json=body)
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.splitlines() if line.strip()]
    return [e["message"] for e in events if e["type"] == "status"], events[-1]


def test_info_tells_the_ui_it_is_a_demo(demo):
    assert demo.get("/api/info").json() == {"demo": True, "model": False, "follow_ups": False}


def test_everything_that_writes_is_refused(demo):
    refused = [
        demo.post("/api/plans", json={"filename": "x.json", "content": "{}"}),
        demo.delete("/api/plans/example_office"),
        demo.post("/api/plans/restore-examples"),
        demo.post("/api/sources", json={"filename": "x.dxf", "data_base64": ""}),
        demo.delete("/api/sources/example_office.json"),
        demo.post("/api/agents", json={"name": "X", "goal": "x", "conversation_guidelines": "x",
                                       "inputs": [], "constraints": [], "outputs": [], "tools": []}),
        demo.delete("/api/agents/egress_validator"),
        demo.post("/api/sessions/abc/messages", json={"message": "hi"}),
        demo.post("/api/sessions/abc/retry"),
    ]
    for res in refused:
        assert res.status_code == 403, res.request.url
        assert "online demo" in res.json()["detail"]
    assert os.path.isfile(os.path.join(api_app.PLANS_DIR, "example_office.json"))


def test_agents_answer_from_saved_answers_without_the_model(demo):
    statuses, result = _run(demo, "egress_validator", plan_id="example_office")
    assert result["success"] and result["answer_source"] == "saved"
    assert result["model_issue"]["kind"] == "demo" and result["model_issue"]["fix"] == ""
    assert result["response"] and result["violations"] and result["metrics"]
    assert result["session_id"] is None  # no follow-up conversations in the demo
    assert "Demo mode: using saved answers" in statuses
    assert "Calling LLM..." not in statuses


def test_a_plan_without_saved_answers_gets_the_tools_report(demo):
    # Not the findings the saved answer was written for, so that answer must not be used.
    finding = {"id": "X1", "rule": "door_width", "severity": "major", "location": "D1", "description": "Too narrow."}
    _, result = _run(demo, "evacuation_diagnoser", plan_id="example_office", violations=[finding])
    assert result["success"] and result["answer_source"] == "tools"
    assert "report from the tool results" in result["response"]


def test_the_parser_reads_the_example_plans_as_drawings(demo):
    ids = [s["id"] for s in demo.get("/api/sources").json()["sources"]]
    assert "example_office.json" in ids
    _, result = _run(demo, "floor_plan_parser", source_id="example_office.json")
    assert result["success"] and result["answer_source"] == "saved"


def test_plain_prompting_matches_a_pasted_example_plan_by_content(demo):
    with open(os.path.join(api_app.PLANS_DIR, "example_office.json"), encoding="utf-8") as f:
        plan = json.load(f)
    # The browser writes 10 where Python writes 10.0; the content is the same plan.
    browser_text = json.dumps(plan, indent=2).replace(".0,", ",").replace(".0\n", "\n")
    ran = demo.post("/api/templates/v1_check_egress/run", json={"data": browser_text}).json()
    assert ran["failed"] is False and ran["response"] and ran["saved"] is True

    other = demo.post("/api/templates/v1_check_egress/run", json={"data": "Office, one exit."}).json()
    assert other["failed"] is True and other["response"] == ""
    assert other["model_issue"]["kind"] == "demo"
    assert plan["name"] in other["model_issue"]["detail"]


def test_a_json_drawing_that_is_a_floor_plan_is_shown_when_the_answer_has_none(demo, monkeypatch):
    # Without a saved parser answer, the example JSON file itself is the plan.
    monkeypatch.setattr("engine.cache.ResponseCache.get_cached_result", lambda *a, **k: None)
    _, result = _run(demo, "floor_plan_parser", source_id="example_compliant.json")
    assert result["parsed_by"] == "json" and result["parse_error"] is None
    with open(os.path.join(api_app.PLANS_DIR, "example_compliant.json"), encoding="utf-8") as f:
        assert len(result["parsed_plan"]["rooms"]) == len(json.load(f)["rooms"])
