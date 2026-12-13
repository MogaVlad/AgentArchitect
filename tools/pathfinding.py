"""
Pathfinding module — BFS/Dijkstra on room-corridor-exit graph.

Builds an adjacency graph from FloorPlan data and computes shortest
evacuation paths from any room to the nearest exit.
"""

from typing import Dict, List, Tuple, Optional, Set
import heapq
import math

from models.floor_plan import FloorPlan


def _centroid(polygon: list) -> Tuple[float, float]:
    """Compute the centroid of a polygon given as list of (x, y) tuples/lists."""
    if not polygon:
        return (0.0, 0.0)
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _distance_between(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    """Euclidean distance between two points."""
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)


def _build_graph(plan_data: dict) -> Dict[str, Dict[str, float]]:
    """
    Build a weighted adjacency graph from floor plan data.

    Nodes = room IDs + corridor IDs.
    Edges from doors (door.connects links two nodes) and corridor.connects.
    Weight = Euclidean distance between polygon centroids of connected nodes.
    """
    graph: Dict[str, Dict[str, float]] = {}

    # Collect centroids for all rooms and corridors
    centroids: Dict[str, Tuple[float, float]] = {}

    for room in plan_data.get("rooms", []):
        rid = room["id"]
        graph.setdefault(rid, {})
        centroids[rid] = _centroid(room.get("polygon", []))

    for corridor in plan_data.get("corridors", []):
        cid = corridor["id"]
        graph.setdefault(cid, {})
        centroids[cid] = _centroid(corridor.get("polygon", []))

    # Add edges from doors — each door connects exactly two nodes.
    # Doors are the ONLY way to connect rooms to corridors (physical passageways).
    for door in plan_data.get("doors", []):
        connects = door.get("connects", [])
        if len(connects) == 2:
            a, b = connects[0], connects[1]
            if a in centroids and b in centroids:
                dist = _distance_between(centroids[a], centroids[b])
                graph.setdefault(a, {})[b] = dist
                graph.setdefault(b, {})[a] = dist

    # Connect corridors to each other via corridor.connects (open passages).
    # Room-to-corridor edges are NOT created here — those require doors above.
    corridor_ids = {c["id"] for c in plan_data.get("corridors", [])}
    for corridor in plan_data.get("corridors", []):
        cid = corridor["id"]
        for node_id in corridor.get("connects", []):
            if node_id in corridor_ids and node_id != cid:
                if node_id in centroids and cid in centroids:
                    if node_id not in graph.get(cid, {}):
                        dist = _distance_between(centroids[cid], centroids[node_id])
                        graph.setdefault(cid, {})[node_id] = dist
                        graph.setdefault(node_id, {})[cid] = dist

    return graph


def _position(item: dict) -> Optional[Tuple[float, float]]:
    """A door's or exit's `position` as (x, y), or None when it is missing or unreadable."""
    pos = item.get("position")
    try:
        return (float(pos[0]), float(pos[1]))
    except (TypeError, ValueError, IndexError):
        return None


def _passage_point(a: list, b: list) -> Optional[Tuple[float, float]]:
    """Where two corridors that touch or overlap meet: the centre of their bounding boxes' overlap.
    None when they don't touch (the plan format gives passages no position).
    ponytail: bounding boxes, so an L-shaped corridor can place the passage off its real joint;
    upgrade path is intersecting the polygons themselves."""
    if not a or not b:
        return None
    x0, x1 = max(min(p[0] for p in a), min(p[0] for p in b)), min(max(p[0] for p in a), max(p[0] for p in b))
    y0, y1 = max(min(p[1] for p in a), min(p[1] for p in b)), min(max(p[1] for p in a), max(p[1] for p in b))
    return ((x0 + x1) / 2, (y0 + y1) / 2) if x0 <= x1 and y0 <= y1 else None


