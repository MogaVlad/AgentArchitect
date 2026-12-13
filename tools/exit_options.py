"""
New exit check — where could another exit go, and which findings would it really remove?

Every wall that faces outside gets a trial exit in its middle, one at a time, as wide as the
lanes of people the exits still lack (P118's minimum of one lane when they lack none). The P118, dead-end and exit load checks then run again on that
plan, and the findings that are gone are listed. The plan itself is never changed.

This is a what-if analysis, so it reports no violations.
"""

import math
from typing import Dict, List, Tuple

from tools import p118_rules as p118
from tools.exit_load import compute_exit_load
from tools.p118_validator import validate_p118
from tools.pathfinding import _extract_plan_data, find_all_travel_distances
from tools.structural_checker import detect_dead_ends

Point = Tuple[float, float]

NOTE = (
    "Each option was measured alone, with one new exit. Combinations weren't measured. "
    "Sides are as seen on the drawing: x grows to the right and y grows downwards."
)


def _ray_hits(origin: Point, direction: Point, polygon: List[Point]) -> bool:
    """Whether a ray meets the polygon's outline."""
    (ox, oy), (dx, dy) = origin, direction
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        ex, ey = bx - ax, by - ay
        det = ex * dy - ey * dx
        if abs(det) < 1e-12:
            continue  # parallel
        along_ray = (ex * (ay - oy) - ey * (ax - ox)) / det
        along_edge = (dx * (ay - oy) - dy * (ax - ox)) / det
        if along_ray > 0 and 0 <= along_edge <= 1:
            return True
    return False


def _outside_walls(polygon: List[Point], polygons: List[List[Point]], min_length: float) -> List[Tuple[Point, Point, str]]:
    """The stretches (start, end, side) of a space's outline with nothing in front of them.

    A stretch also needs a clear view 30 degrees to each side of its middle, so the end of a
    narrow gap between two rooms doesn't count as outside."""
    area = sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]))
    turn = 1 if area > 0 else -1
    walls = []
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        length = math.hypot(bx - ax, by - ay)
        if length < min_length:
            continue
        ux, uy = (bx - ax) / length, (by - ay) / length
        nx, ny = uy * turn, -ux * turn  # points away from the space

        def clear(t: float, degrees: float = 0) -> bool:
            c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
            start = (ax + ux * t + nx * 1e-6, ay + uy * t + ny * 1e-6)
            return not any(_ray_hits(start, (nx * c - ny * s, nx * s + ny * c), p) for p in polygons)

        # What is in front of the wall can only change where a corner lies opposite it.
        cuts = {0.0, length}
        for p in polygons:
            cuts |= {t for t in ((x - ax) * ux + (y - ay) * uy for x, y in p) if 1e-6 < t < length - 1e-6}
        ordered = sorted(cuts)
        stretches: List[List[float]] = []
        for t0, t1 in zip(ordered, ordered[1:]):
            if t1 - t0 < 1e-6 or not clear((t0 + t1) / 2):
                continue
            if stretches and abs(stretches[-1][1] - t0) < 1e-6:
                stretches[-1][1] = t1
            else:
                stretches.append([t0, t1])
        side = ("right" if nx > 0 else "left") if abs(nx) >= abs(ny) else ("bottom" if ny > 0 else "top")
        for t0, t1 in stretches:
            middle = (t0 + t1) / 2 + 1e-4  # not exactly opposite a corner
            if t1 - t0 >= min_length and clear(middle, 30) and clear(middle, -30):
                walls.append(((ax + ux * t0, ay + uy * t0), (ax + ux * t1, ay + uy * t1), side))
    return walls


def _findings(plan: dict) -> set:
    found = validate_p118(plan) + detect_dead_ends(plan) + compute_exit_load(plan)["violations"]
    return {(v["rule"], v["location"]) for v in found if v["severity"] != "info"}


def find_exit_options(inputs: Dict) -> dict:
    """
    Returns:
        {
          "new_exit_width_m": float,
          "note": str,
          "options": [{"space", "side", "wall": [start, end], "exit_at", "would_resolve": ["rule at location"],
                       "would_add": [...], "new_travel_m": {room: distance}}],   best first
          "outside_walls_where_an_exit_resolves_nothing": ["R1 left"],
          "spaces_without_an_outside_wall": [ids],
        }
    """
    plan = _extract_plan_data(inputs)
    spaces = [s for s in plan.get("rooms", []) + plan.get("corridors", []) if len(s.get("polygon") or []) >= 3]
    polygons = {s["id"]: [(float(p[0]), float(p[1])) for p in s["polygon"]] for s in spaces}
    people = sum(r.get("occupancy", 0) or 0 for r in plan.get("rooms", []))
    lanes = sum(p118.flows(ex.get("width")) for ex in plan.get("exits", []))
    width = p118.width_for(p118.flows_needed(people, p118.limits_for(plan)) - lanes)
    before, distances = _findings(plan), find_all_travel_distances(plan)

    options, useless, inside = [], [], []
    for sid, polygon in polygons.items():
        walls = _outside_walls(polygon, list(polygons.values()), width)
        if not walls:
            inside.append(sid)
        for start, end, side in walls:
            position = [round((start[0] + end[0]) / 2, 2), round((start[1] + end[1]) / 2, 2)]
            trial = {"id": "NEW", "room_id": sid, "position": position, "width": width, "leads_outside": True}
            changed = {**plan, "exits": plan.get("exits", []) + [trial]}
            after = _findings(changed)
            resolved = sorted(before - after)
            if not resolved:
                useless.append(f"{sid} {side}")
                continue
            options.append({
                "space": sid,
                "side": side,
                "wall": [[round(c, 2) for c in start], [round(c, 2) for c in end]],
                "exit_at": position,
                "would_resolve": [f"{rule} at {where}" for rule, where in resolved],
                "would_add": [f"{rule} at {where}" for rule, where in sorted(after - before)],
                "new_travel_m": {
                    room: d for room, d in find_all_travel_distances(changed).items()
                    if d != distances.get(room) and math.isfinite(d)
                },
            })
    options.sort(key=lambda o: (len(o["would_add"]) - len(o["would_resolve"]), o["space"]))
    return {
        "new_exit_width_m": width,
        "note": NOTE,
        "options": options,
        "outside_walls_where_an_exit_resolves_nothing": useless,
        "spaces_without_an_outside_wall": inside,
    }
