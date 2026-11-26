"""HTTP API over the AgentArchitect engine, used by the React UI in web/.

Run from the project root:
    python -m uvicorn api.app:app --port 8000

If web/dist exists (after `npm run build` in web/), the UI is served at /.
"""
import json
import math
import os
import queue
import re
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
from engine.conversation import ConversationManager
from engine.prompt_builder import PromptBuilder
from engine.runner import AgentRunner
from models.agent_definition import AgentDefinition
from tools.registry import ToolRegistry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.join(ROOT, config.AGENTS_DIR)
USER_AGENTS_DIR = os.path.join(ROOT, config.USER_AGENTS_DIR)
PLANS_DIR = os.path.join(ROOT, config.FLOOR_PLANS_DIR)
WEB_DIST = os.path.join(ROOT, "web", "dist")

# Order in which the built-in agents form the review pipeline.
PIPELINE = ["floor_plan_parser", "egress_validator", "evacuation_diagnoser", "exit_placement_advisor"]

app = FastAPI(title="AgentArchitect API")
_runner: Optional[AgentRunner] = None
_sessions: Dict[str, Dict[str, Any]] = {}


def runner() -> AgentRunner:
    global _runner
    if _runner is None:
        _runner = AgentRunner()
    return _runner


# ── Agents ──────────────────────────────────────────────────────────

def _load_agents() -> List[Dict[str, Any]]:
    agents = []
    for directory, builtin in ((AGENTS_DIR, True), (USER_AGENTS_DIR, False)):
        for agent in AgentDefinition.load_all_from_directory(directory):
            data = agent.to_dict()
            data["builtin"] = builtin
            data["pipeline_step"] = PIPELINE.index(agent.id) + 1 if agent.id in PIPELINE else None
            agents.append(data)
    agents.sort(key=lambda a: (a["pipeline_step"] is None, a["pipeline_step"] or 0, a["name"]))
    return agents


def _get_agent(agent_id: str) -> AgentDefinition:
    for a in _load_agents():
        if a["id"] == agent_id:
            return AgentDefinition.from_dict(a)
    raise HTTPException(404, f"No agent with id '{agent_id}'")


@app.get("/api/agents")
def list_agents():
    return _load_agents()


# ── Floor plans ─────────────────────────────────────────────────────

def _plan_path(plan_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", plan_id):
        raise HTTPException(400, "Invalid plan id")
    path = os.path.join(PLANS_DIR, f"{plan_id}.json")
    if not os.path.isfile(path):
        raise HTTPException(404, f"No floor plan '{plan_id}'")
    return path


def _read_plan(plan_id: str) -> Dict[str, Any]:
    with open(_plan_path(plan_id), "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/plans")
def list_plans():
    plans = []
    for fname in sorted(os.listdir(PLANS_DIR)):
        if fname.endswith(".json"):
            plan_id = fname[:-5]
            data = _read_plan(plan_id)
            plans.append({
                "id": plan_id,
                "name": data.get("name", plan_id),
                "rooms": len(data.get("rooms", [])),
                "occupancy": sum(r.get("occupancy", 0) for r in data.get("rooms", [])),
            })
    return plans


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str):
    plan = _read_plan(plan_id)
    try:
        raw = ToolRegistry().get_tool("pathfinding")(plan)
    except Exception:
        raw = {}
    # Unreachable rooms come back as infinity, which JSON can't carry: send null.
    distances = {k: (v if isinstance(v, (int, float)) and math.isfinite(v) else None) for k, v in raw.items()}
    return {"id": plan_id, "plan": plan, "travel_distances": distances}


# ── Running agents ──────────────────────────────────────────────────

def _is_violation_list(obj: Any) -> bool:
    return (isinstance(obj, list) and bool(obj) and isinstance(obj[0], dict)
            and ("rule" in obj[0] or "severity" in obj[0]))


def _collect_violations(payload: Any, out: List[dict]) -> None:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, ValueError):
            for block in re.findall(r"```(?:json)?\s*([\s\S]*?)\s*```", payload, re.IGNORECASE):
                _collect_violations(block.strip(), out)
            return
    if _is_violation_list(payload):
        out.extend(v for v in payload if isinstance(v, dict))
    elif isinstance(payload, dict):
        for value in payload.values():
            _collect_violations(value, out)