def _route_graph(plan_data: dict) -> Dict[tuple, Dict[tuple, float]]:
    """
    Graph for measuring the walk to an exit. `_build_graph` stays the topology graph the
    other checks use; this one is only for distances.

    Nodes are points:
    - (kind, id, space): a doorway ("door" or corridor-to-corridor "pass") or an exit, seen from
      inside `space`. Every pair of points in one space is joined by a straight line.
      Both sides of a doorway sit at its position, so crossing it costs nothing.
    - ("start", space): joined to each point of the space by the distance from the space's
      farthest polygon vertex to that point.

    A door or exit without a position falls back to the old centroid behaviour: it sits at the
    centroid of the space it is seen from, and crossing a door costs the centroid-to-centroid distance.
    A corridor-to-corridor passage has no position in the plan format: it sits where the two
    corridors touch (`_passage_point`), or falls back the same way when they don't touch.

    ponytail: straight lines inside a space can cut across the inside corner of an L-shaped
    space, so distances there are underestimated. Upgrade path: a visibility graph over the polygon.
    """
    spaces = plan_data.get("rooms", []) + plan_data.get("corridors", [])
    polygons = {s["id"]: s.get("polygon") or [] for s in spaces}
    centroids = {sid: _centroid(poly) for sid, poly in polygons.items()}
    graph: Dict[tuple, Dict[tuple, float]] = {}
    points: Dict[tuple, Tuple[float, float]] = {}

    def link(u: tuple, v: tuple, w: float) -> None:
        graph.setdefault(u, {})[v] = w
        graph.setdefault(v, {})[u] = w

    def crossing(key: tuple, a: str, b: str, pos: Optional[Tuple[float, float]]) -> None:
        points[key + (a,)] = pos or centroids[a]
        points[key + (b,)] = pos or centroids[b]
        link(key + (a,), key + (b,), 0.0 if pos else _distance_between(centroids[a], centroids[b]))

    for i, door in enumerate(plan_data.get("doors", [])):
        connects = door.get("connects", [])
        if len(connects) == 2 and connects[0] in centroids and connects[1] in centroids:
            crossing(("door", i), connects[0], connects[1], _position(door))

    corridor_ids = {c["id"] for c in plan_data.get("corridors", [])}
    passages = {
        tuple(sorted((c["id"], other)))
        for c in plan_data.get("corridors", [])
        for other in c.get("connects", [])
        if other in corridor_ids and other != c["id"]
    }
    for a, b in sorted(passages):
        crossing(("pass", a + "|" + b), a, b, _passage_point(polygons[a], polygons[b]))

    for ex in plan_data.get("exits", []):
        space = ex.get("room_id", "")
        if space in centroids:
            points[("exit", ex.get("id", ""), space)] = _position(ex) or centroids[space]

    by_space: Dict[str, List[tuple]] = {}
    for node in points:
        by_space.setdefault(node[-1], []).append(node)
    for space, nodes in by_space.items():
        for i, u in enumerate(nodes):
            graph.setdefault(u, {})
            for v in nodes[i + 1:]:
                link(u, v, _distance_between(points[u], points[v]))
        # Start nodes get no incoming edges, so one graph serves every room.
        graph[("start", space)] = {
            n: max((_distance_between(v, points[n]) for v in polygons[space]), default=0.0) for n in nodes
        }
    return graph


def _exit_points(graph: Dict[tuple, Dict[tuple, float]]) -> Set[tuple]:
    return {n for n in graph if n[0] == "exit"}


def _spaces_on(path: List[tuple]) -> List[str]:
    """A route-graph path as the room and corridor ids it passes through."""
    spaces: List[str] = []
    for node in path:
        if not spaces or spaces[-1] != node[-1]:
            spaces.append(node[-1])
    return spaces


def _find_exit_nodes(plan_data: dict) -> Set[str]:
    """
    Identify nodes (rooms or corridors) that have exits attached.
    An exit's room_id tells us which node leads outside.
    """
    exit_nodes: Set[str] = set()
    for ex in plan_data.get("exits", []):
        room_id = ex.get("room_id", "")
        if room_id:
            exit_nodes.add(room_id)
    return exit_nodes


