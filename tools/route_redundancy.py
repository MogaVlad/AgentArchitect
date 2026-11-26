"""
Blocked route check — what if one corridor, exit or shared door were blocked by fire or smoke?

Each element is taken out of the route graph in turn (the same graph the
pathfinding tool uses), and the rooms that could reach an exit before but
can't any more are listed. Elements that cut nobody off are not listed.

Blocking a room's own door always cuts that room off, so a door is only listed
when it also cuts off rooms on the far side of it.

This is a what-if analysis, not a P118 rule, so it reports no violations.
"""

from collections import deque
from typing import Dict, Iterable, List, Optional, Set, Tuple

from tools.pathfinding import _build_graph, _extract_plan_data, _find_exit_nodes


def _reachable(
    graph: Dict[str, Dict[str, float]],
    exits: Iterable[str],
    skip_node: Optional[str] = None,
    skip_edge: Optional[Tuple[str, str]] = None,
) -> Set[str]:
    """Nodes that can reach any exit node (breadth-first search back from the exits)."""
    start = [e for e in exits if e in graph and e != skip_node]
    seen = set(start)
    queue = deque(start)
    while queue:
        u = queue.popleft()
        for v in graph.get(u, {}):
            if v == skip_node or v in seen:
                continue
            if skip_edge and {u, v} == set(skip_edge):
                continue
            seen.add(v)
            queue.append(v)
    return seen


def check_route_redundancy(inputs: Dict) -> dict:
    """
    Returns:
        {
          "elements_checked": int,
          "single_points_of_failure": [{"element", "kind", "rooms_cut_off", "people_cut_off"}],
          "rooms_without_alternative_route": [{"room", "depends_on": [element ids]}],
        }
    """
    plan = _extract_plan_data(inputs)
    graph = _build_graph(plan)
    exit_nodes = _find_exit_nodes(plan)
    people = {r["id"]: r.get("occupancy", 0) or 0 for r in plan.get("rooms", [])}
    room_ids = set(people)

    baseline = _reachable(graph, exit_nodes) & room_ids
    exits_per_space: Dict[str, int] = {}
    for ex in plan.get("exits", []):
        exits_per_space[ex.get("room_id", "")] = exits_per_space.get(ex.get("room_id", ""), 0) + 1

    # Doors per pair of spaces: blocking one of two parallel doors cuts nothing.
    door_pairs: Dict[frozenset, int] = {}
    for d in plan.get("doors", []):
        if len(d.get("connects", [])) == 2:
            key = frozenset(d["connects"])
            door_pairs[key] = door_pairs.get(key, 0) + 1

    results: List[dict] = []
    checked = 0

    def record(element: str, kind: str, cut: Set[str]) -> None:
        if cut:
            results.append({
                "element": element,
                "kind": kind,
                "rooms_cut_off": sorted(cut),
                "people_cut_off": sum(people[r] for r in cut),
            })

    for c in plan.get("corridors", []):
        checked += 1
        record(c["id"], "corridor", baseline - _reachable(graph, exit_nodes, skip_node=c["id"]) - {c["id"]})

    for ex in plan.get("exits", []):
        checked += 1
        space = ex.get("room_id", "")
        remaining = exit_nodes if exits_per_space.get(space, 0) > 1 else exit_nodes - {space}
        record(ex["id"], "exit", baseline - _reachable(graph, remaining))

    for d in plan.get("doors", []):
        connects = d.get("connects", [])
        if len(connects) != 2:
            continue
        checked += 1
        if door_pairs.get(frozenset(connects), 0) > 1:
            continue
        cut = baseline - _reachable(graph, exit_nodes, skip_edge=(connects[0], connects[1]))
        record(d["id"], "door", cut - set(connects))

    results.sort(key=lambda r: (-r["people_cut_off"], r["element"]))

    depends: Dict[str, List[str]] = {}
    for r in results:
        for room in r["rooms_cut_off"]:
            depends.setdefault(room, []).append(r["element"])

    return {
        "elements_checked": checked,
        "single_points_of_failure": results,
        "rooms_without_alternative_route": [
            {"room": room, "depends_on": sorted(els)} for room, els in sorted(depends.items())
        ],
    }
