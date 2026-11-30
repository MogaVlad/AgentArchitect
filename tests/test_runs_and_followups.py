"""Stopping runs, follow-up sessions and custom agents' inputs (audit B1-B5, U3). Offline: the model is faked."""
import asyncio
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api.app as api_app
from engine.runner import AgentRunner, RunCancelled
from llm.gemini_client import GeminiClient
from models.agent_definition import AgentDefinition, AgentInput
from tests.test_api import _client, _new_agent, _run


# ── B1: Stop stops the work on the server ──

class _RecordingModel:
    def __init__(self):
        self.calls = 0

    def send_with_context(self, *a, **k):
        self.calls += 1
        return "Report."


def test_stop_skips_the_remaining_tools_and_the_model():
    model = _RecordingModel()
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    with open("data/floor_plans/example_office.json", encoding="utf-8") as f:
        inputs = {"parsed_plan": f.read()}
    tools_started = []

    def status(message):
        if tools_started:  # Stop was pressed while the first tool ran
            raise RunCancelled()
        if message.startswith("Running tool:"):
            tools_started.append(message)

    with pytest.raises(RunCancelled):
        AgentRunner(model).run_agent(agent, inputs, status_callback=status)
    assert len(tools_started) == 1 and len(agent.tools) > 1
    assert model.calls == 0


def test_stop_ends_retries_and_backup_models():
    client = GeminiClient()
    sent = []

    class _Chat:
        def send_message(self, message):
            sent.append(message)
            raise RuntimeError("503 UNAVAILABLE")  # transient: would be retried, then backup models

    class _Chats:
        def create(self, model, config, history):
            return _Chat()

    client._initialized = True
    client._client = type("FakeGenai", (), {"chats": _Chats()})()

    def stopped(message):
        raise RunCancelled()

    started = time.monotonic()
    with pytest.raises(RunCancelled):
        client.send_with_context("system", "question", status_callback=stopped)
    assert len(sent) == 1  # no retry, no backup model
    assert time.monotonic() - started < 1  # and no waiting before a retry


def test_leaving_the_stream_stops_the_run():
    _client()
    stopped = threading.Event()

    class _SlowRunner:
        """Stands in for the runner: reports progress until it is told to stop."""
        client = None

        def run_agent(self, agent, inputs, status_callback=None):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    status_callback("Running tool: p118_validator...")
                except RunCancelled:
                    stopped.set()
                    raise
                time.sleep(0.05)
            raise AssertionError("the run was never stopped")

    api_app._runner = _SlowRunner()

    async def post_then_leave():
        # Drives the app the way a server does, so the browser can leave mid-stream (TestClient can't).
        first_line = asyncio.Event()
        body = [{"type": "http.request", "body": b'{"plan_id": "example_office"}', "more_body": False}]

        async def receive():
            if body:
                return body.pop(0)
            await first_line.wait()  # the user presses Stop once the run has started
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body" and message.get("body"):
                first_line.set()

        path = "/api/agents/egress_validator/run"
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
            "method": "POST", "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "",
            # Host is checked outside the online demo, as a real server would send it.
            "query_string": b"", "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
            "client": ("testclient", 1), "server": ("testserver", 80),
        }
        await asyncio.wait_for(api_app.app(scope, receive, send), 5)

    asyncio.run(post_then_leave())
    assert stopped.wait(5)


# ── B2: follow-up sessions are bounded ──

def test_only_the_newest_sessions_are_kept():
    _client()
    ids = [api_app._new_session(object()) for _ in range(api_app.MAX_SESSIONS + 1)]
    assert len(api_app._sessions) == api_app.MAX_SESSIONS
    assert ids[0] not in api_app._sessions and ids[-1] in api_app._sessions


# ── B3: custom agents' inputs ──

def test_new_agents_only_take_inputs_the_app_can_fill():
    client, _ = _client()
    for kind in ("number", "boolean", "image"):
        res = client.post("/api/agents", json=_new_agent(inputs=[{"name": "x", "type": kind}]))
        assert res.status_code == 400 and "Use json or string" in res.json()["detail"], kind
    optional = {"name": "notes", "type": "string", "description": "", "required": False}
    res = client.post("/api/agents", json=_new_agent(inputs=[optional]))
    assert res.status_code == 200, res.text
    assert res.json()["inputs"][0]["required"] is False  # saved and loaded back


def test_agent_files_with_other_input_types_still_load():
    agent = AgentDefinition.from_dict({"id": "a", "name": "A", "goal": "g", "inputs": [{"name": "photo", "type": "image"}]})
    assert agent.inputs == [AgentInput(name="photo", type="image", description="", required=True)]


# ── B4, B5: saved and failed follow-ups, and Retry ──

class _FollowupsDown:
    """The first run works; follow-ups fail until `up` is set."""

    def __init__(self):
        self.up = False

    def send_with_context(self, system_prompt, user_message, history=None, status_callback=None, timeout_seconds=None):
        if history and not self.up:
            return "[Error: 503 UNAVAILABLE]"
        return "Live answer."

    def send_prompt(self, *a, **k):
        return "YES"


def test_saved_and_failed_followups_are_flagged_and_failed_ones_can_be_retried():
    client, _ = _client()
    model = _FollowupsDown()
    api_app._runner = AgentRunner(model)
    _, result = _run(client, "egress_validator", plan_id="example_office")
    sid = result["session_id"]
    ask = lambda q: client.post(f"/api/sessions/{sid}/messages", json={"message": q}).json()

    # A saved answer exists for this question on the example office: shown, and labelled as saved.
    saved = ask("Which violation is the most critical and why?")
    assert saved["saved"] is True and saved["failed"] is False and saved["reply"]
    assert saved["model_issue"]["kind"] == "service_error" and saved["turns_left"] == 9

    # No saved answer: a failure with a plain reason, which doesn't use up a turn.
    failed = ask("Could the stair doors swing outward instead?")
    assert failed["failed"] is True and failed["reply"] == "" and failed["turns_left"] == 9
    assert failed["model_issue"]["kind"] == "service_error"
    assert "UNAVAILABLE" not in json.dumps(failed)

    model.up = True
    retried = client.post(f"/api/sessions/{sid}/retry").json()
    assert retried == {"reply": "Live answer.", "turns_left": 8, "saved": False, "failed": False, "model_issue": None}
    conv = api_app._sessions[sid]["conversation"]
    assert [m.content for m in conv.history if m.role == "user"] == [
        "Which violation is the most critical and why?", "Could the stair doors swing outward instead?",
    ]
