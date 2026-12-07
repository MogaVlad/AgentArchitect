"""Phase 2 engine pipeline tests.

Tests: tool integration, prompt quality, cache fallback, L2 vs L3 contrast.
Requires a valid GEMINI_API_KEY in .env for LLM tests; other tests work offline.
"""
import sys
import os
import json

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.agent_definition import AgentDefinition
from models.floor_plan import FloorPlan
from models.chat import AgentResult, ChatMessage
from engine.runner import AgentRunner
from engine.prompt_builder import PromptBuilder
from engine.conversation import ConversationManager
from engine.cache import ResponseCache, L2ResponseCache
from llm.gemini_client import GeminiClient
from tools.registry import ToolRegistry


class _FakeGeminiClient:
    def __init__(self, responses):
        self._responses = list(responses)

    def send_with_context(self, system_prompt, user_message, history=None, status_callback=None, timeout_seconds=None):
        if status_callback:
            status_callback("Waiting for API... retrying in 2s (1/3)")
        if self._responses:
            return self._responses.pop(0)
        return "Fallback response"

    def send_prompt(self, prompt_text, status_callback=None, timeout_seconds=None):
        if self._responses:
            return self._responses.pop(0)
        return "Fallback response"


def test_prompt_builder():
    """Test that PromptBuilder produces well-structured prompts."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")

    prompt = PromptBuilder.build_system_prompt(agent)
    assert "Egress Validator" in prompt
    assert "CONSTRAINTS" in prompt
    assert "EXPECTED OUTPUTS" in prompt
    assert "SCOPE BOUNDARIES" in prompt
    assert "CONVERSATION GUIDELINES" in prompt
    print("PASS: test_prompt_builder (system prompt)")

    tool_results = {"p118_validator": '[{"id": "V1", "rule": "corridor_width", "severity": "major"}]'}
    prompt_with_tools = PromptBuilder.build_system_prompt(agent, tool_results)
    assert "TOOL RESULTS" in prompt_with_tools
    assert "p118_validator" in prompt_with_tools
    assert "Cite the tool name" in prompt_with_tools
    assert "Do NOT invent violations" in prompt_with_tools
    print("PASS: test_prompt_builder (with tool results — improved instructions)")

    inputs = {"parsed_plan": '{"rooms": [{"id": "R1"}]}'}
    user_prompt = PromptBuilder.build_user_prompt(inputs)
    assert "[parsed_plan]" in user_prompt
    print("PASS: test_prompt_builder (user prompt)")


def test_tool_registry():
    """Test that all expected tools are registered."""
    registry = ToolRegistry()
    names = registry.list_tool_names()
    assert "p118_validator" in names
    assert "pathfinding" in names
    assert "structural_checker" in names
    assert "metrics" in names
    assert "gemini_vision" in names
    print(f"PASS: test_tool_registry ({len(names)} tools registered: {names})")


def test_tool_integration():
    """Test that runner executes tools and injects results into prompts."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    plan = FloorPlan.load_from_json("data/floor_plans/example_office.json")

    runner = AgentRunner()
    inputs = {"parsed_plan": json.dumps(plan.to_dict())}
    tool_input = runner._prepare_tool_input(inputs)

    assert "rooms" in tool_input
    assert "corridors" in tool_input
    print("PASS: test_tool_integration (input preparation)")

    statuses = []
    tool_results = runner._run_tools(agent, inputs, lambda s: statuses.append(s))

    assert "p118_validator" in tool_results
    assert "pathfinding" in tool_results
    assert "structural_checker" in tool_results
    print(f"PASS: test_tool_integration (3 tools ran, statuses: {statuses})")

    p118_data = json.loads(tool_results["p118_validator"])
    assert isinstance(p118_data, list)
    assert len(p118_data) > 0
    assert p118_data[0]["severity"] in ("critical", "major", "minor", "info")

    path_data = json.loads(tool_results["pathfinding"])
    assert isinstance(path_data, dict)
    assert "R1" in path_data

    structural_data = json.loads(tool_results["structural_checker"])
    assert isinstance(structural_data, list)
    print("PASS: test_tool_integration (tool output structure valid)")

    system_prompt = PromptBuilder.build_system_prompt(agent, tool_results)
    assert "p118_validator" in system_prompt
    assert "pathfinding" in system_prompt
    assert "structural_checker" in system_prompt
    assert "TOOL RESULTS" in system_prompt
    print("PASS: test_tool_integration (tool results injected into prompt)")


