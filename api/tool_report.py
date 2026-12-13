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
    "borderline_travel_distance": "m",
    "borderline_dead_end_corridor": "m",
    "exit_capacity": "people",
    "room_exit_capacity": "people",
    "crowded_room": "people",
    "exit_load": "people",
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
    extra: Optional[Dict[str, Any]] = None,
) -> str:
    """`extra` holds the parsed results of the exit_load, route_redundancy and room_schedule tools."""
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

    extra = extra or {}
    lines += _exit_load_section(extra.get("exit_load"), plan)
    lines += _blocked_routes_section(extra.get("route_redundancy"), plan)
    lines += _room_schedule_section(extra.get("room_schedule"), plan)

    return "\n".join(lines).rstrip() + "\n"


def _num(value: Any) -> str:
    return f"{value:g}" if isinstance(value, (int, float)) else "–"


def _exit_load_section(data: Any, plan: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(data, dict) or not data.get("exits"):
        return []
    lines = ["### Load on each exit", "", "| Exit | Width | People sent to it | Capacity | Use |", "|---|---|---|---|---|"]
    for e in data["exits"]:
        use = f"{_num(e.get('utilisation_percent'))} %" if e.get("utilisation_percent") is not None else "–"
        lines.append(f"| {e.get('exit')} ({_space_name(plan, str(e.get('space', '')))}) | {_num(e.get('width_m'))} m "
                     f"| {_num(e.get('load'))} | {_num(e.get('capacity'))} | {use} |")
    if data.get("unreachable_rooms"):
        names = ", ".join(_space_name(plan, r["room"]) for r in data["unreachable_rooms"])
        lines += ["", f"No exit reachable from: {names}."]
    return lines + [""]


def _blocked_routes_section(data: Any, plan: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(data, dict):
        return []
    lines = ["### If one route were blocked", ""]
    failures = data.get("single_points_of_failure") or []
    if not failures:
        return lines + [f"Blocking any one of the {data.get('elements_checked', 0)} corridors, exits and shared doors "
                        "still leaves every room a way out.", ""]
    for f in failures:
        rooms = ", ".join(_space_name(plan, r) for r in f.get("rooms_cut_off", []))
        lines.append(f"- Blocking {f.get('kind')} **{f.get('element')}** cuts off {f.get('people_cut_off')} people: {rooms}.")
    return lines + [""]


def _room_schedule_section(data: Any, plan: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(data, dict) or not data.get("per_floor"):
        return []
    lines = ["### Room schedule", "", "| Floor | Rooms | Area | People |", "|---|---|---|---|"]
    for f in data["per_floor"]:
        lines.append(f"| {f.get('floor')} | {f.get('rooms')} | {_num(f.get('area_m2'))} m² | {f.get('people')} |")
    mismatches = data.get("area_mismatches") or []
    if mismatches:
        lines += ["", f"Outline area differs from the declared area by more than {_num(data.get('tolerance_percent'))} %:"]
        lines += [f"- {_space_name(plan, m['space'])}: outline {_num(m['outline_area_m2'])} m², "
                  f"declared {_num(m['declared_area_m2'])} m² ({_num(m['difference_percent'])} %)." for m in mismatches]
    return lines + [""]
