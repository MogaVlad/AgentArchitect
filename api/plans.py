"""Floor plans the app can open: the shipped examples plus plans the user added.

Examples live in data/floor_plans and are never deleted; removing one only
hides it (restorable). Plans the user adds are copied into user_plans/, so
removing one deletes that copy and never the user's original file.
"""
import json
import os
import re
from typing import Any, Dict, List, Optional

from models.floor_plan import FloorPlan

USER_PREFIX = "user-"
HIDDEN_FILE = "hidden_examples.json"
MAX_PLAN_CHARS = 5 * 1024 * 1024  # the examples are about 3 KB
_ID_RE = re.compile(r"[A-Za-z0-9_\-]+")


class PlanError(ValueError):
    """A problem the user can fix, with a message meant for them."""


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "plan"


def validate_plan(data: Any) -> FloorPlan:
    """Check that parsed JSON is a usable floor plan; raise PlanError saying what is wrong."""
    if not isinstance(data, dict):
        raise PlanError("The file must contain one floor plan object, not a list or a value.")
    rooms = data.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise PlanError("The file has no rooms. A floor plan needs a \"rooms\" list.")
    for i, room in enumerate(rooms):
        if not isinstance(room, dict) or not room.get("id"):
            raise PlanError(f"Room {i + 1} has no \"id\".")
    for key in ("corridors", "doors", "exits"):
        if key in data and not isinstance(data[key], list):
            raise PlanError(f"\"{key}\" must be a list.")
    try:
        return FloorPlan.from_dict(data)
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise PlanError(f"The floor plan data is incomplete or malformed ({e}).") from e


class PlanStore:
    def __init__(self, examples_dir: str, user_dir: str):
        self.examples_dir = examples_dir
        self.user_dir = user_dir

    # ── reading ──

    def _hidden(self) -> List[str]:
        path = os.path.join(self.user_dir, HIDDEN_FILE)
        try:
            with open(path, "r", encoding="utf-8") as f:
                hidden = json.load(f)
            return [h for h in hidden if isinstance(h, str)]
        except (OSError, json.JSONDecodeError):
            return []

    def _set_hidden(self, hidden: List[str]) -> None:
        os.makedirs(self.user_dir, exist_ok=True)
        with open(os.path.join(self.user_dir, HIDDEN_FILE), "w", encoding="utf-8") as f:
            json.dump(sorted(set(hidden)), f, indent=2)

    def _example_ids(self) -> List[str]:
        if not os.path.isdir(self.examples_dir):
            return []
        return sorted(f[:-5] for f in os.listdir(self.examples_dir) if f.endswith(".json"))

    def _user_ids(self) -> List[str]:
        if not os.path.isdir(self.user_dir):
            return []
        return sorted(
            USER_PREFIX + f[:-5] for f in os.listdir(self.user_dir) if f.endswith(".json") and f != HIDDEN_FILE
        )

    def path(self, plan_id: str) -> Optional[str]:
        if not _ID_RE.fullmatch(plan_id):
            return None
        if plan_id.startswith(USER_PREFIX):
            p = os.path.join(self.user_dir, plan_id[len(USER_PREFIX):] + ".json")
        else:
            p = os.path.join(self.examples_dir, plan_id + ".json")
        return p if os.path.isfile(p) else None

    def read(self, plan_id: str) -> Optional[Dict[str, Any]]:
        p = self.path(plan_id)
        if not p:
            return None
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    def list(self) -> Dict[str, Any]:
        hidden = set(self._hidden())
        plans = []
        for plan_id, source in [(i, "example") for i in self._example_ids() if i not in hidden] + [
            (i, "user") for i in self._user_ids()
        ]:
            try:
                data = self.read(plan_id) or {}
            except (OSError, json.JSONDecodeError):
                continue
            rooms = data.get("rooms", []) if isinstance(data, dict) else []
            plans.append({
                "id": plan_id,
                "name": data.get("name", plan_id) if isinstance(data, dict) else plan_id,
                "source": source,
                "rooms": len(rooms),
                "occupancy": sum(r.get("occupancy", 0) for r in rooms if isinstance(r, dict)),
            })
        hidden_count = len([i for i in self._example_ids() if i in hidden])
        return {"plans": plans, "hidden_examples": hidden_count}

    # ── changing ──

    def add(self, filename: str, content: str) -> Dict[str, Any]:
        # ponytail: counts characters, not UTF-8 bytes, so mostly non-ASCII text can be a
        # few times larger on disk; the request body itself is not limited yet.
        if len(content) > MAX_PLAN_CHARS:
            raise PlanError(f"\"{filename}\" is larger than {MAX_PLAN_CHARS // (1024 * 1024)} MB. Floor plans are usually a few KB.")
        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            raise PlanError(f"\"{filename}\" isn't valid JSON (line {e.lineno}, column {e.colno}).") from e
        validate_plan(data)
        stem = os.path.splitext(os.path.basename(filename))[0]
        name = data.get("name") if isinstance(data.get("name"), str) and data.get("name").strip() else stem
        data["name"] = name
        taken = {n["name"] for n in self.list()["plans"]}
        if name in taken:
            n = 2
            while f"{name} ({n})" in taken:
                n += 1
            data["name"] = f"{name} ({n})"
        base = _slug(data["name"])
        slug, n = base, 2
        os.makedirs(self.user_dir, exist_ok=True)
        while os.path.exists(os.path.join(self.user_dir, slug + ".json")):
            slug, n = f"{base}-{n}", n + 1
        with open(os.path.join(self.user_dir, slug + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        plan_id = USER_PREFIX + slug
        return next(p for p in self.list()["plans"] if p["id"] == plan_id)

    def remove(self, plan_id: str) -> str:
        """Delete a user plan's copy, or hide an example. Returns what happened: "deleted" or "hidden"."""
        p = self.path(plan_id)
        if not p:
            raise KeyError(plan_id)
        if plan_id.startswith(USER_PREFIX):
            os.remove(p)
            return "deleted"
        self._set_hidden(self._hidden() + [plan_id])
        return "hidden"

    def restore_examples(self) -> None:
        self._set_hidden([])
