import os
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Online demo (for example on Vercel): read-only, and without an API key it answers
# from the saved answers only. It's on when VERCEL=1, unless AA_DEMO=0; AA_DEMO=1
# turns it on anywhere, for trying it locally.
_DEMO_SETTING = os.getenv("AA_DEMO", "").strip()
DEMO_MODE = _DEMO_SETTING == "1" or (_DEMO_SETTING != "0" and os.getenv("VERCEL") == "1")

# The P118 limits are in tools/p118_rules.py, each next to its article.

# Values this close to a limit (10 %) get a warning. The app's own margin, not a P118 rule.
P118_BORDERLINE_TOLERANCE = 0.10

# m² per person, for estimating how many people use a room read from a DXF drawing.
# Offices: P118/1-2025 table 24 (closed or up to 60 m²: 5, open or larger: 7).
# The other values are the app's own estimates: P118 has no figure for them.
OCCUPANCY_DENSITY = {
    "office": 5.0,
    "large_office": 7.0,
    "conference": 2.0,
    "corridor": 999.0,
    "stairwell": 999.0,
    "wc": 20.0,
    "server": 20.0,
}

TOOL_CONFIG = {
    "dxf_parser": {
        "name": "DXF Parser",
        "description": "Parses DXF floor plans into structured spatial data",
        "input_type": "DXF path",
        "output_type": "FloorPlan JSON",
    },
    "p118_validator": {
        "name": "P118 Validator",
        "description": "Validates floor plans against the Romanian fire safety standard P118/1-2025",
        "input_type": "FloorPlan",
        "output_type": "List[Violation]",
    },
    "pathfinding": {
        "name": "Pathfinding",
        "description": "Finds shortest evacuation paths using BFS/Dijkstra on room-corridor-exit graph",
        "input_type": "FloorPlan, room_id",
        "output_type": "(distance, path)",
    },
    "structural_checker": {
        "name": "Structural Checker",
        "description": "Detects blocked rooms, dead ends, and structural anomalies",
        "input_type": "FloorPlan",
        "output_type": "List[Violation]",
    },
    "metrics": {
        "name": "Metrics Calculator",
        "description": "Computes violation counts, severities, and compliance scoring",
        "input_type": "List[Violation]",
        "output_type": "MetricsReport",
    },
}

APP_TITLE = "AgentArchitect — Engineering Agent Platform"
AGENTS_DIR = "data/agents"
USER_AGENTS_DIR = "user_agents"
FLOOR_PLANS_DIR = "data/floor_plans"
PROMPTS_DIR = "prompts"
