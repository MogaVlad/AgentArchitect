"""HTTP API over the AgentArchitect engine, used by the React UI in web/.

Run from the project root:
    python -m uvicorn api.app:app --port 8000

If web/dist exists (after `npm run build` in web/), the UI is served at /.
"""
import asyncio
import json
import math
import os
import queue
import re
import threading
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
from engine.conversation import ConversationManager
from engine.prompt_builder import PromptBuilder, validate_domain_relevance
from engine.runner import AgentRunner, RunCancelled
from models.agent_definition import AgentDefinition
from tools.registry import ToolRegistry
from api.plans import PlanError, PlanStore, validate_plan
from api.sources import SourceError, SourceStore
from api.model_errors import describe_model_error, redact
from api.tool_report import build_tool_report
from llm.gemini_client import GeminiClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.join(ROOT, config.AGENTS_DIR)
USER_AGENTS_DIR = os.path.join(ROOT, config.USER_AGENTS_DIR)
PLANS_DIR = os.path.join(ROOT, config.FLOOR_PLANS_DIR)
USER_PLANS_DIR = os.path.join(ROOT, "user_plans")
USER_SOURCES_DIR = os.path.join(ROOT, "user_sources")
WEB_DIST = os.path.join(ROOT, "web", "dist")

# Order in which the built-in agents form the review pipeline.
PIPELINE = ["floor_plan_parser", "egress_validator", "evacuation_diagnoser", "exit_placement_advisor"]

app = FastAPI(title="AgentArchitect API")
if not config.DEMO_MODE:
    # The local server answers only to its own names, so a website that points its
    # domain at 127.0.0.1 (DNS rebinding) can't use it. "testserver" is the Host that
    # FastAPI's TestClient sends. The online demo is served on Vercel's own domains.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])
_runner: Optional[AgentRunner] = None
_sessions: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
store = PlanStore(PLANS_DIR, USER_PLANS_DIR)
# Online demo: nothing is written to disk, and without an API key the model is never called.
DEMO = config.DEMO_MODE
MODEL_ON = not DEMO or bool(config.GEMINI_API_KEY)
DEMO_READ_ONLY = "This isn't available in the online demo. Download the app to use your own plans, drawings and agents."
# In the demo, the example plans double as read-only drawings for the Floor Plan Parser.
sources = SourceStore(PLANS_DIR if DEMO else USER_SOURCES_DIR)


def _writable() -> None:
    """Refuse changes in the online demo (its disk is read-only and shared by every visitor)."""
    if DEMO:
        raise HTTPException(403, DEMO_READ_ONLY)


def runner() -> AgentRunner:
    global _runner
    if _runner is None:
        _runner = AgentRunner(summarize=findings_summary)
        _runner.use_model = MODEL_ON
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


@app.get("/api/info")
def info():
    """What this server allows: the UI hides what the online demo can't do."""
    return {"demo": DEMO, "model": MODEL_ON, "follow_ups": not DEMO}


@app.get("/api/agents")
def list_agents():
    return _load_agents()


@app.get("/api/tools")
def list_tools():
    reg = ToolRegistry()
    out = []
    for key in reg.list_tool_names():
        info = reg.get_tool_info(key)
        out.append({"id": key, "name": info.name, "description": info.description})
    return out


# The input types new agents can have: the ones _build_inputs fills (with the plan, or the
# validator's findings). Agent files with other types still load; those inputs stay empty.
INPUT_TYPES = ["string", "json"]
OUTPUT_TYPES = ["string", "number", "boolean", "array", "object", "json", "text"]


class AgentField(BaseModel):
    name: str
    type: str
    description: str = ""
    required: bool = True


class NewAgentRequest(BaseModel):
    name: str
    category: str = "Custom"
    goal: str
    conversation_guidelines: str
    inputs: List[AgentField]
    constraints: List[str] = []
    outputs: List[AgentField] = []
    tools: List[str] = []


def _agent_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:60]


