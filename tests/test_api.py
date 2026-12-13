"""Tests for the HTTP API used by the React UI (api/app.py). Offline: the model is faked."""
import json
import os
import re
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import api.app as api_app
from api.plans import PlanStore
from engine.cache import ResponseCache
from engine.runner import AgentRunner
from llm.gemini_client import GeminiClient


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

    def send_with_template(self, template_path, data, extra_data=None, status_callback=None, timeout_seconds=None):
        self.calls.append({"template": template_path, "data": data})
        return "The building looks mostly fine."


def _client():
    fake = _FakeClient()
    api_app._runner = AgentRunner(fake)
    api_app._sessions.clear()
    # Real example plans, but user plans go to a fresh temp folder.
    api_app.store = PlanStore(api_app.PLANS_DIR, tempfile.mkdtemp(prefix="aa_user_plans_"))
    api_app.USER_AGENTS_DIR = tempfile.mkdtemp(prefix="aa_user_agents_")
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
    assert detail["travel_distances"]["R1"] == 12.65  # far corner (12, 0) to the exit at (0, 4): sqrt(12² + 4²)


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
    assert detail["plan"]["name"] == "My Office" and detail["travel_distances"]["R1"] == 10.77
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


def _sample_dxf_bytes() -> bytes:
    """A small but real DXF: two labelled rooms, a corridor, two doors and an exit."""
    import ezdxf

    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 8), (0, 8)], close=True, dxfattribs={"layer": "A-ROOM"})
    msp.add_lwpolyline([(12, 0), (20, 0), (20, 8), (12, 8)], close=True, dxfattribs={"layer": "A-ROOM"})
    msp.add_lwpolyline([(10, 0), (12, 0), (12, 8), (10, 8)], close=True, dxfattribs={"layer": "A-CORRIDOR"})
    msp.add_text("Office", dxfattribs={"layer": "A-TEXT"}).set_placement((5, 4))
    msp.add_text("Meeting", dxfattribs={"layer": "A-TEXT"}).set_placement((16, 4))
    msp.add_arc((10, 4), 0.45, 0, 90, dxfattribs={"layer": "A-DOOR"})
    msp.add_arc((12, 4), 0.45, 0, 90, dxfattribs={"layer": "A-DOOR"})
    block = doc.blocks.new("EXIT")
    block.add_line((0, 0), (1, 0))
    msp.add_blockref("EXIT", (0, 4), dxfattribs={"layer": "A-DOOR"})
    path = os.path.join(tempfile.mkdtemp(), "sample.dxf")
    doc.saveas(path)
    with open(path, "rb") as f:
        return f.read()


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode()


def test_sources_add_list_remove_and_reject():
    client, _ = _client()
    api_app.sources = __import__("api.sources", fromlist=["SourceStore"]).SourceStore(tempfile.mkdtemp())
    res = client.post("/api/sources", json={"filename": "Ground floor.dxf", "data_base64": _b64(_sample_dxf_bytes())})
    assert res.status_code == 200, res.text
    src = res.json()
    assert src["id"] == "Ground_floor.dxf" and src["format"] == "DXF" and src["size"] > 0
    assert [s["id"] for s in client.get("/api/sources").json()["sources"]] == ["Ground_floor.dxf"]
    for filename, data, message in [
        ("notes.docx", _b64(b"x"), "can't read"),
        ("empty.png", _b64(b""), "is empty"),
    ]:
        bad = client.post("/api/sources", json={"filename": filename, "data_base64": data})
        assert bad.status_code == 400 and message in bad.json()["detail"], (filename, bad.json())
    assert client.delete(f"/api/sources/{src['id']}").json() == {"result": "deleted"}
    assert client.get("/api/sources").json()["sources"] == []
    assert client.delete("/api/sources/nope.dxf").status_code == 404


