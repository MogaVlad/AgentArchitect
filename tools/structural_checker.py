"""
Structural Checker — detects blocked rooms, dead ends, and anomalies.

Uses the pathfinding graph to identify structural issues in floor plans
that would affect evacuation safety.
"""

from typing import Dict, List
import config
from models.violations import Violation
from tools import p118_rules as p118
from tools.pathfinding import _build_graph, _find_exit_nodes, _dijkstra, _distance_between, _extract_plan_data, doorways, ways_onward


def _numbered(violations: List[dict]) -> List[dict]:
    """Ids S001, S002... per call, not from a shared counter: the same plan always gets
    the same ids, even when two runs happen at once."""
    for i, v in enumerate(violations, 1):
        v["id"] = f"S{i:03d}"
    return violations


def _make_violation(
    rule: str,
    article: str,
    severity: str,
    location: str,
    description: str,
    measured: float = None,
    threshold: float = None,
) -> dict:
    v = Violation(
        id="",  # set by _numbered
        rule=rule,
        article=article,
        severity=severity,
        location=location,
        description=description,
        measured_value=measured,
        threshold_value=threshold,
    )
    return v.to_dict()


MIN_OVERLAP_M2 = 0.01  # 10 x 10 cm: less than this is drawing noise, not an overlap


def _edges(polygon: list):
    return list(zip(polygon, polygon[1:] + polygon[:1]))


def _cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _crossing_x(p1, p2, q1, q2):
    """x where two edges cross through each other's middle; None when they only touch or don't meet."""
    d1, d2 = _cross(q1, q2, p1), _cross(q1, q2, p2)
    if d1 * d2 < 0 and _cross(p1, p2, q1) * _cross(p1, p2, q2) < 0:
        return p1[0] + d1 / (d1 - d2) * (p2[0] - p1[0])
    return None


def _spans(polygon: list, x: float):
    """The y intervals inside the polygon on the vertical line at x."""
    ys = sorted(a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])
                for a, b in _edges(polygon) if min(a[0], b[0]) < x < max(a[0], b[0]))
    return list(zip(ys[::2], ys[1::2]))


def _overlap_area(poly_a: list, poly_b: list) -> float:
    """Area shared by two outlines (any simple polygons, L- and U-shapes included).

    Cuts the plane into vertical strips at every vertex and edge crossing. Inside a strip no
    edges meet, so the overlap is trapezoids, measured exactly at the strip's middle.
    Shared walls and corners have no area, so they give 0.
    """
    xs = {p[0] for p in poly_a + poly_b}
    for p1, p2 in _edges(poly_a):
        for q1, q2 in _edges(poly_b):
            x = _crossing_x(p1, p2, q1, q2)
            if x is not None:
                xs.add(x)
    xs = sorted(xs)
    area = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        x = (x0 + x1) / 2
        overlap = sum(max(0.0, min(a1, b1) - max(a0, b0))
                      for a0, a1 in _spans(poly_a, x) for b0, b1 in _spans(poly_b, x))
        area += overlap * (x1 - x0)
    return area


def detect_blocked_rooms(inputs: Dict) -> List[dict]:
    """
    Detect rooms that have no reachable path to any exit.

    A blocked room is a critical safety hazard — occupants cannot evacuate.
    """
    violations = []
    plan_data = _extract_plan_data(inputs)
    graph = _build_graph(plan_data)
    exit_nodes = _find_exit_nodes(plan_data)

    if not exit_nodes:
        # If there are no exits at all, every room is blocked
        for room in plan_data.get("rooms", []):
            rid = room["id"]
            rname = room.get("name", rid)
            violations.append(_make_violation(
                rule="blocked_room",
                article=p118.ART_WAY_OUT,
                severity="critical",
                location=rid,
                description=(
                    f"Room '{rname}' is blocked — no exits exist in the building."
                ),
            ))
        return _numbered(violations)

    for room in plan_data.get("rooms", []):
        rid = room["id"]
        rname = room.get("name", rid)
        occupancy = room.get("occupancy", 0)

        dist, path = _dijkstra(graph, rid, exit_nodes)

        if dist == float("inf"):
            violations.append(_make_violation(
                rule="blocked_room",
                article=p118.ART_WAY_OUT,
                severity="critical",
                location=rid,
                description=(
                    f"Room '{rname}' (occupancy: {occupancy}) has no reachable "
                    f"path to any exit. Occupants cannot evacuate."
                ),
            ))

    return _numbered(violations)


