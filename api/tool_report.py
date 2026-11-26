"""A written report built only from tool results, for runs where the model couldn't be used
and no saved answer exists. Everything in it is measured, nothing is generated."""
from typing import Any, Dict, List, Optional

SEVERITY_ORDER = ["critical", "major", "minor", "info"]

_UNITS = {
    "travel_distance": "m",
    "dead_end_corridor": "m",
    "door_width": "m",
    "corridor_width": "m",
    "borderline_corridor_width": "m",
    "exit_capacity": "people",
    "exit_count": "exits",
}


def _fmt(value: Any, rule: str) -> str:
    if not isinstance(value, (int, float)):
        return str(value)
    text = f"{value:g}" if float(value).is_integer() else f"{value:.2f}".rstrip("0").rstrip(".")
    unit = _UNITS.get(rule, "")
    return f"{text} {unit}".strip()


def _rule_name(rule: str) -> str:
    return rule.replace("_", " ").strip().capitalize()


def _space_name(plan: Optional[Dict[str, Any]], space_id: str) -> str:
    if not plan:
        return space_id
    for key in ("rooms", "corridors"):
        for s in plan.get(key, []) or []:
            if isinstance(s, dict) and s.get("id") == space_id:
                return f"{s.get('name', space_id)} ({space_id})"
    return space_id


def build_tool_report(
    agent_name: str,
    violations: List[dict],
    metrics: Optional[Dict[str, Any]],
    distances: Optional[Dict[str, Any]],
    plan: Optional[Dict[str, Any]],
    parsed_plan: Optional[Dict[str, Any]] = None,
) -> str:
    lines = [
        f"## {agent_name}: report from the tool results",
        "",
        "The model wasn't used for this run, so this report only restates what the tools measured. "
        "It isn't the agent's own analysis.",
        "",
    ]

    if parsed_plan is not None:
        rooms = parsed_plan.get("rooms", []) or []
        lines += [
            "### What was read from the drawing",
            "",
            f"- {len(rooms)} rooms, {len(parsed_plan.get('corridors', []) or [])} corridors, "
            f"{len(parsed_plan.get('doors', []) or [])} doors and {len(parsed_plan.get('exits', []) or [])} exits.",
        ]
        lines += [f"- {r.get('name', r.get('id'))} ({r.get('id')}): {r.get('occupancy', 0)} people" for r in rooms[:20]]
        lines.append("")

    if metrics:
        counts = [
            f"{metrics.get(f'{s}_count', 0)} {s}" for s in SEVERITY_ORDER if metrics.get(f"{s}_count", 0)
        ]
        lines += [
            "### Result",
            "",
            f"**{metrics.get('pass_fail', '?')}**, compliance score {metrics.get('compliance_score', '?')}/100 "
            f"(from the compliance metrics tool).",
            "",
            f"{len(violations)} findings: {', '.join(counts)}." if counts else "The tools found nothing that breaks P118.",
            "",
        ]

    if violations:
        lines += ["### Findings", ""]
        order = {s: i for i, s in enumerate(SEVERITY_ORDER)}
        for v in sorted(violations, key=lambda x: order.get(str(x.get("severity", "")).lower(), 9)):
            rule = str(v.get("rule", ""))
            line = (
                f"- **{v.get('id', '')} {_rule_name(rule)}** ({v.get('severity', '?')}), "
                f"{_space_name(plan, str(v.get('location', '')))}: {v.get('description', '')}"
            )
            if isinstance(v.get("measured_value"), (int, float)) and isinstance(v.get("threshold_value"), (int, float)):
                line += f" Measured {_fmt(v['measured_value'], rule)}, limit {_fmt(v['threshold_value'], rule)}."
            if v.get("article"):
                line += f" {v['article']}."
            lines.append(line)
        lines.append("")

    if distances:
        lines += ["### Distance to the nearest exit", "", "| Room | Distance |", "|---|---|"]
        for room_id, d in distances.items():
            shown = "no path to an exit" if not isinstance(d, (int, float)) or d == float("inf") else f"{d:.1f} m"
            lines.append(f"| {_space_name(plan, room_id)} | {shown} |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