def ways_onward(graph: dict, exit_nodes: Set[str], space: str, blocked: Set[str] = frozenset()) -> List[str]:
    """The neighbours of a space from which an exit can be reached without coming back through it
    (or through a `blocked` space). Rooms count: P118/1-2025 Art. 2.5.1.3 (3) lets people escape
    through an adjoining room."""
    def reaches_exit(start: str) -> bool:
        seen, todo = {space, start, *blocked}, [start]
        while todo:
            u = todo.pop()
            if u in exit_nodes:
                return True
            for v in graph.get(u, {}):
                if v not in seen:
                    seen.add(v)
                    todo.append(v)
        return False

    return [n for n in graph.get(space, {}) if n not in blocked and reaches_exit(n)]


def doorways(plan_data: dict, a: str, b: str) -> List[Optional[Tuple[float, float]]]:
    """Where you can walk between two spaces: their doors, or the spot where two corridors touch.
    None stands for a place the plan doesn't give."""
    found = [_position(d) for d in plan_data.get("doors", []) if sorted(d.get("connects", [])) == sorted([a, b])]
    if found:
        return found
    polygons = {s["id"]: s.get("polygon") for s in plan_data.get("rooms", []) + plan_data.get("corridors", [])}
    return [_passage_point(polygons.get(a), polygons.get(b))]


def one_direction_rooms(plan_data: dict) -> Set[str]:
    """
    Rooms whose escape runs in only one direction, so P118's shorter route limit applies.

    A simple reading of P118/1-2025 Art. 2.5.14.1, where two directions must be at least
    90 degrees apart:
    - A room's ways out are each exit inside the room, plus each neighbouring space from
      which an exit can be reached without coming back through the room.
    - Two or more ways out: two directions.
    - One way out, through another room: one direction (Art. 2.5.1.3 (3)).
    - One way out, through corridor S: project the room's door(s) into S, and S's ways on
      (its exits, and its doorways to spaces that reach an exit without coming back through S),
      onto S's long axis (the longer side of its bounding box). Ways on lie on both sides of
      every such door: two directions. Otherwise: one direction.
    - Any position that is needed is missing: the old rule, one direction when the room
      has at most one neighbour.
    ponytail: the bounding-box axis misjudges an L-shaped corridor; upgrade path is measuring
    along the corridor's centre line.
    """
    graph = _build_graph(plan_data)
    exit_nodes = _find_exit_nodes(plan_data)
    polygons = {s["id"]: s.get("polygon") or [] for s in plan_data.get("rooms", []) + plan_data.get("corridors", [])}

    corridors = {c["id"] for c in plan_data.get("corridors", [])}
    result: Set[str] = set()
    for room in plan_data.get("rooms", []):
        rid = room["id"]
        ways = ways_onward(graph, exit_nodes, rid)
        own_exits = sum(1 for ex in plan_data.get("exits", []) if ex.get("room_id") == rid)
        if len(ways) + own_exits >= 2:
            continue
        if len(ways) != 1 or ways[0] not in corridors:
            result.add(rid)  # its only way out is its own exit or another room (or it has none at all)
            continue
        s = ways[0]
        doors_in = doorways(plan_data, rid, s)
        ways_on = [_position(ex) for ex in plan_data.get("exits", []) if ex.get("room_id") == s]
        for t in ways_onward(graph, exit_nodes, s, {rid}):
            ways_on += doorways(plan_data, s, t)
        poly = polygons.get(s)
        if not poly or None in doors_in + ways_on:
            if len(graph.get(rid, {})) <= 1:
                result.add(rid)
            continue
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
        along = [p[axis] for p in ways_on]
        if not all(min(along) < d[axis] < max(along) for d in doors_in):
            result.add(rid)
    return result


