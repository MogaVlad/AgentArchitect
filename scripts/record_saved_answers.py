"""Record the saved answers for the example plans (data/cache) from the live model.

The app shows a saved answer when the model can't be used, and the online demo shows
nothing else. Run this again after changing a tool, an agent or an example plan;
tests/test_saved_answers.py fails when the saved answers no longer fit.

Run from the project root, with GEMINI_API_KEY in .env:
    py -3.13 scripts/record_saved_answers.py                        every agent on every example plan
    py -3.13 scripts/record_saved_answers.py --plan example_office  one plan
    py -3.13 scripts/record_saved_answers.py --agent egress_validator --plan example_school
    py -3.13 scripts/record_saved_answers.py --agent plain_prompts  the "Plain prompting" answers (office only)

It makes one model call per agent and plan, plus the follow-ups below. Only answers that
came from the model are saved. Read them (git diff) before committing: the model can
still get something wrong.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

import api.app as api_app  # noqa: E402
from api.sources import SourceStore  # noqa: E402
from engine.cache import L2ResponseCache, ResponseCache  # noqa: E402
from models.chat import AgentResult  # noqa: E402

PARSER, VALIDATOR = "floor_plan_parser", "egress_validator"
AGENTS = [PARSER, VALIDATOR, "evacuation_diagnoser", "exit_placement_advisor"]
PLANS = ["example_office", "example_hospital", "example_school", "example_borderline", "example_compliant"]
PLAIN, PLAIN_PLAN = "plain_prompts", "example_office"
TEMPLATES = ["v1_parse_floor_plan", "v1_check_egress", "v1_diagnose_issues", "v1_propose_fixes"]
FOLLOWUPS = {
    (VALIDATOR, "example_office"): "Which violation is the most critical and why?",
    ("evacuation_diagnoser", "example_office"): "What would happen in a real fire scenario?",
    ("exit_placement_advisor", "example_office"): "Can't add a south exit, the wall faces another building",
}
PAUSE_SECONDS = 5  # stay under the free tier's requests per minute


def _run(client: TestClient, agent_id: str, **body) -> dict:
    lines = client.post(f"/api/agents/{agent_id}/run", json=body).text.strip().splitlines()
    return json.loads(lines[-1])


def _record_plain_prompts(client: TestClient) -> int:
    """Each template with the office plan pasted in, sent the way the Plain prompting page sends it."""
    data = json.dumps(api_app._read_plan(PLAIN_PLAN), indent=2)
    failed = 0
    for name in TEMPLATES:
        ran = client.post(f"/api/templates/{name}/run", json={"data": data}).json()
        if ran["failed"] or ran["saved"]:
            failed += 1
            print(f"[FAIL] {name}: {(ran.get('model_issue') or {}).get('title')}")
        else:
            L2ResponseCache().save_cached(name, data, ran["response"])
            print(f"[OK]   {name} on {PLAIN_PLAN}", flush=True)
        time.sleep(PAUSE_SECONDS)
    return failed


def main() -> int:
    args = argparse.ArgumentParser(description="Record the saved answers for the example plans.")
    args.add_argument("--agent", choices=AGENTS + [PLAIN], action="append")
    args.add_argument("--plan", choices=PLANS, action="append")
    opts = args.parse_args()

    cache = ResponseCache()
    ResponseCache.get_cached_result = lambda *a, **k: None  # never record an old saved answer again
    ResponseCache.get_cached_followup = lambda *a, **k: None
    api_app.sources = SourceStore(api_app.PLANS_DIR)  # the parser reads the example plans as drawings
    client = TestClient(api_app.app)
    agents = [a for a in opts.agent or AGENTS if a != PLAIN]
    failed = 0
    if (PLAIN in opts.agent) if opts.agent else PLAIN_PLAN in (opts.plan or PLANS):
        failed += _record_plain_prompts(client)

    for plan in opts.plan or PLANS:
        findings = api_app.extract_violations(
            api_app.runner()._run_tools(
                api_app._get_agent(VALIDATOR),
                api_app._build_inputs(api_app._get_agent(VALIDATOR), api_app.RunRequest(plan_id=plan)),
                lambda _: None,
            ), {})
        for agent_id in agents:
            if agent_id == PARSER:
                body = {"source_id": f"{plan}.json"}
            elif agent_id == VALIDATOR:
                body = {"plan_id": plan}
            else:
                body = {"plan_id": plan, "violations": json.loads(json.dumps(api_app._finite(findings)))}
            result = _run(client, agent_id, **body)
            if not result["success"] or result["answer_source"] != "model":
                failed += 1
                print(f"[FAIL] {agent_id} on {plan}: {(result.get('model_issue') or {}).get('title') or result['error']}")
                continue
            followups = []
            question = FOLLOWUPS.get((agent_id, plan))
            if question and result["session_id"]:
                time.sleep(PAUSE_SECONDS)
                reply = client.post(f"/api/sessions/{result['session_id']}/messages", json={"message": question}).json()
                if reply["reply"] and not reply["failed"]:
                    followups.append({"question": question, "response": reply["reply"]})
                else:
                    print(f"[FAIL] follow-up for {agent_id} on {plan}")
                    failed += 1
            inputs = api_app._build_inputs(api_app._get_agent(agent_id), api_app.RunRequest(**body))
            # The findings the answer was written for, so a test can tell when they change.
            cache.save_result(agent_id, inputs, AgentResult(
                agent_id=agent_id, success=True, explanation=result["response"],
                tool_results={} if agent_id == PARSER else {"findings": result["violations"]},
            ), followups)
            print(f"[OK]   {agent_id} on {plan}", flush=True)
            time.sleep(PAUSE_SECONDS)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
