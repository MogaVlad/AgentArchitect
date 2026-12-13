"""
P118 Validator — Romanian fire safety regulation checks, against P118/1-2025.

- Length of the route to an exit
- Number of exits
- Capacity of the exits, and of the doors of each room
- Door and corridor widths
- Emergency lighting

The limits and their articles are in tools/p118_rules.py. Dead-end corridors are the
structural checker's job, so each one is reported once.
"""

from typing import Dict, List

import config
from models.violations import Violation
from tools import p118_rules as p118
from tools.pathfinding import _build_graph, _extract_plan_data, corridor_people, one_direction_rooms, room_routes


def _make_violation(
    rule: str,
    article: str,
    severity: str,
    location: str,
    description: str,
    measured: float = None,
    threshold: float = None,
) -> dict:
    if measured is not None:
        measured = round(measured, 2)
    v = Violation(
        id="",  # numbered by validate_p118 once every check has run
        rule=rule,
        article=article,
        severity=severity,
        location=location,
        description=description,
        measured_value=measured,
        threshold_value=threshold,
    )
    return v.to_dict()


def validate_p118(inputs: Dict) -> List[dict]:
    """
    Run all P118 validation checks on a floor plan.

    Args:
        inputs: Dict containing floor plan data, either directly or as
                {"floor_plan": {...}}

    Returns:
        List of Violation dicts.
    """
    violations = []
    plan = _extract_plan_data(inputs)
    limits = p118.limits_for(plan)
    checks = [
        _check_building_facts,
        _check_travel_distance,
        _check_exit_count,
        _check_exit_capacity,
        _check_room_exit_capacity,
        _check_door_widths,
        _check_corridor_widths,
        _check_emergency_lighting,
        _check_crowded_rooms,
    ]
    for check_fn in checks:
        try:
            violations.extend(check_fn(plan, limits))
        except Exception as e:
            violations.append(_make_violation(
                rule="validator_error",
                article="N/A",
                severity="info",
                location="building",
                description=f"Check '{check_fn.__name__}' failed: {e}",
            ))
    # Numbered per run, not by a shared counter: the same plan always gets the same ids,
    # even when two runs happen at once.
    for i, v in enumerate(violations, 1):
        v["id"] = f"V{i:03d}"
    return violations


def _people(plan: dict) -> int:
    return sum(r.get("occupancy", 0) or 0 for r in plan.get("rooms", []))


def _check_building_facts(plan: dict, limits: p118.Limits) -> List[dict]:
    """The limits depend on the building's use and fire stability level, so a plan without them is told."""
    if not limits.missing or not plan.get("rooms"):
        return []
    names = {"building_use": "what the building is used for", "fire_stability_level": "its fire stability level (I to V)"}
    return [_make_violation(
        rule="missing_data",
        article="N/A",
        severity="minor",
        location="building",
        description=(
            f"The plan doesn't say {' or '.join(names[m] for m in limits.missing)}. P118's limits depend on it, "
            f"so the ones for {limits.label} were used."
        ),
    )]


def _length_is_free(plan: dict, limits: p118.Limits) -> bool:
    """Art. 2.5.1.2 (3) and 2.5.3.1 (2) a: with very few people, the length of the route isn't limited."""
    people = _people(plan)
    one_exit = len(plan.get("exits", [])) == 1 and not limits.always_two_routes
    return people <= p118.LENGTH_FREE_PEOPLE or (one_exit and people <= p118.ONE_ROUTE_ANY_LENGTH)