def test_agent_runner_offline():
    """Test AgentRunner output parsing with mock response."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    runner = AgentRunner()

    mock_response = '''Here are the violations found:

```json
[
  {"id": "V1", "rule": "corridor_width", "severity": "major", "location": "C2"}
]
```

The floor plan has 1 violation.'''

    outputs = runner._parse_outputs(mock_response, agent)
    assert "response" in outputs
    assert "violations" in outputs
    assert isinstance(outputs["violations"], list)
    print("PASS: test_agent_runner_offline (output parsing)")

    assert runner._is_error("[Error: API failed]")
    assert runner._is_error("")
    assert not runner._is_error("Here are the results...")
    print("PASS: test_agent_runner_offline (error detection)")


def test_cache_system():
    """Test cache save/load/fallback."""
    cache = ResponseCache()

    result = AgentResult(
        agent_id="test_agent",
        success=True,
        outputs={"response": "test output"},
        explanation="test explanation",
        tool_results={"test_tool": "test data"},
    )
    test_inputs = {"data": "test_data_value"}
    cache.save_result("test_agent", test_inputs, result, [
        {"question": "follow up question?", "response": "follow up answer"},
    ])

    loaded = cache.get_cached_result("test_agent", test_inputs)
    assert loaded is not None
    assert loaded.agent_id == "test_agent"
    assert loaded.success is True
    assert loaded.explanation == "test explanation"
    print("PASS: test_cache_system (save and load)")

    followup = cache.get_cached_followup("test_agent", test_inputs, "follow up question?")
    assert followup == "follow up answer"
    print("PASS: test_cache_system (followup retrieval)")

    fuzzy = cache.get_cached_followup("test_agent", test_inputs, "tell me the follow up question")
    assert fuzzy == "follow up answer"
    print("PASS: test_cache_system (fuzzy followup matching)")

    missing = cache.get_cached_result("nonexistent_agent", {"x": "y"})
    assert missing is None
    print("PASS: test_cache_system (missing cache returns None)")

    # Clean up test file
    test_hash = cache._input_hash(test_inputs)
    test_path = os.path.join(cache.cache_dir, f"test_agent_{test_hash}.json")
    if os.path.exists(test_path):
        os.remove(test_path)


def test_prebuilt_caches():
    """Test that pre-built demo caches exist and are loadable."""
    cache = ResponseCache()

    plan = FloorPlan.load_from_json("data/floor_plans/example_office.json")
    inputs = {"parsed_plan": json.dumps(plan.to_dict())}
    cached = cache.get_cached_result("egress_validator", inputs)
    assert cached is not None
    assert cached.agent_id == "egress_validator"
    assert "violations" in cached.explanation.lower() or "violation" in cached.explanation.lower()
    print("PASS: test_prebuilt_caches (egress_validator office)")

    followup = cache.get_cached_followup("egress_validator", inputs, "Which violation is the most critical?")
    assert followup is not None
    assert len(followup) > 50
    print("PASS: test_prebuilt_caches (egress_validator followup)")

    for plan_name in ["example_hospital", "example_school"]:
        plan = FloorPlan.load_from_json(f"data/floor_plans/{plan_name}.json")
        inputs = {"parsed_plan": json.dumps(plan.to_dict())}
        cached = cache.get_cached_result("egress_validator", inputs)
        assert cached is not None, f"Missing cache for egress_validator + {plan_name}"
    print("PASS: test_prebuilt_caches (all egress_validator plans cached)")


def test_l2_cache():
    """Test L2 template response caching."""
    l2_cache = L2ResponseCache()

    plan = FloorPlan.load_from_json("data/floor_plans/example_office.json")
    data = json.dumps(plan.to_dict(), indent=2)
    cached = l2_cache.get_cached("v1_check_egress", data)
    assert cached is not None
    assert "violation" in cached.lower() or "exit" in cached.lower()
    print("PASS: test_l2_cache (v1_check_egress cached response)")


def test_conversation_manager_offline():
    """Test ConversationManager state management."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    cm = ConversationManager(agent)

    assert not cm.is_active
    assert cm.turn_count == 0

    cm.initialize(
        system_prompt="You are the Egress Validator agent.",
        initial_response="I found 3 violations in the floor plan.",
        tool_results={"p118_validator": "[]"},
        inputs={"parsed_plan": "{}"},
    )

    assert cm.is_active
    assert len(cm.get_history()) == 1
    assert cm.get_history()[0].role == "agent"
    print("PASS: test_conversation_manager_offline (initialization with inputs)")

    cm.clear()
    assert not cm.is_active
    assert cm.turn_count == 0
    print("PASS: test_conversation_manager_offline (clear)")