def test_parse_dxf_then_save_it_as_a_plan():
    client, _ = _client()
    # The DXF tool only opens drawings inside user_sources/, so the store is a temp folder
    # there, deleted when the test ends and `folder` is garbage-collected.
    folder = tempfile.TemporaryDirectory(dir=api_app.USER_SOURCES_DIR)
    api_app.sources = __import__("api.sources", fromlist=["SourceStore"]).SourceStore(folder.name)
    src = client.post("/api/sources", json={"filename": "annex.dxf", "data_base64": _b64(_sample_dxf_bytes())}).json()

    statuses, result = _run(client, "floor_plan_parser", source_id=src["id"])
    assert any(s.startswith("Running tool: dxf_parser") for s in statuses)
    assert result["success"]
    # The DXF tool's exact geometry is used, not the model's text, and named after the file.
    assert result["parsed_by"] == "dxf_parser" and result["parse_error"] is None
    plan = result["parsed_plan"]
    assert plan["name"] == "annex"
    assert sorted(r["name"] for r in plan["rooms"]) == ["Meeting", "Office"]
    assert len(plan["corridors"]) == 1 and len(plan["exits"]) == 1

    preview = client.post("/api/plans/preview", json={"plan": plan}).json()
    assert preview["valid"] and set(preview["travel_distances"]) >= {"R1", "R2"}
    assert client.post("/api/plans/preview", json={"plan": {"rooms": []}}).json()["valid"] is False

    saved = client.post("/api/plans", json={"filename": "annex.json", "content": json.dumps(plan)}).json()
    assert saved["source"] == "user" and saved["name"] == "annex"
    assert saved["id"] in [p["id"] for p in client.get("/api/plans").json()["plans"]]


def test_run_needs_a_plan_or_drawing():
    client, _ = _client()
    res = client.post("/api/agents/egress_validator/run", json={})
    assert res.status_code == 400
    assert client.post("/api/agents/floor_plan_parser/run", json={"source_id": "missing.dxf"}).status_code == 404


def test_templates_and_comparisons():
    client, _ = _client()
    templates = client.get("/api/templates").json()
    assert [t["name"] for t in templates] == [
        "v1_check_egress", "v1_diagnose_issues", "v1_parse_floor_plan", "v1_propose_fixes",
    ]
    assert templates[0]["title"] == "Egress Compliance Check"
    one = client.get("/api/templates/v1_check_egress").json()
    assert "{{DATA}}" in one["text"]
    assert client.get("/api/templates/nope").status_code == 404

    assert client.post("/api/templates/v1_check_egress/run", json={"data": "  "}).status_code == 400
    ran = client.post("/api/templates/v1_check_egress/run", json={"data": "Office, one exit."}).json()
    assert ran["failed"] is False and ran["response"]

    pairs = client.get("/api/comparisons").json()
    assert [p["agent"]["id"] for p in pairs] == [
        "floor_plan_parser", "egress_validator", "evacuation_diagnoser", "exit_placement_advisor",
    ]
    assert all(len(p["changes"]) == 4 and p["template"]["text"] for p in pairs)


def test_built_ui_route_serves_only_its_own_files():
    client, _ = _client()
    if not os.path.isdir(api_app.WEB_DIST):
        return  # the catch-all route exists only when web/dist is built
    assert client.get("/api/does-not-exist").status_code == 404
    # A path escaping the build folder falls back to the UI page instead of reading the file.
    res = client.get("/..%2F..%2Fapi%2Fapp.py")
    assert res.status_code == 200 and "<!doctype html>" in res.text.lower()
    assert "FastAPI" not in res.text
    # Link previews may check an address with HEAD before they fetch it.
    assert client.head("/").status_code == 200
    photo = client.head("/link-preview.jpg")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"


def test_link_preview_photo_exists():
    from PIL import Image

    web = os.path.join(api_app.ROOT, "web")
    with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
        tags = dict(re.findall(r'<meta property="og:([a-z:]+)" content="([^"]*)"', f.read()))
    with Image.open(os.path.join(web, "public", tags["image"].rsplit("/", 1)[1])) as photo:
        assert photo.size == (int(tags["image:width"]), int(tags["image:height"]))


def _new_agent(**overrides):
    body = {
        "name": "Door Width Auditor",
        "category": "Fire Safety",
        "goal": "Audit every door and exit in a floor plan against P118 minimum widths.",
        "conversation_guidelines": "Use only the P118 validator results.",
        "inputs": [{"name": "parsed_plan", "type": "json", "description": "Floor plan JSON"}],
        "constraints": ["Minimum door width 0.9 m for rooms"],
        "outputs": [{"name": "findings", "type": "json", "description": "Narrow doors"}],
        "tools": ["p118_validator"],
    }
    body.update(overrides)
    return body