def _check_travel_distance(plan: dict, limits: p118.Limits) -> List[dict]:
    """
    Art. 2.5.14.1, with the lengths of the building's own table (see p118_rules.USES).

    A route is measured from the farthest point of the room. Art. 2.5.14.3 (2) b leaves out the
    walk inside a room that is no longer than the one-direction limit, but the standard's figure 15
    allows this only for rooms with fire-resistant walls. Plans don't describe walls, so a route that is
    fine only when measured from the door is reported as something to confirm.
    """
    violations = []
    one_way_rooms, all_routes = one_direction_rooms(plan), room_routes(plan)
    free = _length_is_free(plan, limits)

    for room in plan.get("rooms", []):
        rid, name = room["id"], room.get("name", room["id"])
        routes = all_routes.get(rid, [])
        if not routes:
            violations.append(_make_violation(
                rule="travel_distance",
                article=p118.ART_WAY_OUT,
                severity="critical",
                location=rid,
                description=f"Room '{name}' has no reachable exit.",
            ))
            continue
        if free or not room.get("occupancy"):
            continue  # nobody works there, or too few people for a length limit

        one_way = rid in one_way_rooms
        limit = limits.one_direction if one_way else limits.two_directions
        ways = "in one direction only" if one_way else "in two directions"
        rule_text = f"the {limit:g} m limit for {limits.label} when people can leave {ways}"
        dist = min(inside + onward for inside, onward in routes)
        from_door = min((onward for inside, onward in routes if inside <= limits.one_direction), default=None)

        if dist > limit and from_door is not None and from_door <= limit:
            violations.append(_make_violation(
                rule="travel_distance",
                article=limits.article,
                severity="minor",
                location=rid,
                description=(
                    f"Room '{name}' is {dist:.1f} m from an exit measured from its farthest corner, over {rule_text}. "
                    f"Measured from the door it is {from_door:.1f} m, which is allowed if the room's walls are "
                    f"fire-resistant ({p118.article('2.5.14.3')}). Confirm the walls."
                ),
                measured=dist,
                threshold=limit,
            ))
        elif dist > limit:
            violations.append(_make_violation(
                rule="travel_distance",
                article=limits.article,
                severity="critical",
                location=rid,
                description=f"Room '{name}' is {dist:.1f} m from the nearest exit, over {rule_text}.",
                measured=dist,
                threshold=limit,
            ))
        elif not one_way and len(routes) == 1 and routes[0][0] > limits.one_direction:
            # Until its only door, the walk has one direction, whatever the corridor offers.
            violations.append(_make_violation(
                rule="travel_distance",
                article=p118.ART_ROUTE_LENGTH,
                severity="critical",
                location=rid,
                description=(
                    f"Room '{name}' has one way out, {routes[0][0]:.1f} m from its farthest corner, over the "
                    f"{limits.one_direction:g} m limit for {limits.label} when people can leave in one direction only."
                ),
                measured=routes[0][0],
                threshold=limits.one_direction,
            ))
        elif dist > limit * (1 - config.P118_BORDERLINE_TOLERANCE):
            violations.append(_make_violation(
                rule="borderline_travel_distance",
                article=limits.article,
                severity="info",
                location=rid,
                description=f"BORDERLINE: Room '{name}' is {dist:.1f} m from the nearest exit, close to {rule_text}.",
                measured=dist,
                threshold=limit,
            ))

    return violations


def _check_exit_count(plan: dict, limits: p118.Limits) -> List[dict]:
    """Art. 2.5.3.1: two ways out, unless there are few people or the route is short."""
    exits, people = len(plan.get("exits", [])), _people(plan)
    if exits >= 2 or not plan.get("rooms"):
        return []
    if exits == 0:
        why, needed = "The plan has no exit.", 1
    else:
        needed = 2
        if limits.always_two_routes:
            why = f"{limits.label[0].upper()}{limits.label[1:]} always needs two exits, because some people in it can't leave on their own."
        elif people <= p118.ONE_ROUTE_ANY_LENGTH:
            return []
        elif people >= p118.ONE_ROUTE_MAX_PEOPLE:
            why = f"One exit is allowed only for fewer than {p118.ONE_ROUTE_MAX_PEOPLE} people, and this floor has {people}."
        else:
            routes = room_routes(plan)
            far = [
                r.get("name", r["id"]) for r in plan["rooms"] if r.get("occupancy")
                and not _within(routes.get(r["id"], []), limits.one_direction)
            ]
            if not far:
                return []
            why = (
                f"With {people} people, one exit is allowed only if every route is at most {limits.one_direction:g} m "
                f"for {limits.label}. Longer: {', '.join(far)}."
            )
    return [_make_violation(
        rule="exit_count",
        article=p118.ART_ROUTE_COUNT,
        severity="critical",
        location="building",
        description=f"{why} The plan has {exits} and needs at least {needed}.",
        measured=float(exits),
        threshold=float(needed),
    )]


