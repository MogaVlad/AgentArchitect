"""Tests for the HTTP API used by the React UI (api/app.py). Offline: the model is faked."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import api.app as api_app
from api.plans import PlanStore
from engine.runner import AgentRunner


class _FakeClient:
    def __init__(self):
        self.calls = []

    def send_with_context(self, system_prompt, user_message, history=None, status_callback=None, timeout_seconds=None):
        self.calls.append({"system": system_prompt, "user": user_message, "history": history})
        if history:
            return "The single exit is the most critical issue."
        return 'Report.\n```json\n{"violations": [{"id": "X1", "rule": "made_up", "severity": "minor", "location": "R1"}]}\n```'

    def send_prompt(self, prompt_text, status_callback=None, timeout_seconds=None):
        return "YES"


def _client():
    fake = _FakeClient()
    api_app._runner = AgentRunner(fake)
    api_app._sessions.clear()
    # Real example plans, but user plans go to a fresh temp folder.
    api_app.store = PlanStore(api_app.PLANS_DIR, tempfile.mkdtemp(prefix="aa_user_plans_"))
    return TestClient(api_app.app), fake


def _run(client, agent_id, **body):
    res = client.post(f"/api/agents/{agent_id}/run", json=body)
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.splitlines() if line.strip()]
    assert events[-1]["type"] == "result"
    return [e["message"] for e in events if e["type"] == "status"], events[-1]


def test_agents_listed_in_pipeline_order():
    client, _ = _client()
    agents = client.get("/api/agents").json()
    pipeline = [a["id"] for a in agents if a["pipeline_step"]]
    assert pipeline == ["floor_plan_parser", "egress_validator", "evacuation_diagnoser", "exit_placement_advisor"]
    assert all(a["builtin"] for a in agents if a["pipeline_step"])


def test_plans_and_unreachable_rooms_are_valid_json():
    client, _ = _client()
    ids = [p["id"] for p in client.get("/api/plans").json()["plans"]]
    assert "example_office" in ids
    detail = client.get("/api/plans/example_borderline").json()
    # R4 has no outline and no route out: pathfinding says infinity, the API says null.
    assert detail["travel_distances"]["R4"] is None
    assert detail["travel_distances"]["R1"] == 0.0


def test_plan_id_is_validated():
    client, _ = _client()
    assert client.get("/api/plans/does_not_exist").status_code == 404
    assert client.get("/api/plans/..%5Csecret").status_code in (400, 404)


def test_run_streams_status_then_tool_grounded_findings():
    client, _ = _client()
    statuses, result = _run(client, "egress_validator", plan_id="example_office")
    assert any(s.startswith("Running tool: p118_validator") for s in statuses)
    assert result["success"] and result["session_id"]
    # Findings come from the tools, not from the model's made-up JSON.
    ids = {v["id"] for v in result["violations"]}
    assert "X1" not in ids
    assert {"V001", "S001"} <= ids
    severities = [v["severity"] for v in result["violations"]]
    assert severities == sorted(severities, key=["critical", "major", "minor", "info"].index)
    # The title block's status comes from the metrics tool, counted over these exact findings.
    m = result["metrics"]
    assert m["critical_count"] == severities.count("critical")
    assert m["major_count"] == severities.count("major")
    assert m["pass_fail"] == ("FAIL" if m["critical_count"] or m["major_count"] else "PASS")
    assert result["finished_at"].endswith("+00:00")


def test_followup_uses_session_and_reports_turns_left():
    client, fake = _client()
    _, result = _run(client, "egress_validator", plan_id="example_office")
    res = client.post(f"/api/sessions/{result['session_id']}/messages", json={"message": "Which violation is the most critical?"})
    assert res.status_code == 200
    body = res.json()
    assert "most critical" in body["reply"]
    assert body["turns_left"] == 9
    assert fake.calls[-1]["history"]  # the follow-up carried the conversation
    assert client.post("/api/sessions/unknown/messages", json={"message": "hi"}).status_code == 404


def test_chained_agent_receives_validator_findings():
    client, fake = _client()
    findings = [{"id": "V010", "rule": "exit_count", "severity": "critical", "location": "building"}]
    _, result = _run(client, "evacuation_diagnoser", plan_id="example_office", violations=findings)
    assert result["success"]
    assert '"V010"' in fake.calls[-1]["user"]
    # The diagnoser has no violation-finding tools: the handed-in findings win over the model's JSON.
    assert [v["id"] for v in result["violations"]] == ["V010"]


def test_finite_replaces_infinity():
    assert api_app._finite({"a": float("inf"), "b": [1.0, float("nan")]}) == {"a": None, "b": [1.0, None]}


def _office_json(**overrides):
    with open(os.path.join(api_app.PLANS_DIR, "example_office.json"), encoding="utf-8") as f:
        data = json.load(f)
    data.update(overrides)
    return json.dumps(data)


def test_add_plan_copies_it_and_lists_it_as_user_plan():
    client, _ = _client()
    res = client.post("/api/plans", json={"filename": "my_office.json", "content": _office_json(name="My Office")})
    assert res.status_code == 200, res.text
    added = res.json()
    assert added["id"] == "user-my-office" and added["source"] == "user" and added["name"] == "My Office"
    assert os.path.isfile(os.path.join(api_app.store.user_dir, "my-office.json"))
    # The copy opens like any plan, travel distances included.
    detail = client.get(f"/api/plans/{added['id']}").json()
    assert detail["plan"]["name"] == "My Office" and detail["travel_distances"]["R1"] == 0.0
    # Same name again gets a distinct name and file.
    again = client.post("/api/plans", json={"filename": "x.json", "content": _office_json(name="My Office")}).json()
    assert again["name"] == "My Office (2)" and again["id"] != added["id"]


def test_add_plan_rejects_non_plans_with_a_clear_message():
    client, _ = _client()
    bad = [
        ("plan.dxf", "whatever", "Floor Plan Parser"),
        ("broken.json", "{not json", "isn't valid JSON"),
        ("list.json", "[1, 2]", "one floor plan object"),
        ("empty.json", json.dumps({"name": "Empty", "rooms": []}), "has no rooms"),
        ("noid.json", json.dumps({"rooms": [{"name": "A"}]}), "has no \"id\""),
    ]
    for filename, content, message in bad:
        res = client.post("/api/plans", json={"filename": filename, "content": content})
        assert res.status_code == 400, filename
        assert message in res.json()["detail"], (filename, res.json()["detail"])
    assert not [p for p in client.get("/api/plans").json()["plans"] if p["source"] == "user"]


def test_remove_deletes_user_copies_and_hides_examples():
    client, _ = _client()
    added = client.post("/api/plans", json={"filename": "a.json", "content": _office_json(name="A")}).json()
    assert client.delete(f"/api/plans/{added['id']}").json() == {"result": "deleted"}
    assert not os.path.exists(os.path.join(api_app.store.user_dir, "a.json"))

    assert client.delete("/api/plans/example_school").json() == {"result": "hidden"}
    listing = client.get("/api/plans").json()
    assert "example_school" not in [p["id"] for p in listing["plans"]]
    assert listing["hidden_examples"] == 1
    # The example file itself is untouched and comes back on restore.
    assert os.path.isfile(os.path.join(api_app.PLANS_DIR, "example_school.json"))
    restored = client.post("/api/plans/restore-examples").json()
    assert "example_school" in [p["id"] for p in restored["plans"]] and restored["hidden_examples"] == 0

    assert client.delete("/api/plans/does_not_exist").status_code == 404
