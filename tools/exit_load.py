"""
Exit load — which exit each room's occupants head for, and whether that exit can take them.

Every room's occupants are sent to the exit nearest to the room, along the
same shortest-route graph the pathfinding tool uses. When one space holds
several exits, its load is shared between them in proportion to their widths.

An exit's capacity is its width x P118_EXIT_CAPACITY_PER_METER (P118 Art. 3.6.9),
the same rule the P118 validator applies to the building as a whole.
"""

import math
from typing import Dict, List

import config
from tools.pathfinding import _build_graph, _dijkstra, _extract_plan_data, _find_exit_nodes

ARTICLE = "P118 Art. 3.6.9"
DEFAULT_EXIT_WIDTH = 1.2  # the validator's default when an exit has no width


def compute_exit_load(inputs: Dict) -> dict:
    """
    Returns:
        {
          "exits": [{"exit", "space", "width_m", "capacity", "load", "utilisation_percent",
                     "rooms": [{"room", "people", "distance_m"}]}],
          "unreachable_rooms": [{"room", "people"}],
          "violations": [Violation dicts for exits whose load exceeds their capacity],
        }
    """
    plan = _extract_plan_data(inputs)
    graph = _build_graph(plan)
    exit_nodes = _find_exit_nodes(plan)

    exits_by_space: Dict[str, List[dict]] = {}
    loads: Dict[str, dict] = {}
    for ex in plan.get("exits", []):
        width = float(ex.get("width", DEFAULT_EXIT_WIDTH) or 0)
        space = ex.get("room_id", "")
        exits_by_space.setdefault(space, []).append(ex)
        loads[ex["id"]] = {
            "exit": ex["id"],
            "space": space,
            "width_m": width,
            "capacity": round(width * config.P118_EXIT_CAPACITY_PER_METER, 1),
            "load": 0.0,
            "rooms": [],
        }

    unreachable = []
    for room in plan.get("rooms", []):
        rid = room["id"]
        people = room.get("occupancy", 0) or 0
        if people <= 0:
            continue
        dist, path = _dijkstra(graph, rid, exit_nodes) if rid in graph and exit_nodes else (math.inf, [])
        if not path:
            unreachable.append({"room": rid, "people": people})
            continue
        group = exits_by_space.get(path[-1], [])
        total_width = sum(loads[ex["id"]]["width_m"] for ex in group)
        for ex in group:
            entry = loads[ex["id"]]
            share = people * (entry["width_m"] / total_width if total_width > 0 else 1 / len(group))
            entry["load"] += share
            entry["rooms"].append({"room": rid, "people": round(share, 1), "distance_m": round(dist, 2)})

    violations = []
    for entry in loads.values():
        entry["load"] = round(entry["load"], 1)
        cap = entry["capacity"]
        entry["utilisation_percent"] = round(entry["load"] / cap * 100, 1) if cap > 0 else None
        if entry["load"] > cap:
            violations.append({
                "id": f"EL{len(violations) + 1:02d}",
                "rule": "exit_load",
                "article": ARTICLE,
                "severity": "major",
                "location": entry["exit"],
                "description": (
                    f"Exit '{entry['exit']}' is the nearest exit for {entry['load']:g} people "
                    f"({', '.join(r['room'] for r in entry['rooms'])}), but its {entry['width_m']:g} m width "
                    f"takes only {cap:g} ({config.P118_EXIT_CAPACITY_PER_METER} people per metre)."
                ),
                "measured_value": entry["load"],
                "threshold_value": cap,
            })

    return {
        "exits": sorted(loads.values(), key=lambda e: e["exit"]),
        "unreachable_rooms": unreachable,
        "violations": violations,
    }