@app.post("/api/agents")
def create_agent(req: NewAgentRequest):
    _writable()
    """Save a user-built agent to user_agents/, with the desktop builder's checks."""
    name = req.name.strip()
    goal = req.goal.strip()
    instructions = req.conversation_guidelines.strip()
    inputs = [i for i in req.inputs if i.name.strip()]
    outputs = [o for o in req.outputs if o.name.strip()]
    constraints = [c.strip() for c in req.constraints if c.strip()]
    errors = []
    if not name:
        errors.append("Give the agent a name.")
    if not goal:
        errors.append("Describe what the agent does.")
    if not instructions:
        errors.append("Write the instructions for the model.")
    if not inputs:
        errors.append("Add at least one input.")
    for i in inputs:
        if i.type not in INPUT_TYPES:
            errors.append(f"Input \"{i.name}\" has an unknown type \"{i.type}\". Use json or string: "
                          "the app fills those with the floor plan or the findings.")
    for o in outputs:
        if o.type not in OUTPUT_TYPES:
            errors.append(f"Output \"{o.name}\" has an unknown type \"{o.type}\".")
    known = set(ToolRegistry().list_tool_names())
    for t in req.tools:
        if t not in known:
            errors.append(f"There is no tool called \"{t}\".")
    agent_id = _agent_slug(name)
    if name and not agent_id:
        errors.append("Use letters or numbers in the name.")
    if agent_id and any(a["id"] == agent_id for a in _load_agents()):
        errors.append(f"An agent called \"{name}\" already exists. Choose another name.")
    if name and goal and not errors:
        ok, reason = validate_domain_relevance(name, goal, constraints)
        if not ok:
            errors.append(reason)
    if errors:
        raise HTTPException(400, " ".join(errors))

    data = {
        "id": agent_id,
        "name": name,
        "category": req.category.strip() or "Custom",
        "goal": goal,
        "conversation_guidelines": instructions,
        "inputs": [{"name": i.name.strip(), "type": i.type, "description": i.description.strip(), "required": i.required}
                   for i in inputs],
        "constraints": constraints,
        "outputs": [{"name": o.name.strip(), "type": o.type, "description": o.description.strip()} for o in outputs],
        "tools": list(dict.fromkeys(req.tools)),
        "conversational": True,
    }
    os.makedirs(USER_AGENTS_DIR, exist_ok=True)
    with open(os.path.join(USER_AGENTS_DIR, f"{agent_id}.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    return next(a for a in _load_agents() if a["id"] == agent_id)


@app.delete("/api/agents/{agent_id}")
def delete_agent(agent_id: str):
    _writable()
    """Delete an agent the user built. Built-in agents can't be deleted."""
    for directory in (USER_AGENTS_DIR,):
        if not os.path.isdir(directory):
            continue
        for fname in os.listdir(directory):
            if not fname.endswith(".json"):
                continue
            path = os.path.join(directory, fname)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    found = json.load(f).get("id") == agent_id
            except (OSError, json.JSONDecodeError):
                continue
            if found:
                # Removed after the file is closed (Windows can't delete an open file).
                os.remove(path)
                return {"result": "deleted"}
    if any(a["id"] == agent_id for a in _load_agents()):
        raise HTTPException(400, "Built-in agents can't be deleted.")
    raise HTTPException(404, f"No agent with id '{agent_id}'")


# ── Floor plans ─────────────────────────────────────────────────────

def _read_plan(plan_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", plan_id):
        raise HTTPException(400, "Invalid plan id")
    data = store.read(plan_id)
    if data is None:
        raise HTTPException(404, f"No floor plan '{plan_id}'")
    return data


@app.get("/api/plans")
def list_plans():
    return store.list()


class AddPlanRequest(BaseModel):
    filename: str
    content: str


@app.post("/api/plans")
def add_plan(req: AddPlanRequest):
    _writable()
    """Copy a floor plan JSON chosen by the user into user_plans/."""
    if not req.filename.lower().endswith(".json"):
        raise HTTPException(
            400,
            "Only floor plan JSON files can be added here. Add drawings (DXF, PDF, images) "
            "through the Floor Plan Parser, which converts them into a floor plan.",
        )
    try:
        return store.add(req.filename, req.content)
    except PlanError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/plans/{plan_id}")
def remove_plan(plan_id: str):
    _writable()
    """Delete a plan the user added (its copy only), or hide an example plan."""
    try:
        return {"result": store.remove(plan_id)}
    except KeyError:
        raise HTTPException(404, f"No floor plan '{plan_id}'")


@app.post("/api/plans/restore-examples")
def restore_examples():
    _writable()
    store.restore_examples()
    return store.list()


def _distances(plan: Dict[str, Any]) -> Dict[str, Optional[float]]:
    try:
        raw = ToolRegistry().get_tool("pathfinding")(plan)
    except Exception:
        raw = {}
    # Unreachable rooms come back as infinity, which JSON can't carry: send null.
    return {k: (v if isinstance(v, (int, float)) and math.isfinite(v) else None) for k, v in raw.items()}


@app.get("/api/plans/{plan_id}")
def get_plan(plan_id: str):
    plan = _read_plan(plan_id)
    return {"id": plan_id, "plan": plan, "travel_distances": _distances(plan)}


class PreviewRequest(BaseModel):
    plan: Dict[str, Any]


@app.post("/api/plans/preview")
def preview_plan(req: PreviewRequest):
    """Check a plan that isn't saved yet (e.g. parser output) and measure its travel distances."""
    try:
        validate_plan(req.plan)
    except PlanError as e:
        return {"valid": False, "error": str(e), "travel_distances": {}}
    return {"valid": True, "error": None, "travel_distances": _distances(req.plan)}


# ── Drawings for the Floor Plan Parser ─────────────────────────────

@app.get("/api/sources")
def list_sources():
    return {"sources": sources.list()}


class AddSourceRequest(BaseModel):
    filename: str
    data_base64: str


@app.post("/api/sources")
def add_source(req: AddSourceRequest):
    _writable()
    """Copy a drawing chosen by the user into user_sources/."""
    try:
        return sources.add(req.filename, req.data_base64)
    except SourceError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/sources/{source_id}")
def remove_source(source_id: str):
    _writable()
    """Delete the app's copy of a drawing; the user's original file is untouched."""
    try:
        sources.remove(source_id)
    except KeyError:
        raise HTTPException(404, f"No drawing '{source_id}'")
    return {"result": "deleted"}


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
    """Findings for the UI: the tools' own output plus the findings handed in from an earlier
    agent, or the model's JSON when there are none. An agent that runs fewer tools than the
    Egress Validator keeps its findings this way, so the score stays the same along the pipeline."""
    found: List[dict] = []
    for value in tool_results.values():
        _collect_violations(value, found)
    found.extend(v for v in given or [] if isinstance(v, dict))
    if not found:
        for key, value in outputs.items():
            if key != "response":
                _collect_violations(value, found)
    return _merge_violations(found)


_SEVERITY = {"critical": 0, "major": 1, "minor": 2, "info": 3}
# "People in this room can't get out", as each tool words it. Best first: no door at all says why.
_NO_WAY_OUT = ("anomaly_no_doors", "blocked_room", "travel_distance")


def _no_way_out(v: dict) -> bool:
    if v.get("rule") == "travel_distance":  # only when there was no route to measure
        m = v.get("measured_value")
        return not (isinstance(m, (int, float)) and math.isfinite(m))
    return v.get("rule") in _NO_WAY_OUT


def _rank(v: dict) -> tuple:
    """Lower wins: the most severe, then the preferred wording, then the one with measured values."""
    return (
        _SEVERITY.get(str(v.get("severity", "")).lower(), 9),
        _NO_WAY_OUT.index(v.get("rule")) if _no_way_out(v) else 0,
        -sum(v.get(k) is not None for k in ("measured_value", "threshold_value")),
    )


def _merge_violations(found: List[dict]) -> List[dict]:
    """One finding per problem, so the score counts each problem once. Exact repeats
    (same id and rule) go first; then one finding per (rule, location), and one per room
    that can't reach an exit, whichever tools reported it. Most severe first."""
    seen, slot, unique = set(), {}, []
    for v in found:
        key = (v.get("id"), v.get("rule"))
        if key in seen:
            continue
        seen.add(key)
        loc = v.get("location")
        if not loc:  # nothing to match it on
            unique.append(v)
            continue
        same = ("no_way_out" if _no_way_out(v) else str(v.get("rule")), str(loc))
        if same not in slot:
            slot[same] = len(unique)
            unique.append(v)
        elif _rank(v) < _rank(unique[slot[same]]):
            unique[slot[same]] = v
    unique.sort(key=lambda v: _SEVERITY.get(str(v.get("severity", "")).lower(), 9))
    return unique


def findings_summary(tool_results: Dict[str, str], inputs: Dict[str, str]) -> str:
    """The totals the page shows next to the report, for the model to repeat. The raw tool output
    has duplicates, so a model that counts it itself ends up with other numbers."""
    given = next((v for k, v in inputs.items() if "violation" in k.lower()), None)
    if given is None and not {"p118_validator", "structural_checker", "exit_load"} & tool_results.keys():
        return ""  # not an agent that reports findings
    try:
        given = json.loads(given or "[]")
    except (TypeError, ValueError):
        given = []
    found = extract_violations(tool_results, {}, given if isinstance(given, list) else [])
    m = ToolRegistry().get_tool("metrics")({"violations": found})
    lines = [f"  - {v.get('id')} ({v.get('severity')}): {v.get('rule')} at {v.get('location')}" for v in found]
    return "\n".join([
        "", "",
        "FINAL FINDINGS — the engineer sees these totals next to your report. Use exactly these findings "
        "and numbers; never count the raw tool results yourself, because they contain duplicates.",
        f"  Status: {m['pass_fail']}. Compliance score: {m['compliance_score']}/100. Total: {m['total_violations']} "
        f"(critical {m['critical_count']}, major {m['major_count']}, minor {m['minor_count']}, info {m['info_count']}).",
        *lines,
        "Write plain Markdown. Don't use LaTeX or $...$ for numbers, units or symbols.",
    ])


def left_out_note(violations: List[Dict[str, Any]], outputs: Dict[str, Any]) -> str:
    """A line naming the findings a report with fix proposals forgot: neither resolved by a
    proposal nor listed as unaddressed. The model can miss one, so the app checks."""
    if not {"fix_proposals", "unaddressed_findings"} <= outputs.keys():
        return ""
    proposals, unaddressed = outputs["fix_proposals"], outputs["unaddressed_findings"]
    named = set()
    for p in proposals if isinstance(proposals, list) else []:
        resolves = p.get("resolves") if isinstance(p, dict) else None
        named |= {str(x) for x in (resolves if isinstance(resolves, list) else [resolves])}
    for x in unaddressed if isinstance(unaddressed, list) else []:
        named.add(str(x.get("id")) if isinstance(x, dict) else str(x))
    # The model names a finding by its ID or the way the tools do ("travel_distance at R2").
    left_out = [v for v in violations
                if not {str(v.get("id")), f"{v.get('rule')} at {v.get('location')}"} & named]
    if not left_out:
        return ""
    lines = [f"- **{v.get('id')}** {v.get('description') or v.get('rule')}" for v in left_out]
    return "\n\n---\n\n**Not covered in this report** (added by AgentArchitect, not by the AI):\n\n" + "\n".join(lines)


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
    plan_id: Optional[str] = None
    source_id: Optional[str] = None
    violations: Optional[List[dict]] = None


def _build_inputs(agent: AgentDefinition, req: RunRequest) -> Dict[str, str]:
    if req.source_id:
        # A drawing for the parser: tools get its path (DXF, images, PDF); a JSON
        # drawing is passed as text, as the desktop app did.
        path = sources.path(req.source_id)
        if not path:
            raise HTTPException(404, f"No drawing '{req.source_id}'")
        if path.lower().endswith(".json"):
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                value = f.read()
        else:
            value = path
        return {inp.name: value for inp in agent.inputs}
    if not req.plan_id:
        raise HTTPException(400, "Choose a floor plan (or, for the parser, a drawing) to run on.")
    plan_text = json.dumps(_read_plan(req.plan_id), ensure_ascii=False)
    inputs: Dict[str, str] = {}
    for inp in agent.inputs:
        name = inp.name.lower()
        if "violation" in name:
            inputs[inp.name] = json.dumps(req.violations or [], ensure_ascii=False)
        elif "plan" in name or inp.type in ("json", "file", "string"):
            inputs[inp.name] = plan_text
    return inputs


def _find_plan_dict(payload: Any) -> Optional[Dict[str, Any]]:
    """The first object that looks like a floor plan (has a rooms list), searching nested JSON."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, ValueError):
            return None
    if isinstance(payload, dict):
        if isinstance(payload.get("rooms"), list):
            return payload
        for value in payload.values():
            found = _find_plan_dict(value)
            if found:
                return found
    return None


def _building_facts(source_name: str) -> Dict[str, Any]:
    """What a JSON drawing says about the building. P118's limits depend on it, so it is copied
    from the file and never left to the model."""
    path = sources.path(source_name) if source_name.lower().endswith(".json") else None
    try:
        with open(path or "", "r", encoding="utf-8") as f:
            given = _find_plan_dict(json.load(f)) or {}
    except (OSError, ValueError):
        return {}
    return {k: given[k] for k in ("building_use", "fire_stability_level") if given.get(k)}


def extract_parsed_plan(
    tool_results: Dict[str, Any], outputs: Dict[str, Any], source_name: str,
) -> Dict[str, Any]:
    """The plan a parser run produced. The DXF parser's exact geometry wins over the
    model's JSON; a JSON drawing that is already a floor plan is the last resort (for
    example when the answer is a saved prose summary). The plan is validated; a generic
    name becomes the drawing's name."""
    plan, parsed_by = _find_plan_dict(tool_results.get("dxf_parser")), "dxf_parser"
    if not plan:
        plan, parsed_by = _find_plan_dict({k: v for k, v in outputs.items() if k != "response"}), "model"
    if not plan and source_name.lower().endswith(".json"):
        path = sources.path(source_name)
        if path:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    plan, parsed_by = _find_plan_dict(json.load(f)), "json"
            except (OSError, json.JSONDecodeError, ValueError):
                plan = None
    if not plan:
        return {"parsed_plan": None, "parsed_by": None, "parse_error": "The parser produced no floor plan."}
    plan = dict(plan)
    plan.update(_building_facts(source_name))
    if not str(plan.get("name") or "").strip() or plan.get("name") == "DXF Plan":
        plan["name"] = os.path.splitext(source_name)[0]
    try:
        validate_plan(plan)
    except PlanError as e:
        return {"parsed_plan": None, "parsed_by": parsed_by, "parse_error": str(e)}
    return {"parsed_plan": plan, "parsed_by": parsed_by, "parse_error": None}


@app.post("/api/agents/{agent_id}/run")
def run_agent(agent_id: str, req: RunRequest, request: Request):
    """Streams NDJSON events: {"type":"status"} ... then one {"type":"result"}.

    When the client goes away (Stop, or the page closed), the run stops before its next
    tool, model call, retry or backup model. A model request already sent may finish."""
    agent = _get_agent(agent_id)
    inputs = _build_inputs(agent, req)
    events: "queue.Queue[Optional[dict]]" = queue.Queue()
    cancel = threading.Event()

    def status(message: str) -> None:
        if cancel.is_set():
            raise RunCancelled()
        events.put({"type": "status", "message": message})

    def work():
        try:
            result = runner().run_agent(agent, inputs, status_callback=status)
            violations = extract_violations(result.tool_results, result.outputs, req.violations)
            # When the model failed, explain why in plain words. The raw error stays on the server.
            raw_model_error = result.fallback_reason or (
                result.error if result.error and result.error.startswith("[Error") else None
            )
            model_issue = describe_model_error(raw_model_error, GeminiClient.MODEL) if raw_model_error else None
            if raw_model_error and raw_model_error != AgentRunner.MODEL_OFF:
                print(f"[model error] {agent.id}: {redact(raw_model_error)}", flush=True)
            metrics = ToolRegistry().get_tool("metrics")({"violations": violations})
            parsed = extract_parsed_plan(result.tool_results, result.outputs, req.source_id) if req.source_id else {}

            # Where the written answer came from: the model, a saved demo answer, or (when the
            # model failed and nothing was saved) a report the app writes from the tool results.
            answer_source = "saved" if result.fallback_reason else "model"
            success, response, error = result.success, result.explanation, result.error
            if not result.success and model_issue and result.tool_results:
                plan = None
                if req.plan_id:
                    try:
                        plan = _read_plan(req.plan_id)
                    except HTTPException:
                        plan = None
                try:
                    distances = json.loads(result.tool_results.get("pathfinding", "null"))
                except (TypeError, ValueError):
                    distances = None
                extra = {}
                for name in ("exit_load", "route_redundancy", "room_schedule"):
                    try:
                        extra[name] = json.loads(result.tool_results.get(name, "null"))
                    except (TypeError, ValueError):
                        pass
                answer_source = "tools"
                success, error = True, None
                response = build_tool_report(
                    agent.name, violations, metrics, distances if isinstance(distances, dict) else None,
                    plan, parsed.get("parsed_plan"), extra,
                )
            elif not result.success and model_issue:
                error = f"{model_issue['title']}. {model_issue['detail']}"
                response = ""  # a failed run's "explanation" is the raw model error; it is never sent
            if result.success:
                note = left_out_note(violations, result.outputs)
                response += "" if note in response else note

            payload: Dict[str, Any] = {
                "type": "result",
                "success": success,
                "error": error,
                "answer_source": answer_source,
                # True when the written answer is a saved one recorded for the demo plans.
                "cached": answer_source == "saved",
                "model_issue": model_issue,
                "response": response,
                "outputs": {k: v for k, v in result.outputs.items() if k != "response"} if result.success else {},
                "violations": violations,
                # Score and pass/fail come from the engine's metrics tool, never from the model.
                "metrics": metrics,
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "tools": list(result.tool_results.keys()),
                "session_id": None,
            }
            payload.update(parsed)
            if result.success and agent.conversational and answer_source != "tools" and not DEMO:
                conv = ConversationManager(agent, runner().client)
                conv.initialize(
                    PromptBuilder.build_system_prompt(agent, result.tool_results),
                    result.explanation, result.tool_results, inputs,
                )
                payload["session_id"] = _new_session(conv)
            events.put(payload)
        except RunCancelled:
            print(f"[stopped] {agent_id}: the client left, so the run was stopped", flush=True)
        except Exception as e:  # engine failure: details to the server log, a plain message to the UI
            print(f"[engine error] {agent_id}: {redact(repr(e))}", flush=True)
            events.put({"type": "result", "success": False,
                        "error": "The agent stopped because of an internal error. The server's terminal shows the details.",
                        "cached": False, "model_issue": None, "response": "",
                        "outputs": {}, "violations": [], "metrics": None,
                        "finished_at": datetime.now(timezone.utc).isoformat(),
                        "tools": [], "session_id": None})
        finally:
            events.put(None)

    threading.Thread(target=work, daemon=True).start()

    async def stream():
        try:
            while True:
                try:
                    event = events.get_nowait()
                except queue.Empty:
                    # ponytail: polls the queue 10 times a second; an asyncio queue fed with
                    # call_soon_threadsafe would wake at once, if that delay ever matters.
                    if await request.is_disconnected():
                        return
                    await asyncio.sleep(0.1)
                    continue
                if event is None:
                    return
                yield json.dumps(_finite(event), ensure_ascii=False, default=str) + "\n"
        finally:
            # Also reached when the server notices the disconnect itself and cancels the stream.
            # After a finished run this changes nothing; otherwise the worker stops at its next step.
            cancel.set()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


class MessageRequest(BaseModel):
    message: str


MAX_SESSIONS = 100


def _new_session(conv: ConversationManager) -> str:
    """Keep a run's conversation for follow-ups; the oldest goes once there are MAX_SESSIONS."""
    session_id = uuid.uuid4().hex
    _sessions[session_id] = {"conversation": conv}
    # ponytail: sessions live in this one process's memory, so a restart (or another Vercel
    # instance) loses them. Upgrade path: stateless follow-ups, where the client sends the
    # history back with each message; planned together with bring-your-own-model.
    while len(_sessions) > MAX_SESSIONS:
        _sessions.popitem(last=False)
    return session_id


def _session(session_id: str) -> ConversationManager:
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, "This conversation has expired. Run the agent again to continue.")
    return session["conversation"]


def _reply(conv: ConversationManager, reply: str) -> Dict[str, Any]:
    """A follow-up's answer, saying plainly when it is a saved answer or when it failed.
    A failed exchange isn't kept and doesn't use up a turn; /retry sends it again."""
    body: Dict[str, Any] = {
        "reply": reply,
        "turns_left": max(0, conv.MAX_TURNS - conv.turn_count),
        "saved": conv.last_outcome == "saved",
        "failed": conv.last_outcome == "failed",
        "model_issue": None,
    }
    if conv.last_error:
        # The raw error stays in the server log (keys removed); the page gets a plain explanation.
        print(f"[model error] follow-up: {redact(conv.last_error)}", flush=True)
        body["model_issue"] = describe_model_error(conv.last_error, GeminiClient.MODEL)
    if body["failed"]:
        body["reply"] = ""
    return body


@app.post("/api/sessions/{session_id}/messages")
def send_message(session_id: str, req: MessageRequest):
    _writable()
    conv = _session(session_id)
    text = req.message.strip()
    if not text:
        raise HTTPException(400, "Message is empty")
    return _reply(conv, conv.followup(text))


@app.post("/api/sessions/{session_id}/retry")
def retry_message(session_id: str):
    _writable()
    conv = _session(session_id)
    reply = conv.retry_last_followup()
    if reply is None:
        raise HTTPException(400, "There is no message to retry")
    return _reply(conv, reply)


# ── Learning: plain prompt templates and how they compare to agents ─

PROMPTS_DIR = os.path.join(ROOT, config.PROMPTS_DIR)
COMPARISONS_FILE = os.path.join(ROOT, "data", "comparisons.json")


def _template_path(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name):
        raise HTTPException(400, "Invalid template name")
    path = os.path.join(PROMPTS_DIR, f"{name}.md")
    if not os.path.isfile(path):
        raise HTTPException(404, f"No prompt template '{name}'")
    return path


def _template_title(text: str, fallback: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    title = first.lstrip("#").strip()
    return title.split(" — ")[0].strip() or fallback


@app.get("/api/templates")
def list_templates():
    out = []
    for fname in sorted(os.listdir(PROMPTS_DIR)):
        if fname.endswith(".md"):
            name = fname[:-3]
            with open(os.path.join(PROMPTS_DIR, fname), "r", encoding="utf-8") as f:
                text = f.read()
            out.append({"name": name, "title": _template_title(text, name)})
    return out


@app.get("/api/templates/{name}")
def get_template(name: str):
    with open(_template_path(name), "r", encoding="utf-8") as f:
        text = f.read()
    return {"name": name, "title": _template_title(text, name), "text": text}


class TemplateRunRequest(BaseModel):
    data: str


@app.post("/api/templates/{name}/run")
def run_template(name: str, req: TemplateRunRequest):
    """Legacy prompting: fill the template with pasted data and send it once. No tools, no follow-up."""
    if not req.data.strip():
        raise HTTPException(400, "Paste some data for the template first.")
    path = _template_path(name)
    if not MODEL_ON:
        return _saved_template_answer(name, req.data)
    response = runner().client.send_with_template(path, req.data)
    if not response.startswith("[Error"):
        return {"response": response, "failed": False, "saved": False, "model_issue": None}
    # The raw error stays in the server log (keys removed); the page gets a plain explanation,
    # and the saved answer for this data if there is one, labelled as saved.
    print(f"[model error] template {name}: {redact(response)}", flush=True)
    issue = describe_model_error(response, GeminiClient.MODEL)
    saved = _saved_template_answer(name, req.data)
    if saved["saved"]:
        return {**saved, "model_issue": issue}
    return {"response": "", "failed": True, "saved": False, "model_issue": issue}


def _example_plans() -> List[Dict[str, Any]]:
    plans = []
    for fname in sorted(os.listdir(PLANS_DIR)):
        if fname.endswith(".json"):
            with open(os.path.join(PLANS_DIR, fname), "r", encoding="utf-8") as f:
                plans.append(json.load(f))
    return plans


def _saved_template_answer(name: str, data: str) -> Dict[str, Any]:
    """The online demo's plain prompting: the saved answer for this template and data.
    Pasted plan JSON is matched to an example plan by content, since a browser formats
    the same plan slightly differently (10 instead of 10.0)."""
    from engine.cache import L2ResponseCache

    cache = L2ResponseCache()
    lookup = data
    try:
        pasted = json.loads(data)
        for plan in _example_plans():
            if pasted == plan:
                lookup = json.dumps(plan, indent=2)  # the form the answers were saved under
                break
    except (json.JSONDecodeError, ValueError):
        pass
    saved = cache.get_cached(name, lookup)
    if saved:
        return {"response": saved, "failed": False, "model_issue": None, "saved": True}
    covered = [p.get("name", "") for p in _example_plans() if cache.get_cached(name, json.dumps(p, indent=2))]
    where = (f" It has one for {', '.join(covered)}: pick it in the Floor plan menu, paste it and send."
             if covered else "")
    return {
        "response": "",
        "failed": True,
        "saved": False,
        "model_issue": {
            "kind": "demo",
            "title": "No saved answer for this data",
            "detail": "This online demo doesn't call the model, so it can only show answers saved for the example plans." + where,
            "fix": "",
        },
    }


@app.get("/api/comparisons")
def list_comparisons():
    """Each built-in agent next to the plain prompt template that does the same job."""
    with open(COMPARISONS_FILE, "r", encoding="utf-8") as f:
        pairs = json.load(f)
    agents = {a["id"]: a for a in _load_agents()}
    out = []
    for pair in pairs:
        agent = agents.get(pair["agent_id"])
        if not agent:
            continue
        with open(_template_path(pair["template"]), "r", encoding="utf-8") as f:
            template_text = f.read()
        out.append({
            "agent": agent,
            "template": {"name": pair["template"], "text": template_text},
            "changes": pair["changes"],
        })
    return out


# ── Built UI ────────────────────────────────────────────────────────

if os.path.isdir(WEB_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(WEB_DIST, "assets")), name="assets")

    # HEAD too: sites that show link previews may ask for it before they fetch the page.
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str):
        # Unknown API paths are errors, not the UI page.
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        dist = os.path.realpath(WEB_DIST)
        candidate = os.path.realpath(os.path.join(dist, path))
        # Only files inside the built UI are served (no "../" escapes).
        if path and candidate.startswith(dist + os.sep) and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(dist, "index.html"))