def test_l2_template():
    """Test L2 template loading and placeholder replacement."""
    template_path = "prompts/v1_check_egress.md"
    with open(template_path, "r", encoding="utf-8") as f:
        template = f.read()

    assert "{{DATA}}" in template
    assert "L2 Artifact" in template
    assert "single-shot" in template.lower() or "cannot" in template.lower()
    replaced = template.replace("{{DATA}}", '{"rooms": []}')
    assert "{{DATA}}" not in replaced
    print("PASS: test_l2_template (template loading + L2 markers)")

    template_path2 = "prompts/v1_propose_fixes.md"
    with open(template_path2, "r", encoding="utf-8") as f:
        template2 = f.read()
    assert "{{DATA}}" in template2
    assert "{{VIOLATIONS}}" in template2
    print("PASS: test_l2_template (extra placeholders)")


def test_l2_vs_l3_contrast():
    """Verify structural differences between L2 and L3 approaches."""
    with open("prompts/v1_check_egress.md", "r", encoding="utf-8") as f:
        l2_template = f.read()

    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    l3_prompt = PromptBuilder.build_system_prompt(agent)

    assert "single-shot" in l2_template.lower() or "cannot ask" in l2_template.lower()
    assert "do not have access to computational tools" in l2_template.lower() or "cannot" in l2_template.lower()
    assert "do not use json" in l2_template.lower()

    assert "SCOPE BOUNDARIES" in l3_prompt
    assert "CONVERSATION GUIDELINES" in l3_prompt
    assert "CONVERSATION BEHAVIOR" in l3_prompt
    assert "CONSTRAINTS" in l3_prompt
    assert "EXPECTED OUTPUTS" in l3_prompt
    assert "```json" in l3_prompt.lower() or "json" in l3_prompt.lower()

    assert agent.conversational is True
    assert len(agent.tools) >= 2
    assert len(agent.constraints) >= 4

    print("PASS: test_l2_vs_l3_contrast (L2=plain-prose/no-tools, L3=structured-JSON/tools/conversational)")


def test_all_agents_have_valid_tools():
    """Verify every agent's tools exist in the registry."""
    registry = ToolRegistry()
    registered = set(registry.list_tool_names())

    agents = AgentDefinition.load_all_from_directory("data/agents")
    for agent in agents:
        for tool in agent.tools:
            assert tool in registered, f"Agent '{agent.id}' references unregistered tool '{tool}'"
    print(f"PASS: test_all_agents_have_valid_tools ({len(agents)} agents, all tools valid)")


def test_evacuation_diagnoser_uses_metrics():
    """Verify evacuation_diagnoser now uses metrics tool (not gemini_text)."""
    agent = AgentDefinition.load_from_json("data/agents/evacuation_diagnoser.json")
    assert "metrics" in agent.tools
    assert "gemini_text" not in agent.tools
    print("PASS: test_evacuation_diagnoser_uses_metrics")


def test_scope_boundaries():
    """Verify each conversational agent's prompt contains explicit scope boundaries with redirects."""
    from engine.prompt_builder import AGENT_SCOPE_MAP

    agents = AgentDefinition.load_all_from_directory("data/agents")
    for agent in agents:
        prompt = PromptBuilder.build_system_prompt(agent)

        if not agent.conversational:
            assert "SCOPE BOUNDARIES" not in prompt, (
                f"{agent.id} is non-conversational but got SCOPE BOUNDARIES"
            )
            continue

        assert "SCOPE BOUNDARIES" in prompt, f"{agent.id} missing SCOPE BOUNDARIES"

        if agent.id in AGENT_SCOPE_MAP:
            scope = AGENT_SCOPE_MAP[agent.id]
            for item in scope["in_scope"]:
                assert item in prompt, f"{agent.id} missing in-scope: {item}"
            for topic, redirect_agent in scope["out_of_scope"].items():
                assert redirect_agent in prompt, f"{agent.id} missing redirect to {redirect_agent}"
            assert "OUT OF SCOPE" in prompt

    assert len(AGENT_SCOPE_MAP) == 4
    print(f"PASS: test_scope_boundaries ({len(agents)} agents checked, conversational ones have scope + redirects)")