def extract_violations(
    tool_results: Dict[str, Any], outputs: Dict[str, Any], given: Optional[List[dict]] = None,
) -> List[dict]:
    """Findings for the UI, most trustworthy source first: the tools' own output,
    then findings handed in from an earlier agent, then the model's JSON."""
    found: List[dict] = []
    for value in tool_results.values():
        _collect_violations(value, found)
    if not found and given:
        found = [v for v in given if isinstance(v, dict)]
    if not found:
        for key, value in outputs.items():
            if key != "response":
                _collect_violations(value, found)
    seen, unique = set(), []
    for v in found:
        key = (v.get("id"), v.get("rule"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(v)
    order = {"critical": 0, "major": 1, "minor": 2, "info": 3}
    unique.sort(key=lambda v: order.get(str(v.get("severity", "")).lower(), 9))
    return unique


def _finite(value: Any) -> Any:
    """Replace inf/nan (e.g. an unreachable room's travel distance) with None for valid JSON."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_finite(v) for v in value]
    return value


class RunRequest(BaseModel):
    plan_id: str
    violations: Optional[List[dict]] = None


def _build_inputs(agent: AgentDefinition, req: RunRequest) -> Dict[str, str]:
    plan_text = json.dumps(_read_plan(req.plan_id), ensure_ascii=False)
    inputs: Dict[str, str] = {}
    for inp in agent.inputs:
        name = inp.name.lower()
        if "violation" in name:
            inputs[inp.name] = json.dumps(req.violations or [], ensure_ascii=False)
        elif "plan" in name or inp.type in ("json", "file", "string"):
            inputs[inp.name] = plan_text
    return inputs


@app.post("/api/agents/{agent_id}/run")
def run_agent(agent_id: str, req: RunRequest):
    """Streams NDJSON events: {"type":"status"} ... then one {"type":"result"}."""
    agent = _get_agent(agent_id)
    inputs = _build_inputs(agent, req)
    events: "queue.Queue[Optional[dict]]" = queue.Queue()

    def work():
        try:
            result = runner().run_agent(
                agent, inputs, status_callback=lambda m: events.put({"type": "status", "message": m}),
            )
            violations = extract_violations(result.tool_results, result.outputs, req.violations)
            payload: Dict[str, Any] = {
                "type": "result",
                "success": result.success,
                "error": result.error,
                "response": result.explanation,
                "outputs": {k: v for k, v in result.outputs.items() if k != "response"},
                "violations": violations,
                # Score and pass/fail come from the engine's metrics tool, never from the model.
                "metrics": ToolRegistry().get_tool("metrics")({"violations": violations}),
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "tools": list(result.tool_results.keys()),
                "session_id": None,
            }
            if result.success and agent.conversational:
                conv = ConversationManager(agent, runner().client)
                conv.initialize(
                    PromptBuilder.build_system_prompt(agent, result.tool_results),
                    result.explanation, result.tool_results, inputs,
                )
                session_id = uuid.uuid4().hex
                _sessions[session_id] = {"conversation": conv}
                payload["session_id"] = session_id
            events.put(payload)
        except Exception as e:  # surface engine failures to the UI
            events.put({"type": "result", "success": False, "error": str(e), "response": "",
                        "outputs": {}, "violations": [], "metrics": None,
                        "finished_at": datetime.now(timezone.utc).isoformat(),
                        "tools": [], "session_id": None})
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while True:
            event = events.get()
            if event is None:
                break
            yield json.dumps(_finite(event), ensure_ascii=False, default=str) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


class MessageRequest(BaseModel):
    message: str


def _session(session_id: str) -> ConversationManager:
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, "This conversation has expired. Run the agent again to continue.")
    return session["conversation"]


@app.post("/api/sessions/{session_id}/messages")
def send_message(session_id: str, req: MessageRequest):
    conv = _session(session_id)
    text = req.message.strip()
    if not text:
        raise HTTPException(400, "Message is empty")
    reply = conv.followup(text)
    return {"reply": reply, "turns_left": max(0, conv.MAX_TURNS - conv.turn_count)}


@app.post("/api/sessions/{session_id}/retry")
def retry_message(session_id: str):
    conv = _session(session_id)
    reply = conv.retry_last_followup()
    if reply is None:
        raise HTTPException(400, "There is no message to retry")
    return {"reply": reply, "turns_left": max(0, conv.MAX_TURNS - conv.turn_count)}


# ── Built UI ────────────────────────────────────────────────────────

if os.path.isdir(WEB_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(WEB_DIST, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        candidate = os.path.join(WEB_DIST, path)
        if path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(WEB_DIST, "index.html"))