def _within(routes: list, limit: float) -> bool:
    """Whether a room has a route within the limit, measured from its door when the walk inside is short enough."""
    return any(inside + onward <= limit or (inside <= limit and onward <= limit) for inside, onward in routes)


def _check_exit_capacity(plan: dict, limits: p118.Limits) -> List[dict]:
    """
    Art. 2.5.12.1: the exits together must be wide enough for everyone. The exit_load tool
    looks at each exit on its own.
    """
    exits, people = plan.get("exits", []), _people(plan)
    # An exit without a width is reported as missing data by _check_door_widths;
    # the total can't be known until it has one.
    if not exits or any(ex.get("width") is None for ex in exits) or people <= p118.CALCULATED_ABOVE:
        return []
    lanes, needed = sum(p118.flows(ex["width"]) for ex in exits), p118.flows_needed(people, limits)
    if lanes >= needed:
        return []
    return [_make_violation(
        rule="exit_capacity",
        article=p118.ART_FLOW_COUNT,
        severity="critical",
        location="building",
        description=(
            f"The exits are too narrow for {people} people. They fit {p118.lanes_text(lanes)} of people side by side, and "
            f"{p118.lanes_text(needed)} are needed at {limits.people_per_flow} people per lane for {limits.label}."
        ),
        measured=float(people),
        threshold=float(lanes * limits.people_per_flow),
    )]


def _ways_out_of(plan: dict, rid: str) -> list:
    """The doors of a room plus its own exits."""
    return ([d for d in plan.get("doors", []) if rid in d.get("connects", [])]
            + [ex for ex in plan.get("exits", []) if ex.get("room_id") == rid])


def _check_room_exit_capacity(plan: dict, limits: p118.Limits) -> List[dict]:
    """Art. 2.5.12.1 (4): the same calculation for each room. Rooms that need one lane are covered by the door widths."""
    violations = []
    for room in plan.get("rooms", []):
        rid, people = room["id"], room.get("occupancy", 0) or 0
        widths = [w.get("width") for w in _ways_out_of(plan, rid)]
        needed = p118.flows_needed(people, limits)
        if needed < 2 or not widths or None in widths:
            continue
        lanes = sum(p118.flows(w) for w in widths)
        if lanes < needed:
            violations.append(_make_violation(
                rule="room_exit_capacity",
                article=p118.ART_FLOW_COUNT,
                severity="critical",
                location=rid,
                description=(
                    f"The doors of room '{room.get('name', rid)}' ({p118.widths_text(widths)}) are too narrow for {people} "
                    f"people. They fit {p118.lanes_text(lanes)} of people, and {p118.lanes_text(needed)} are needed."
                ),
                measured=float(people),
                threshold=float(lanes * limits.people_per_flow),
            ))
    return violations


def _missing_width(what: str, element_id: str) -> dict:
    """A width the plan doesn't give is reported, not assumed to meet the limit."""
    return _make_violation(
        rule="missing_data",
        article="N/A",
        severity="minor",
        location=element_id,
        description=f"{what} has no width in the plan, so its width can't be checked.",
    )


def _check_door_widths(plan: dict, limits: p118.Limits) -> List[dict]:
    """
    Art. 2.5.11.1: an escape door lets at least one lane of people through, 0.80 m.
    Escape routes are calculated for more than 5 people (Art. 2.5.8.1), so the only door of a
    room with 5 people or fewer isn't checked.
    """
    violations = []
    minimum = p118.width_for(1)
    graph = _build_graph(plan)
    small = {
        r["id"] for r in plan.get("rooms", [])
        if (r.get("occupancy", 0) or 0) <= p118.CALCULATED_ABOVE and len(graph.get(r["id"], {})) <= 1
    }

    for door in plan.get("doors", []):
        width, door_id, connects = door.get("width"), door.get("id", ""), door.get("connects", [])
        is_exit = door.get("is_exit", False)
        if width is None:
            violations.append(_missing_width(f"Door '{door_id}'", door_id))
        elif width < minimum and (is_exit or not small & set(connects)):
            violations.append(_make_violation(
                rule="door_width",
                article=p118.ART_FLOW_WIDTH,
                severity="critical" if is_exit else "major",
                location=f"{door_id} ({' ↔ '.join(connects)})",
                description=(
                    f"Door '{door_id}' is {width:g} m wide, below the {minimum:.2f} m that one lane of people needs."
                ),
                measured=width,
                threshold=minimum,
            ))

    # Also check exit widths (from exits list, not doors)
    for ex in plan.get("exits", []):
        width, ex_id = ex.get("width"), ex.get("id", "")
        if width is None:
            violations.append(_missing_width(f"Exit '{ex_id}'", ex_id))
        elif width < minimum:
            violations.append(_make_violation(
                rule="door_width",
                article=p118.ART_FLOW_WIDTH,
                severity="critical",
                location=ex_id,
                description=f"Exit '{ex_id}' is {width:g} m wide, below the {minimum:.2f} m that one lane of people needs.",
                measured=width,
                threshold=minimum,
            ))

    return violations