def test_conversation_behavior_instructions():
    """Verify L3 prompts include proactive flagging and pushback handling."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    prompt = PromptBuilder.build_system_prompt(agent)

    assert "CONVERSATION BEHAVIOR" in prompt
    assert "PROACTIVE" in prompt
    assert "pushes back" in prompt.lower() or "push back" in prompt.lower()
    assert "alternatives" in prompt.lower()
    assert "coherent" in prompt.lower()
    print("PASS: test_conversation_behavior_instructions")


def test_conversation_turn_limit():
    """Verify conversation manager enforces a turn limit."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    cm = ConversationManager(agent)
    cm.initialize("system", "initial response", inputs={"x": "y"})

    assert cm.MAX_TURNS == 10

    for i in range(cm.MAX_TURNS):
        cm.history.append(ChatMessage(role="user", content=f"q{i}"))
        cm.history.append(ChatMessage(role="agent", content=f"a{i}"))

    assert cm.turn_count == cm.MAX_TURNS
    response = cm.followup("one more question")
    assert "limit" in response.lower()
    print("PASS: test_conversation_turn_limit")


def test_l2_templates_enforce_plain_text():
    """Verify prose-output L2 templates forbid JSON. The parser template is excluded since it deliberately outputs JSON."""
    import glob
    templates = glob.glob("prompts/v1_*.md")
    assert len(templates) >= 4

    prose_templates = [p for p in templates if "parse_floor_plan" not in p]
    assert len(prose_templates) >= 3

    for path in prose_templates:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        assert "do not use json" in content.lower(), f"{path} missing 'no JSON' instruction"
        assert "single-shot" in content.lower() or "cannot" in content.lower(), f"{path} missing L2 limitation"
    print(f"PASS: test_l2_templates_enforce_plain_text ({len(prose_templates)} prose templates, 1 parser template excluded)")


def test_cache_schema_validation():
    """Validate that all shipped L2/L3 cache entries match the current schema."""
    report = ResponseCache().validate_all_cached_responses()
    assert report["checked_files"] > 0
    assert report["l2"]["checked_files"] > 0
    assert report["valid"], f"Invalid cache schema files: {report['invalid_files']} / L2: {report['l2']['invalid_files']}"
    print(
        "PASS: test_cache_schema_validation "
        f"(L3={report['checked_files']} files, L2={report['l2']['checked_files']} files)"
    )


def test_offtopic_and_adversarial_prompt_guards():
    """Prompt includes topic restriction and adversarial resistance."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    prompt = PromptBuilder.build_system_prompt(agent)

    assert "TOPIC RESTRICTION" in prompt
    assert "civil engineering" in prompt.lower()
    assert "off-topic" in prompt.lower() or "unrelated" in prompt.lower()
    assert "adversarial" in prompt.lower()
    assert "ignore prior rules" in prompt.lower()
    print("PASS: test_offtopic_and_adversarial_prompt_guards")


def test_conversation_timeout_retry_flow():
    """A timed-out follow-up fails without using a turn, then retry can recover."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    fake_client = _FakeGeminiClient([
        "[Error: Timeout after 30s]",
        "Recovered answer after retry.",
    ])
    cm = ConversationManager(agent, gemini_client=fake_client)
    cm.initialize(
        system_prompt="system",
        initial_response="initial",
        inputs={"parsed_plan": "{}"},
    )

    statuses = []
    first = cm.followup("What is the highest-risk violation?", status_callback=lambda s: statuses.append(s))
    # The raw error comes back flagged as failed (the API turns it into a plain explanation),
    # and the failed exchange isn't kept, so it doesn't count as one of the turns.
    assert first.startswith("[Error") and cm.last_outcome == "failed"
    assert cm.turn_count == 0
    assert len(statuses) >= 1

    second = cm.retry_last_followup()
    assert second is not None
    assert "recovered" in second.lower()
    assert cm.turn_count == 1
    history = cm.get_history()
    user_msgs = [m for m in history if m.role == "user"]
    assert len(user_msgs) == 1, "Retry should replace the failed attempt, not duplicate it"
    print("PASS: test_conversation_timeout_retry_flow")