def _dijkstra(
    graph: Dict[str, Dict[str, float]],
    start: str,
    targets: Set[str],
) -> Tuple[float, List[str]]:
    """
    Dijkstra's algorithm from start to the nearest target node.
    Returns (distance, path) or (float('inf'), []) if unreachable.
    """
    if start in targets:
        return (0.0, [start])

    dist: Dict[str, float] = {start: 0.0}
    prev: Dict[str, Optional[str]] = {start: None}
    heap = [(0.0, start)]
    visited: Set[str] = set()

    while heap:
        d, u = heapq.heappop(heap)
        if u in visited:
            continue
        visited.add(u)

        if u in targets:
            # Reconstruct path
            path = []
            node: Optional[str] = u
            while node is not None:
                path.append(node)
                node = prev.get(node)
            path.reverse()
            return (d, path)

        for v, w in graph.get(u, {}).items():
            if v not in visited:
                new_dist = d + w
                if new_dist < dist.get(v, float("inf")):
                    dist[v] = new_dist
                    prev[v] = u
                    heapq.heappush(heap, (new_dist, v))

    return (float("inf"), [])


def _extract_plan_data(inputs: Dict) -> dict:
    """Extract floor plan dict from inputs — supports both raw dict and nested."""
    if "floor_plan" in inputs:
        fp = inputs["floor_plan"]
        if isinstance(fp, dict):
            return fp
    # If inputs itself looks like a floor plan
    if "rooms" in inputs:
        return inputs
    return inputs


def find_shortest_exit_path(
    inputs: Dict, room_id: str = ""
) -> Tuple[float, List[str]]:
    """
    Find shortest path from a room to the nearest exit.

    Args:
        inputs: Dict containing floor plan data (or {"floor_plan": {...}})
        room_id: The room to start from

    Returns:
        (distance, path_list) — distance in meters from the room's farthest corner
        through door positions to the exit's position (see `_route_graph`),
        path as the room and corridor IDs from the room to the space holding the exit.
        Returns (float('inf'), []) if no path exists.
    """
    graph = _route_graph(_extract_plan_data(inputs))
    dist, path = _dijkstra(graph, ("start", room_id), _exit_points(graph))
    return (dist, _spaces_on(path))


def find_all_travel_distances(inputs: Dict) -> Dict[str, float]:
    """
    Compute shortest exit distance for every room in the plan.

    Returns:
        {room_id: distance} dict. Rooms with no path get float('inf').
    """
    plan_data = _extract_plan_data(inputs)
    graph = _route_graph(plan_data)
    exits = _exit_points(graph)
    return {
        room["id"]: round(_dijkstra(graph, ("start", room["id"]), exits)[0], 2)
        for room in plan_data.get("rooms", [])
    }


def room_routes(plan_data: dict) -> Dict[str, List[Tuple[float, float]]]:
    """
    For each room, one (inside, onward) pair per door or exit it can leave by: metres from the
    room's farthest corner to that door, and metres from there to the nearest exit. An exit of
    the room itself has onward 0. Empty when no exit can be reached.
    """
    graph = _route_graph(plan_data)
    exits = _exit_points(graph)
    routes: Dict[str, List[Tuple[float, float]]] = {}
    for room in plan_data.get("rooms", []):
        pairs = [(inside, _dijkstra(graph, node, exits)[0]) for node, inside in graph.get(("start", room["id"]), {}).items()]
        routes[room["id"]] = [p for p in pairs if math.isfinite(p[1])]
    return routes


def corridor_people(plan_data: dict) -> Dict[str, float]:
    """
    For each corridor, the most people who leave it by the same exit, door or passage when
    everyone walks to their nearest exit.
    """
    graph = _route_graph(plan_data)
    exits = _exit_points(graph)
    corridor_ids = {c["id"] for c in plan_data.get("corridors", [])}
    leaving: Dict[str, Dict[tuple, float]] = {cid: {} for cid in corridor_ids}
    for room in plan_data.get("rooms", []):
        people = room.get("occupancy", 0) or 0
        _, path = _dijkstra(graph, ("start", room["id"]), exits)
        last = {node[-1]: node for node in path}  # the point where the route leaves each space
        for space, node in last.items():
            if space in corridor_ids and people > 0:
                leaving[space][node] = leaving[space].get(node, 0) + people
    return {cid: max(points.values(), default=0) for cid, points in leaving.items()}