def _check_corridor_widths(plan: dict, limits: p118.Limits) -> List[dict]:
    """
    Art. 2.5.15.1.1: a corridor needs the width of the lanes of people who use it, at least one.
    Everyone is taken to walk to their nearest exit, as in the exit_load tool.
    """
    violations = []
    people_in = corridor_people(plan)
    art = p118.article("2.5.15.1.1")

    for corridor in plan.get("corridors", []):
        width, cid = corridor.get("width"), corridor.get("id", "")
        name = corridor.get("name", cid)
        people = people_in.get(cid, 0)
        lanes = p118.flows_needed(people, limits)
        minimum = p118.width_for(lanes)
        need = f"{minimum:.2f} m that {people:g} people need" if lanes > 1 else f"{minimum:.2f} m that one lane of people needs"

        if width is None:
            violations.append(_missing_width(f"Corridor '{name}'", cid))
        elif width < minimum:
            violations.append(_make_violation(
                rule="corridor_width",
                article=art,
                severity="major",
                location=cid,
                description=f"Corridor '{name}' is {width:g} m wide, below the {need}.",
                measured=width,
                threshold=minimum,
            ))
        elif width < minimum * (1 + config.P118_BORDERLINE_TOLERANCE):
            violations.append(_make_violation(
                rule="borderline_corridor_width",
                article=art,
                severity="info",
                location=cid,
                description=f"BORDERLINE: Corridor '{name}' is {width:g} m wide, just above the {need}.",
                measured=width,
                threshold=minimum,
            ))

    return violations


def _check_emergency_lighting(plan: dict, limits: p118.Limits) -> List[dict]:
    """Art. 2.5.16.1 (3): escape routes have emergency lighting. Here: every corridor."""
    violations = []
    for corridor in plan.get("corridors", []):
        cid, lit = corridor["id"], corridor.get("emergency_lighting")
        name = corridor.get("name", cid)
        if lit:
            continue
        violations.append(_make_violation(
            rule="emergency_lighting",
            article=p118.ART_LIGHTING,
            severity="minor" if lit is None else "major",
            location=cid,
            description=(
                f"The plan doesn't say whether corridor '{name}' has emergency lighting. Escape routes must have it."
                if lit is None else
                f"Corridor '{name}' has no emergency lighting. Escape routes must have it."
            ),
        ))
    return violations


def _check_crowded_rooms(plan: dict, limits: p118.Limits) -> List[dict]:
    """Definition 73: big, dense rooms ("săli aglomerate") have stricter rules, which aren't checked here."""
    violations = []
    for room in plan.get("rooms", []):
        people, area = room.get("occupancy", 0) or 0, room.get("area", 0) or 0
        at = p118.CROWDED_PEOPLE if (room.get("floor", 0) or 0) == 0 else p118.CROWDED_PEOPLE_OTHER_FLOOR
        if people >= at and area <= people * p118.CROWDED_AREA_PER_PERSON:
            violations.append(_make_violation(
                rule="crowded_room",
                article=p118.ART_CROWDED,
                severity="minor",
                location=room["id"],
                description=(
                    f"Room '{room.get('name', room['id'])}' has {people} people, so P118 treats it as a crowded room "
                    f"with stricter rules of its own. This tool doesn't check those."
                ),
                measured=float(people),
                threshold=float(at),
            ))
    return violations