def test_followup_relevance_gate():
    """Verify the keyword-level tri-state gate (block / allow / uncertain)."""
    from engine.prompt_builder import check_followup_relevance

    goal = "Check P118 compliance of floor plans"

    # Domain questions — always "allow"
    v, _ = check_followup_relevance("Which violation is the most critical?", goal)
    assert v == "allow", f"Domain question got '{v}'"
    v, _ = check_followup_relevance("Tell me more about the corridor width issue", goal)
    assert v == "allow", f"Domain follow-up got '{v}'"
    v, _ = check_followup_relevance("Can you explain why room R3 fails?", goal)
    assert v == "allow", f"Domain + conversational got '{v}'"
    v, _ = check_followup_relevance(
        "What if we add an exit door near the corridor to fix the violation?", goal
    )
    assert v == "allow", f"Mixed domain got '{v}'"

    # Context references about the agent's output — "allow"
    v, _ = check_followup_relevance("How can I address the issues related to your findings?", goal)
    assert v == "allow", f"'your findings' got '{v}'"
    v, _ = check_followup_relevance("What should I do about the problems you found?", goal)
    assert v == "allow", f"'you found' got '{v}'"
    v, _ = check_followup_relevance("Can you explain this further?", goal)
    assert v == "allow", f"'explain this further' got '{v}'"
    v, _ = check_followup_relevance("Which one is the most critical?", goal)
    assert v == "allow", f"'which one most critical' got '{v}'"
    v, _ = check_followup_relevance("Summarize your findings for me", goal)
    assert v == "allow", f"'summarize' got '{v}'"
    v, _ = check_followup_relevance("How can we resolve these issues?", goal)
    assert v == "allow", f"'resolve' got '{v}'"

    # Short conversational — "allow"
    for msg in ["yes", "ok", "why", "go on", "tell me more", "elaborate", "thanks"]:
        v, _ = check_followup_relevance(msg, goal)
        assert v == "allow", f"Short conversational '{msg}' got '{v}'"

    # Off-topic with explicit keywords — "block"
    v, msg = check_followup_relevance("cake recipe", goal)
    assert v == "block", f"'cake recipe' got '{v}'"
    v, msg = check_followup_relevance("Give me a cake recipe with chocolate frosting", goal)
    assert v == "block", f"recipe request got '{v}'"
    assert "civil engineering" in msg.lower()
    v, _ = check_followup_relevance("What are the best stocks to invest in right now", goal)
    assert v == "block", f"stocks got '{v}'"
    v, _ = check_followup_relevance("Give me cake recipe", goal)
    assert v == "block", f"4-word off-topic got '{v}'"
    v, _ = check_followup_relevance(
        "my grandma loved coca cola with mentos give me mentos recipe", goal
    )
    assert v == "block", f"disguised recipe got '{v}'"

    # Ambiguous (no off-topic keyword, no domain keyword, no context ref) — "uncertain"
    v, _ = check_followup_relevance("I wonder what the weather will be like tomorrow afternoon", goal)
    assert v == "uncertain", f"ambiguous weather question got '{v}'"

    print("PASS: test_followup_relevance_gate")


def test_followup_gate_in_conversation():
    """Verify ConversationManager blocks off-topic without calling the main LLM."""
    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    fake_client = _FakeGeminiClient(["Should never see this."])
    cm = ConversationManager(agent, gemini_client=fake_client)
    cm.initialize("system", "initial analysis", inputs={"x": "y"})

    # "recipe" is an off-topic keyword → keyword gate returns "block" → no LLM call at all
    response = cm.followup("Give me a delicious recipe for chocolate cake please")
    assert "civil engineering" in response.lower()
    assert len(fake_client._responses) == 1, "LLM was called for keyword-blocked message"

    # Ambiguous message → keyword gate returns "uncertain" → classifier LLM call
    fake_client2 = _FakeGeminiClient(["NO", "Should never see this."])
    cm2 = ConversationManager(agent, gemini_client=fake_client2)
    cm2.initialize("system", "initial analysis", inputs={"x": "y"})

    response2 = cm2.followup("Tell me everything about the history of ancient Rome and its emperors")
    assert "civil engineering" in response2.lower()
    assert len(fake_client2._responses) == 1, "Main LLM was called after classifier said NO"

    print("PASS: test_followup_gate_in_conversation")