def _dead_end_length(plan_data: dict, corridor: dict, way_out: str) -> float:
    """The walk from the corridor's farthest corner to its only way out. The corridor's whole
    length when the plan doesn't say where that way out is."""
    ways, polygon = doorways(plan_data, corridor["id"], way_out), corridor.get("polygon")
    if not polygon or None in ways:
        return corridor.get("length", 0.0)
    return round(max(min(_distance_between(corner, w) for w in ways) for corner in polygon), 2)


def detect_dead_ends(inputs: Dict) -> List[dict]:
    """
    Detect corridors with no way out, and dead-end corridors that are too long: those with only
    one way on towards an exit. A way on may be through a room (Art. 2.5.1.3 (3)).

    P118 allows a dead end up to the one-direction route length of the building's table
    (Art. 2.5.14.1 (2) a), so a shorter one is no finding.
    """
    violations = []
    plan_data = _extract_plan_data(inputs)
    limits = p118.limits_for(plan_data)
    limit = limits.one_direction
    graph = _build_graph(plan_data)

    exit_nodes = _find_exit_nodes(plan_data)
    if not exit_nodes:
        return []  # nobody can leave at all: detect_blocked_rooms says so

    for corridor in plan_data.get("corridors", []):
        cid = corridor["id"]
        cname = corridor.get("name", cid)
        if cid in exit_nodes:
            continue  # it holds an exit, so people in it can always leave

        onward = ways_onward(graph, exit_nodes, cid)
        if not onward:
            violations.append(_make_violation(
                rule="blocked_corridor",
                article=p118.ART_WAY_OUT,
                severity="major",
                location=cid,
                description=(
                    f"No door or opening in the plan leads from corridor '{cname}' towards an exit, "
                    f"so there is no way out of it."
                ),
            ))
            continue
        length = _dead_end_length(plan_data, corridor, onward[0]) if len(onward) == 1 else 0.0
        if length > limit * (1 - config.P118_BORDERLINE_TOLERANCE):
            over = length > limit
            violations.append(_make_violation(
                rule="dead_end_corridor" if over else "borderline_dead_end_corridor",
                article=limits.article,
                severity="major" if over else "info",
                location=cid,
                description=(
                    f"{'' if over else 'BORDERLINE: '}Corridor '{cname}' is a dead end. Its only way out is through "
                    f"'{onward[0]}', {length:.1f} m from its farthest corner. The limit for {limits.label} is {limit:g} m."
                ),
                measured=length,
                threshold=limit,
            ))

    return _numbered(violations)


