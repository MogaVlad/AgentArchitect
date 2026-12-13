import os
import threading
from typing import Callable, Dict, List, Optional
from dataclasses import dataclass

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The only folders the parser tools may open: drawings the user added, and the
# example plans (the online demo reads them as drawings).
DRAWING_DIRS = [os.path.join(_ROOT, "user_sources"), os.path.join(_ROOT, "data", "floor_plans")]


def _drawing_path(inputs) -> tuple:
    """(path, None) for a drawing inside DRAWING_DIRS, else (None, plain error message)."""
    path = inputs.get("floor_plan", "")
    if not path or not isinstance(path, str):
        return None, "No drawing was given to read."
    real = os.path.realpath(path)
    if not any(os.path.normcase(real).startswith(os.path.normcase(os.path.realpath(d)) + os.sep) for d in DRAWING_DIRS):
        return None, "Only drawings added to the app can be read."
    if not os.path.isfile(real):
        return None, f"Drawing not found: {os.path.basename(path)}"
    return real, None


@dataclass
class ToolInfo:
    name: str
    description: str
    input_type: str
    output_type: str
    function: Callable


class ToolRegistry:
    _instance = None
    _lock = threading.Lock()
    _tools: Dict[str, ToolInfo] = {}

    def __new__(cls):
        # Requests run in parallel: a second one must wait until every tool is registered.
        with cls._lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                cls._tools = {}
                instance._register_defaults()
                cls._instance = instance
        return cls._instance

    def _register_defaults(self):
        from tools.p118_validator import validate_p118
        from tools.pathfinding import find_shortest_exit_path, find_all_travel_distances
        from tools.structural_checker import detect_blocked_rooms, detect_dead_ends, detect_anomalies
        from tools.metrics import compute_metrics
        from tools.dxf_parser import extract_entities, build_floor_plan
        from tools.exit_load import compute_exit_load
        from tools.route_redundancy import check_route_redundancy
        from tools.room_schedule import build_room_schedule
        from tools.exit_options import find_exit_options

        def structural_check_all(inputs):
            """Combined structural checker — runs all three sub-checks."""
            results = []
            for fn in (detect_blocked_rooms, detect_dead_ends, detect_anomalies):
                try:
                    results.extend(fn(inputs))
                except Exception as e:
                    results.append({"id": "ERR", "rule": "checker_error", "severity": "info",
                                    "location": "building", "description": f"{fn.__name__} failed: {e}"})
            for i, v in enumerate(results, 1):  # S001... across all three, the same on every run
                v["id"] = f"S{i:03d}"
            return results

        def gemini_vision_parse(inputs):
            """Parse a floor plan image or PDF using Gemini Vision."""
            from llm.gemini_client import GeminiClient

            image_path, error = _drawing_path(inputs)
            if error:
                return {"error": error}
            lower = image_path.lower()
            is_pdf = lower.endswith(".pdf")
            if not is_pdf and not lower.endswith((".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif")):
                return {"skipped": "Non-image input provided; gemini_vision not applicable."}

            client = GeminiClient()
            prompt = (
                f"Analyze this floor plan {'document' if is_pdf else 'image'}. Identify and list:\n"
                "1. All rooms with their type, approximate dimensions, and estimated area\n"
                "2. All corridors with approximate width and length\n"
                "3. All doors and what spaces they connect\n"
                "4. All exits and their locations\n"
                "5. Any stairs, elevators, or vertical circulation\n"
                "6. Any unusual or ambiguous features\n"
                "Be precise about spatial relationships and measurements."
            )
            if is_pdf:
                result = client.parse_document(image_path, prompt, mime_type="application/pdf")
            else:
                result = client.parse_image(image_path, prompt)
            return {"vision_analysis": result}

        def parse_dxf(inputs):
            """Parse a DXF floor plan into structured FloorPlan JSON."""
            file_path, error = _drawing_path(inputs)
            if error:
                return {"error": error}

            entities = extract_entities(file_path)
            floor_plan, issues = build_floor_plan(entities)
            return {
                "parsed_plan": floor_plan.to_dict(),
                "flagged_issues": issues,
            }

        self.register_tool(
            "gemini_vision",
            "Gemini Vision",
            "Parses floor plan images into structured spatial descriptions using AI vision",
            "image_path",
            "Text analysis of floor plan",
            gemini_vision_parse,
        )
        self.register_tool(
            "p118_validator",
            "P118 Validator",
            "Validates floor plans against the Romanian fire safety standard P118/1-2025",
            "FloorPlan",
            "List[Violation]",
            validate_p118,
        )
        self.register_tool(
            "pathfinding",
            "Pathfinding",
            "Finds shortest evacuation paths using BFS/Dijkstra",
            "FloorPlan, room_id",
            "(distance, path)",
            find_all_travel_distances,
        )
        self.register_tool(
            "structural_checker",
            "Structural Checker",
            "Detects blocked rooms, dead ends, and structural anomalies",
            "FloorPlan",
            "List[Violation]",
            structural_check_all,
        )
        self.register_tool(
            "metrics",
            "Metrics Calculator",
            "Computes violation counts, severities, and compliance scoring",
            "List[Violation]",
            "MetricsReport",
            compute_metrics,
        )
        self.register_tool(
            "dxf_parser",
            "DXF Parser",
            "Parses DXF floor plans into structured spatial data",
            "DXF path",
            "FloorPlan JSON",
            parse_dxf,
        )
        self.register_tool(
            "exit_load",
            "Exit Load",
            "Sends each room's occupants to their nearest exit and checks every exit's load against the lanes "
            "of people its width fits (P118/1-2025 Art. 2.5.12.1)",
            "FloorPlan",
            "Load per exit, List[Violation]",
            compute_exit_load,
        )
        self.register_tool(
            "route_redundancy",
            "Blocked Route Check",
            "Blocks each corridor, exit and shared door in turn and lists the rooms that would lose every "
            "way out",
            "FloorPlan",
            "Single points of failure",
            check_route_redundancy,
        )
        self.register_tool(
            "room_schedule",
            "Room Schedule",
            "Measures every space from its outline, compares it with the declared area and totals area "
            "and people per floor and room type",
            "FloorPlan",
            "Area schedule",
            build_room_schedule,
        )
        self.register_tool(
            "exit_options",
            "New Exit Check",
            "Tries one more exit on every wall that faces outside and measures which findings it would remove",
            "FloorPlan",
            "Exit options with the findings each resolves",
            find_exit_options,
        )

    def register_tool(
        self,
        key: str,
        name: str,
        description: str,
        input_type: str,
        output_type: str,
        function: Callable,
    ):
        self._tools[key] = ToolInfo(
            name=name,
            description=description,
            input_type=input_type,
            output_type=output_type,
            function=function,
        )

    def get_tool(self, key: str) -> Optional[Callable]:
        info = self._tools.get(key)
        return info.function if info else None

    def get_tool_info(self, key: str) -> Optional[ToolInfo]:
        return self._tools.get(key)

    def list_tools(self) -> List[ToolInfo]:
        return list(self._tools.values())

    def list_tool_names(self) -> List[str]:
        return list(self._tools.keys())