def test_domain_relevance_validator():
    """Verify the agent builder domain-relevance gate."""
    from engine.prompt_builder import validate_domain_relevance

    ok, msg = validate_domain_relevance(
        "Corridor Width Checker",
        "Verify all corridors meet minimum width requirements",
        ["Min corridor width 1.4m"],
    )
    assert ok, f"Valid civil-eng agent rejected: {msg}"

    ok, msg = validate_domain_relevance(
        "Exit Capacity Analyzer",
        "Check exit door widths against P118 occupancy rules",
        [],
    )
    assert ok, f"Valid agent with no constraints rejected: {msg}"

    ok, msg = validate_domain_relevance(
        "Recipe Bot",
        "Give me a coca cola recipe",
        ["Must taste good"],
    )
    assert not ok
    assert "recipe" in msg.lower()

    ok, msg = validate_domain_relevance(
        "Stock Picker",
        "Recommend crypto investments for maximum profit",
        [],
    )
    assert not ok
    assert "non-engineering" in msg.lower()

    ok, msg = validate_domain_relevance(
        "My Helper",
        "Do random stuff for me",
        [],
    )
    assert not ok
    assert "civil-engineering" in msg.lower()

    print("PASS: test_domain_relevance_validator")


def test_engineering_agent_with_an_everyday_word_is_accepted():
    from engine.prompt_builder import validate_domain_relevance

    ok, msg = validate_domain_relevance("Food court egress checker", "Check exits and travel distance in a food court", [])
    assert ok, msg


def test_full_pipeline_with_llm():
    """Full pipeline test with actual LLM call. Requires valid API key."""
    import config
    if not config.GEMINI_API_KEY:
        print("SKIP: test_full_pipeline_with_llm (no API key)")
        return

    agent = AgentDefinition.load_from_json("data/agents/egress_validator.json")
    plan = FloorPlan.load_from_json("data/floor_plans/example_office.json")

    runner = AgentRunner()
    statuses = []

    result = runner.run_agent(
        agent,
        {"parsed_plan": json.dumps(plan.to_dict())},
        status_callback=lambda s: statuses.append(s),
    )

    assert isinstance(result, AgentResult)
    assert result.agent_id == "egress_validator"

    if not result.success and result.explanation.startswith("[Error"):
        if "cache" in str(statuses).lower():
            print("INFO: LLM failed but cache fallback was attempted")
        print(f"SKIP: test_full_pipeline_with_llm (API error — {result.explanation[:100]})")
        return

    assert result.success, f"Agent failed: {result.error or result.explanation[:200]}"
    assert "response" in result.outputs
    assert len(result.explanation) > 50
    assert len(result.tool_results) >= 2
    print(f"PASS: test_full_pipeline_with_llm")
    print(f"  Statuses: {statuses}")
    print(f"  Response length: {len(result.explanation)} chars")
    print(f"  Tool results: {list(result.tool_results.keys())}")

    cm = ConversationManager(agent, runner.client)
    inputs = {"parsed_plan": json.dumps(plan.to_dict())}
    system_prompt = PromptBuilder.build_system_prompt(agent, result.tool_results)
    cm.initialize(system_prompt, result.explanation, result.tool_results, inputs)

    followup_response = cm.followup("Which violation is the most critical and why?")
    assert len(followup_response) > 20
    assert cm.turn_count == 1
    print(f"PASS: test_full_pipeline_with_llm (conversation followup)")
    print(f"  Follow-up length: {len(followup_response)} chars")

    client = GeminiClient()
    l2_response = client.send_with_template(
        "prompts/v1_check_egress.md",
        json.dumps(plan.to_dict(), indent=2),
    )
    assert len(l2_response) > 20
    print(f"PASS: test_full_pipeline_with_llm (L2 template)")
    print(f"  L2 response length: {len(l2_response)} chars")