def test_create_run_and_delete_a_custom_agent():
    client, _ = _client()
    tools = {t["id"] for t in client.get("/api/tools").json()}
    assert {"p118_validator", "pathfinding", "dxf_parser"} <= tools

    res = client.post("/api/agents", json=_new_agent())
    assert res.status_code == 200, res.text
    agent = res.json()
    assert agent["id"] == "door_width_auditor" and agent["builtin"] is False and agent["pipeline_step"] is None
    assert os.path.isfile(os.path.join(api_app.USER_AGENTS_DIR, "door_width_auditor.json"))
    assert "door_width_auditor" in [a["id"] for a in client.get("/api/agents").json()]

    _, result = _run(client, "door_width_auditor", plan_id="example_office")
    assert result["success"] and result["tools"] == ["p118_validator"]

    assert client.post("/api/agents", json=_new_agent()).status_code == 400  # same name again
    assert client.delete("/api/agents/door_width_auditor").json() == {"result": "deleted"}
    assert client.delete("/api/agents/egress_validator").status_code == 400
    assert client.delete("/api/agents/nope").status_code == 404


def test_create_agent_rejects_incomplete_or_off_topic_agents():
    client, _ = _client()
    cases = [
        (_new_agent(name=""), "Give the agent a name"),
        (_new_agent(goal=""), "Describe what the agent does"),
        (_new_agent(conversation_guidelines=" "), "instructions"),
        (_new_agent(inputs=[]), "at least one input"),
        (_new_agent(tools=["teleporter"]), "no tool called"),
        (_new_agent(inputs=[{"name": "x", "type": "video"}]), "unknown type"),
        (_new_agent(name="Pasta Recipe Helper", goal="Suggest a recipe for dinner", constraints=[]), "non-engineering"),
    ]
    for body, message in cases:
        res = client.post("/api/agents", json=body)
        assert res.status_code == 400 and message in res.json()["detail"], (message, res.json())
    assert os.listdir(api_app.USER_AGENTS_DIR) == []


RAW_ERRORS = {
    "model_unavailable": "[Error: 404 NOT_FOUND. {'error': {'code': 404, 'message': 'models/gemma-3-27b-it is not found for API version v1beta, or is not supported for generateContent.', 'status': 'NOT_FOUND'}}]",
    "bad_key": "[Error: 400 INVALID_ARGUMENT. {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.', 'status': 'INVALID_ARGUMENT', 'details': [{'reason': 'API_KEY_INVALID'}]}}]",
    "rate_limited": "[Error: API failed after 3 retries. Last error: 429 RESOURCE_EXHAUSTED. {'error': {'code': 429, 'message': 'You exceeded your current quota.'}}]",
    "timeout": "[Error: Timeout after 30s]",
    "no_key": "[Error: Gemini not initialized. Check API key.]",
    "offline": "[Error: [Errno 11001] getaddrinfo failed]",
    "service_error": "[Error: 503 UNAVAILABLE. {'error': {'code': 503, 'message': 'The model is overloaded.'}}]",
    "unknown": "[Error: something odd happened]",
}


def test_model_errors_become_plain_explanations():
    from api.model_errors import describe_model_error, redact

    for kind, raw in RAW_ERRORS.items():
        d = describe_model_error(raw, "gemma-3-27b-it")
        assert d["kind"] == kind, (kind, d)
        assert d["title"] and d["detail"] and d["fix"]
        # Nothing from the raw error is passed through.
        for fragment in ("{", "NOT_FOUND", "INVALID_ARGUMENT", "Errno", "v1beta", "[Error"):
            assert fragment not in " ".join(d.values()), (kind, fragment)
    assert "gemma-3-27b-it" in describe_model_error(RAW_ERRORS["model_unavailable"], "gemma-3-27b-it")["detail"]
    assert "AIza" not in redact("bad key AIzaSyA1234567890abcdefghijklmnopqrstu was sent")


class _FailingClient(_FakeClient):
    def __init__(self, raw):
        super().__init__()
        self.raw = raw

    def send_with_context(self, *a, **k):
        return self.raw


def test_cached_answer_is_flagged_with_a_plain_reason():
    client, _ = _client()
    api_app._runner = AgentRunner(_FailingClient(RAW_ERRORS["model_unavailable"]))
    res = client.post("/api/agents/egress_validator/run", json={"plan_id": "example_office"})
    result = json.loads(res.text.splitlines()[-1])
    # A saved answer exists for the example office: the run succeeds, flagged as cached.
    assert result["success"] and result["cached"] is True
    assert result["model_issue"]["kind"] == "model_unavailable"
    assert "NOT_FOUND" not in res.text and "v1beta" not in res.text
    # Findings still come from the tools, measured now.
    assert "V001" in {v["id"] for v in result["violations"]}