def detect_anomalies(inputs: Dict) -> List[dict]:
    """
    Detect structural anomalies in the floor plan:
    - Rooms with no polygon / empty polygon
    - Zero-width corridors
    - Rooms with zero or negative area
    """
    violations = []
    plan_data = _extract_plan_data(inputs)

    # Check rooms
    for room in plan_data.get("rooms", []):
        rid = room["id"]
        rname = room.get("name", rid)
        polygon = room.get("polygon", [])
        area = room.get("area", 0.0)

        if not polygon or len(polygon) < 3:
            violations.append(_make_violation(
                rule="anomaly_missing_polygon",
                article="N/A",
                severity="minor",
                location=rid,
                description=(
                    f"Room '{rname}' has no polygon or fewer than 3 vertices "
                    f"({len(polygon)} vertices). Cannot render on canvas."
                ),
            ))

        if area <= 0:
            violations.append(_make_violation(
                rule="anomaly_invalid_area",
                article="N/A",
                severity="info",
                location=rid,
                description=(
                    f"Room '{rname}' has zero or negative area ({area}m²)."
                ),
                measured=area,
            ))

    # Check corridors
    for corridor in plan_data.get("corridors", []):
        cid = corridor["id"]
        cname = corridor.get("name", cid)
        width = corridor.get("width")
        length = corridor.get("length", 0.0)

        if width is not None and width <= 0:  # a missing width is the validator's missing_data
            violations.append(_make_violation(
                rule="anomaly_zero_width_corridor",
                article="N/A",
                severity="minor",
                location=cid,
                description=(
                    f"Corridor '{cname}' has zero or negative width ({width}m)."
                ),
                measured=width,
            ))

        if length <= 0:
            violations.append(_make_violation(
                rule="anomaly_zero_length_corridor",
                article="N/A",
                severity="info",
                location=cid,
                description=(
                    f"Corridor '{cname}' has zero or negative length ({length}m)."
                ),
                measured=length,
            ))

    # Check for overlapping rooms/corridors (by their outlines; shared walls don't count)
    all_polys = []
    for r in plan_data.get("rooms", []):
        poly = r.get("polygon", [])
        if poly and len(poly) >= 3:
            all_polys.append((r["id"], r.get("name", r["id"]), "room", poly, r.get("floor", 0)))
    for c in plan_data.get("corridors", []):
        poly = c.get("polygon", [])
        if poly and len(poly) >= 3:
            all_polys.append((c["id"], c.get("name", c["id"]), "corridor", poly, c.get("floor", 0)))

    for i in range(len(all_polys)):
        for j in range(i + 1, len(all_polys)):
            id_a, name_a, type_a, poly_a, floor_a = all_polys[i]
            id_b, name_b, type_b, poly_b, floor_b = all_polys[j]
            if floor_a != floor_b:
                continue  # one above the other
            area = _overlap_area(poly_a, poly_b)
            if area > MIN_OVERLAP_M2:
                violations.append(_make_violation(
                    rule="anomaly_overlapping_spaces",
                    article="N/A",
                    severity="minor",
                    location=f"{id_a}, {id_b}",
                    description=(
                        f"{type_a.title()} '{name_a}' ({id_a}) and "
                        f"{type_b.title()} '{name_b}' ({id_b}) overlap by about "
                        f"{area:.2f} m² — verify spatial layout."
                    ),
                ))

    # Check for rooms with no doors (sealed / inaccessible)
    door_connected_nodes = set()
    for door in plan_data.get("doors", []):
        for node_id in door.get("connects", []):
            door_connected_nodes.add(node_id)

    for room in plan_data.get("rooms", []):
        rid = room["id"]
        rname = room.get("name", rid)
        occupancy = room.get("occupancy", 0)
        if rid not in door_connected_nodes:
            violations.append(_make_violation(
                rule="anomaly_no_doors",
                article=p118.ART_WAY_OUT,
                severity="critical",
                location=rid,
                description=(
                    f"Room '{rname}' (occupancy: {occupancy}) has no doors — "
                    f"occupants cannot enter or exit the room."
                ),
            ))

    # Check doors referencing nonexistent rooms/corridors
    all_node_ids = set()
    for r in plan_data.get("rooms", []):
        all_node_ids.add(r["id"])
    for c in plan_data.get("corridors", []):
        all_node_ids.add(c["id"])

    for door in plan_data.get("doors", []):
        did = door.get("id", "")
        unknown = [n for n in door.get("connects", []) if n not in all_node_ids]
        if unknown:  # one finding per door, so merging by (rule, location) loses nothing
            violations.append(_make_violation(
                rule="anomaly_invalid_reference",
                article="N/A",
                severity="minor",
                location=did,
                description=(
                    f"Door '{did}' references nonexistent room/corridor "
                    + ", ".join(f"'{n}'" for n in unknown) + "."
                ),
            ))

    return _numbered(violations)