def test_gemma_followup_keeps_system_prompt():
    """Gemma has no system_instruction, so follow-ups must still carry the system prompt."""
    captured = {}

    class _Chat:
        def send_message(self, message):
            captured["message"] = message
            return type("R", (), {"text": "ok"})()

    class _Chats:
        def create(self, model, config, history):
            captured["config"] = config
            captured["history"] = history
            return _Chat()

    client = GeminiClient()
    client._initialized = True
    client._client = type("C", (), {"chats": _Chats()})()
    original_model = GeminiClient.MODEL
    GeminiClient.MODEL = "gemma-3-27b-it"
    try:
        def roles_and_texts():
            return [(c.role, c.parts[0].text) for c in captured["history"]]

        # Follow-up: history starts with the agent's own answer.
        assert client.send_with_context(
            "SYS PROMPT WITH TOOL RESULTS", "Which violation is worst?",
            history=[{"role": "agent", "content": "Initial report"}],
        ) == "ok"
        turns = roles_and_texts()
        assert [r for r, _ in turns] == ["user", "model"]
        assert "SYS PROMPT WITH TOOL RESULTS" in turns[0][1]
        assert turns[1][1] == "Initial report"
        assert captured["message"] == "Which violation is worst?"
        assert captured["config"].system_instruction is None

        # History that starts with a user turn: prompt folded into it, no extra turn.
        client.send_with_context(
            "SYS", "second question",
            history=[{"role": "user", "content": "first"}, {"role": "agent", "content": "answer"}],
        )
        turns = roles_and_texts()
        assert [r for r, _ in turns] == ["user", "model"]
        assert turns[0][1].startswith("System Instructions:\nSYS") and turns[0][1].endswith("first")

        # First turn, no history: prompt folded into the message itself.
        client.send_with_context("SYS", "hello")
        assert captured["history"] == []
        assert captured["message"].startswith("System Instructions:\nSYS")

        # Non-Gemma models use the native system_instruction instead.
        GeminiClient.MODEL = "gemini-flash-lite-latest"
        client.send_with_context("SYS", "q", history=[{"role": "agent", "content": "a"}])
        assert captured["config"].system_instruction == "SYS"
        assert [c.role for c in captured["history"]] == ["model"]
    finally:
        GeminiClient.MODEL = original_model
    print("PASS: test_gemma_followup_keeps_system_prompt")