def test_without_saved_answer_the_tools_write_the_report():
    client, _ = _client()
    api_app._runner = AgentRunner(_FailingClient(RAW_ERRORS["service_error"]))
    added = client.post("/api/plans", json={"filename": "x.json", "content": _office_json(name="Unseen Plan")}).json()
    res = client.post("/api/agents/egress_validator/run", json={"plan_id": added["id"]})
    result = json.loads(res.text.splitlines()[-1])
    # No saved answer exists for this plan, but the tools ran: the app reports what they measured.
    assert result["success"] is True and result["answer_source"] == "tools" and result["cached"] is False
    assert result["model_issue"]["kind"] == "service_error"
    report = result["response"]
    assert "report from the tool results" in report and "isn't the agent's own analysis" in report
    assert "**FAIL**" in report and "V001" in report and "Open Office A (R2)" in report
    assert "| Server Room (R4) | 52.9 m |" in report
    assert result["session_id"] is None  # follow-ups need the model
    assert "UNAVAILABLE" not in res.text


def test_compliant_plan_tools_report_says_it_passes(tmp_path):
    client, _ = _client()
    api_app._runner = AgentRunner(_FailingClient(RAW_ERRORS["service_error"]))
    api_app._runner.cache = ResponseCache(str(tmp_path))  # no saved answers
    res = client.post("/api/agents/egress_validator/run", json={"plan_id": "example_compliant"})
    result = json.loads(res.text.splitlines()[-1])
    assert result["success"] and result["answer_source"] == "tools" and result["violations"] == []
    assert "**PASS**, compliance score 100.0/100" in result["response"]
    assert "The tools found nothing that breaks P118." in result["response"]


def test_agent_without_tools_still_fails_plainly():
    client, _ = _client()
    api_app._runner = AgentRunner(_FailingClient(RAW_ERRORS["bad_key"]))
    body = _new_agent(tools=[])
    client.post("/api/agents", json=body)
    res = client.post("/api/agents/door_width_auditor/run", json={"plan_id": "example_compliant"})
    result = json.loads(res.text.splitlines()[-1])
    assert result["success"] is False and result["response"] == ""
    assert result["error"].startswith("The API key was refused.")
    assert "INVALID_ARGUMENT" not in res.text

def test_failed_plain_prompt_returns_a_plain_explanation_not_the_raw_error():
    client, fake = _client()
    fake.send_with_template = lambda *a, **k: "[Error: 429 RESOURCE_EXHAUSTED key=AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE12]"
    ran = client.post("/api/templates/v1_check_egress/run", json={"data": "Office, one exit."}).json()
    assert ran["failed"] is True and ran["response"] == ""
    assert ran["model_issue"]["kind"] == "rate_limited"
    assert "AIza" not in json.dumps(ran)


# ── Known bugs (strict xfail: fixing the bug turns the suite red until the marker is removed) ──

def test_one_problem_is_reported_once():
    client, _ = _client()
    box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    plan = {
        "name": "Doorless store",
        "rooms": [
            {"id": "R1", "name": "Office A", "polygon": box(2, 2, 7, 7), "area": 25, "occupancy": 5},
            {"id": "R3", "name": "Store", "polygon": box(16, 2, 19, 7), "area": 15, "occupancy": 2},
        ],
        "corridors": [{"id": "C1", "name": "Corridor", "polygon": box(0, 0, 20, 2), "length": 20, "width": 1.8}],
        "doors": [{"id": "D1", "connects": ["R1", "C1"], "width": 1.0, "position": [4.5, 2]}],
        "exits": [{"id": "E1", "room_id": "C1", "width": 1.2, "position": [0, 1]}],
    }
    added = client.post("/api/plans", json={"filename": "doorless.json", "content": json.dumps(plan)}).json()
    _, result = _run(client, "egress_validator", plan_id=added["id"])
    # The store has no door: one critical problem, whichever tool reports it.
    store = [v for v in result["violations"] if v["location"] == "R3" and v["severity"] == "critical"]
    assert len(store) == 1, [v["rule"] for v in store]


def test_plain_prompt_saved_answer_is_flagged_when_the_model_fails():
    client, _ = _client()

    class _DownModel(GeminiClient):
        def send_prompt(self, *a, **k):
            return "[Error: 503 UNAVAILABLE]"

    api_app._runner = AgentRunner(_DownModel())
    with open(os.path.join(api_app.PLANS_DIR, "example_office.json"), "r", encoding="utf-8") as f:
        office = json.dumps(json.load(f), indent=2)  # the form its saved answers were recorded under
    ran = client.post("/api/templates/v1_check_egress/run", json={"data": office}).json()
    assert ran["response"]  # the saved answer is shown...
    assert ran.get("saved") is True  # ...and labelled as saved
