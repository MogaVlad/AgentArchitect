"""
Room schedule — the plan's spaces measured from their outlines.

For each room: the area measured from its polygon (shoelace formula), the area
declared in the plan, the difference, the occupancy and the floor area per person.
For each corridor: width x length compared with the outline's area.
Totals are given per floor and per room type.

Areas that differ from the declared value by more than P118_BORDERLINE_TOLERANCE
(the same 10 % margin the validator uses for borderline values) are listed under
"area_mismatches" so the plan data can be checked. No violations are reported:
this is a measurement of the plan data, not a P118 rule.
"""

from typing import Dict, List, Optional

import config
from tools.pathfinding import _extract_plan_data


def polygon_area(polygon: List) -> float:
    """Area of a simple polygon from its vertices (shoelace formula), in m²."""
    if not polygon or len(polygon) < 3:
        return 0.0
    total = 0.0
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def _difference_percent(measured: float, declared: float) -> Optional[float]:
    if measured <= 0 or declared <= 0:
        return None
    return round((measured - declared) / declared * 100, 1)


def build_room_schedule(inputs: Dict) -> dict:
    """
    Returns:
        {
          "rooms": [{"room", "name", "type", "floor", "outline_area_m2", "declared_area_m2",
                     "difference_percent", "occupancy", "area_per_person_m2"}],
          "corridors": [{"corridor", "outline_area_m2", "width_x_length_m2", "difference_percent"}],
          "per_floor": [{"floor", "rooms", "area_m2", "people"}],
          "per_type": [{"type", "rooms", "area_m2", "people"}],
          "area_mismatches": [{"space", "outline_area_m2", "declared_area_m2", "difference_percent"}],
          "tolerance_percent": 10.0,
        }
    """
    plan = _extract_plan_data(inputs)
    tolerance = config.P118_BORDERLINE_TOLERANCE * 100
    rooms, corridors, mismatches = [], [], []
    per_floor: Dict[int, dict] = {}
    per_type: Dict[str, dict] = {}

    for r in plan.get("rooms", []):
        measured = round(polygon_area(r.get("polygon", [])), 2)
        declared = float(r.get("area", 0) or 0)
        diff = _difference_percent(measured, declared)
        people = r.get("occupancy", 0) or 0
        area = declared if declared > 0 else measured  # the plan's own figure wins when it has one
        rooms.append({
            "room": r["id"],
            "name": r.get("name", r["id"]),
            "type": r.get("type", ""),
            "floor": r.get("floor", 0),
            "outline_area_m2": measured,
            "declared_area_m2": declared,
            "difference_percent": diff,
            "occupancy": people,
            "area_per_person_m2": round(area / people, 2) if people > 0 and area > 0 else None,
        })
        if diff is not None and abs(diff) > tolerance:
            mismatches.append({"space": r["id"], "outline_area_m2": measured,
                               "declared_area_m2": declared, "difference_percent": diff})
        for bucket, key in ((per_floor, r.get("floor", 0)), (per_type, r.get("type", "") or "unknown")):
            entry = bucket.setdefault(key, {"rooms": 0, "area_m2": 0.0, "people": 0})
            entry["rooms"] += 1
            entry["area_m2"] += area
            entry["people"] += people

    for c in plan.get("corridors", []):
        measured = round(polygon_area(c.get("polygon", [])), 2)
        nominal = round(float(c.get("width", 0) or 0) * float(c.get("length", 0) or 0), 2)
        diff = _difference_percent(measured, nominal)
        corridors.append({"corridor": c["id"], "outline_area_m2": measured,
                          "width_x_length_m2": nominal, "difference_percent": diff})
        if diff is not None and abs(diff) > tolerance:
            mismatches.append({"space": c["id"], "outline_area_m2": measured,
                               "declared_area_m2": nominal, "difference_percent": diff})

    def totals(bucket: Dict, label: str) -> List[dict]:
        return [{label: k, "rooms": v["rooms"], "area_m2": round(v["area_m2"], 2), "people": v["people"]}
                for k, v in sorted(bucket.items(), key=lambda kv: str(kv[0]))]

    return {
        "rooms": rooms,
        "corridors": corridors,
        "per_floor": totals(per_floor, "floor"),
        "per_type": totals(per_type, "type"),
        "area_mismatches": mismatches,
        "tolerance_percent": tolerance,
    }