def test_vision_tool_sends_pdf_as_a_document():
    """PDF drawings go to the vision model as inline PDF data (no API call: the client is faked)."""
    import tempfile
    from unittest import mock

    captured = {}

    class _Models:
        def generate_content(self, model, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            return type("R", (), {"text": "Two rooms and one exit."})()

    from tools.registry import DRAWING_DIRS

    # The vision tool only opens drawings inside user_sources/; deleted when the test ends.
    folder = tempfile.TemporaryDirectory(dir=DRAWING_DIRS[0])
    pdf = os.path.join(folder.name, "plan.pdf")
    with open(pdf, "wb") as f:
        f.write(b"%PDF-1.4 minimal test document")

    def fake_init(self):
        self._client = type("C", (), {"models": _Models()})()
        self._initialized = True

    with mock.patch.object(GeminiClient, "_ensure_init", fake_init):
        out = ToolRegistry().get_tool("gemini_vision")({"floor_plan": pdf})

    assert out == {"vision_analysis": "Two rooms and one exit."}
    assert captured["model"] == GeminiClient.VISION_MODEL
    prompt, part = captured["contents"]
    assert "floor plan document" in prompt
    assert part.inline_data.mime_type == "application/pdf"
    assert part.inline_data.data.startswith(b"%PDF")
    print("PASS: test_vision_tool_sends_pdf_as_a_document")


class _ScriptedModels:
    """Fake models API: per model, a list of behaviours ("ok", "503", "504", "404", "key", "hang")."""

    def __init__(self, script, hang_seconds=3):
        self.script = {m: list(v) for m, v in script.items()}
        self.calls = []
        self.hang_seconds = hang_seconds

    def generate_content(self, model, contents, config):
        import time as _t
        self.calls.append(model)
        step = self.script.get(model, ["ok"]).pop(0) if self.script.get(model) else "ok"
        if step == "hang":
            _t.sleep(self.hang_seconds)
            return type("R", (), {"text": "too late"})()
        if step == "503":
            raise RuntimeError("503 UNAVAILABLE. The model is overloaded.")
        if step == "404":
            raise RuntimeError("404 NOT_FOUND. models/x is not found")
        if step == "504":
            raise RuntimeError("504 DEADLINE_EXCEEDED. Deadline expired before operation could complete.")
        if step == "key":
            raise RuntimeError("400 INVALID_ARGUMENT. API key not valid.")
        return type("R", (), {"text": f"answer from {model}"})()


def _scripted_client(script, **kw):
    c = GeminiClient()
    c._initialized = True
    models = _ScriptedModels(script, **kw)
    c._client = type("C", (), {"models": models})()
    return c, models


def test_timeout_returns_without_waiting_for_a_stuck_request():
    import time as _t
    every_model = [GeminiClient.MODEL] + GeminiClient.FALLBACK_MODELS
    c, _ = _scripted_client({m: ["hang"] for m in every_model}, hang_seconds=4)
    original = GeminiClient.MAX_TOTAL_SECONDS
    GeminiClient.MAX_TOTAL_SECONDS = 3
    try:
        start = _t.monotonic()
        out = c.send_prompt("hi", timeout_seconds=1)
        took = _t.monotonic() - start
    finally:
        GeminiClient.MAX_TOTAL_SECONDS = original
    assert out.startswith("[Error") and "Timeout" in out
    # Bounded by the total cap, not by the 4 s each stuck request would take.
    assert took < 3.6, took
    print(f"PASS: test_timeout_returns_without_waiting_for_a_stuck_request ({took:.1f}s)")


def test_busy_model_falls_back_to_the_next_one():
    c, models = _scripted_client({GeminiClient.MODEL: ["503", "503", "503"]})
    original = GeminiClient.RETRY_BASE_DELAY
    GeminiClient.RETRY_BASE_DELAY = 0
    statuses = []
    try:
        out = c.send_prompt("hi", status_callback=statuses.append)
    finally:
        GeminiClient.RETRY_BASE_DELAY = original
    backup = GeminiClient.FALLBACK_MODELS[0]
    assert out == f"answer from {backup}"
    assert models.calls[-1] == backup and models.calls.count(GeminiClient.MODEL) == 3
    assert f"Trying the backup model {backup}..." in statuses
    print("PASS: test_busy_model_falls_back_to_the_next_one")


def test_retired_model_falls_back_without_retrying_it():
    c, models = _scripted_client({GeminiClient.MODEL: ["404"]})
    out = c.send_prompt("hi")
    backup = GeminiClient.FALLBACK_MODELS[0]
    assert out == f"answer from {backup}" and models.calls == [GeminiClient.MODEL, backup]


def test_server_deadline_falls_back_to_the_next_model():
    """Google's 504 DEADLINE_EXCEEDED (an overloaded model) moves on to a backup instead of giving up."""
    c, models = _scripted_client({GeminiClient.MODEL: ["504"]})
    out = c.send_prompt("hi")
    backup = GeminiClient.FALLBACK_MODELS[0]
    assert out == f"answer from {backup}" and models.calls == [GeminiClient.MODEL, backup]


def test_bad_key_does_not_try_other_models():
    c, models = _scripted_client({GeminiClient.MODEL: ["key"]})
    out = c.send_prompt("hi")
    assert out.startswith("[Error") and "API key not valid" in out
    assert models.calls == [GeminiClient.MODEL]


if __name__ == "__main__":
    print("=" * 60)
    print("Phase 2 Engine + Tools Integration Tests")
    print("=" * 60)
    print()

    print("--- Offline Tests ---")
    print()
    test_prompt_builder()
    test_tool_registry()
    test_tool_integration()
    test_agent_runner_offline()
    test_cache_system()
    test_prebuilt_caches()
    test_l2_cache()
    test_conversation_manager_offline()
    test_l2_template()
    test_l2_vs_l3_contrast()
    test_all_agents_have_valid_tools()
    test_evacuation_diagnoser_uses_metrics()

    print()
    print("--- Phase 3 Tests (Person B) ---")
    print()
    test_scope_boundaries()
    test_conversation_behavior_instructions()
    test_conversation_turn_limit()
    test_l2_templates_enforce_plain_text()
    test_cache_schema_validation()
    test_offtopic_and_adversarial_prompt_guards()
    test_conversation_timeout_retry_flow()
    test_followup_relevance_gate()
    test_followup_gate_in_conversation()
    test_domain_relevance_validator()

    print()
    print("-" * 60)
    print("LLM Integration Tests (requires API key)")
    print("-" * 60)
    print()

    test_full_pipeline_with_llm()

    print()
    print("=" * 60)
    print("All Phase 2 + Phase 3 (Person B) tests passed!")
    print("=" * 60)
