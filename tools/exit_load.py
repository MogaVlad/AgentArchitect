"""
Exit load — which exit each room's occupants head for, and whether that exit can take them.

Every room's occupants are sent to the exit nearest to the room, measured the
same way the pathfinding tool measures travel distance. When several exits are
equally near (exits with no position in one space all sit at its centre), the
room's people are shared between them in proportion to their widths.

An exit's capacity is the number of lanes of people its width fits times the people one
lane takes (P118/1-2025 Art. 2.5.11.1 and 2.5.12.1). P118 itself asks this of the exits together,
which the P118 validator checks; one exit that gets more people than it fits is this tool's own
warning, so it is minor. An exit with no width gets no capacity and no finding here: the
validator reports the missing width.
"""

import math
from typing import Dict

from tools import p118_rules as p118
from tools.pathfinding import _dijkstra, _exit_points, _extract_plan_data, _route_graph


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
    limits = p118.limits_for(plan)
    graph = _route_graph(plan)
    exit_points = _exit_points(graph)

    loads: Dict[str, dict] = {}
    for ex in plan.get("exits", []):
        width = None if ex.get("width") is None else float(ex["width"])
        loads[ex["id"]] = {
            "exit": ex["id"],
            "space": ex.get("room_id", ""),
            "width_m": width,
            "capacity": None if width is None else p118.flows(width) * limits.people_per_flow,
            "load": 0.0,
            "rooms": [],
        }

    unreachable = []
    for room in plan.get("rooms", []):
        rid = room["id"]
        people = room.get("occupancy", 0) or 0
        if people <= 0:
            continue
        # ponytail: one search per exit, fine for plans with a handful of exits.
        to_exit = {n[1]: _dijkstra(graph, ("start", rid), {n})[0] for n in exit_points}
        dist = min(to_exit.values(), default=math.inf)
        if dist == math.inf:
            unreachable.append({"room": rid, "people": people})
            continue
        group = [loads[e] for e, d in to_exit.items() if round(d, 2) == round(dist, 2)]
        widths = [entry["width_m"] for entry in group]
        total_width = 0 if None in widths else sum(widths)  # an unknown width: share equally
        for entry in group:
            share = people * (entry["width_m"] / total_width if total_width > 0 else 1 / len(group))
            entry["load"] += share
            entry["rooms"].append({"room": rid, "people": round(share, 1), "distance_m": round(dist, 2)})

    violations = []
    for entry in loads.values():
        entry["load"] = round(entry["load"], 1)
        cap = entry["capacity"]
        entry["utilisation_percent"] = round(entry["load"] / cap * 100, 1) if cap else None
        if cap is not None and entry["load"] > cap:
            violations.append({
                "id": f"EL{len(violations) + 1:02d}",
                "rule": "exit_load",
                "article": p118.ART_FLOW_COUNT,
                "severity": "minor",
                "location": entry["exit"],
                "description": (
                    f"Exit '{entry['exit']}' is the nearest exit for {entry['load']:g} people "
                    f"({', '.join(r['room'] for r in entry['rooms'])}), but its {entry['width_m']:g} m width fits "
                    f"{p118.lanes_text(p118.flows(entry['width_m']))} of people, which takes {cap:g}. Some would have to "
                    f"use another exit."
                ),
                "measured_value": entry["load"],
                "threshold_value": cap,
            })

    return {
        "exits": sorted(loads.values(), key=lambda e: e["exit"]),
        "unreachable_rooms": unreachable,
        "violations": violations,
    }
