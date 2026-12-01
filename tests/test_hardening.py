"""Hardening fixes from the audit: B6 (topic filter), S2 (Host check), S3 (parser
tools read only the app's drawings) and S4 (size limits). Offline, no model calls."""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

import api.app as api_app
import api.sources as sources_mod
from api.plans import MAX_PLAN_CHARS
from api.sources import SourceError, SourceStore
from engine.prompt_builder import validate_domain_relevance
from tools.registry import DRAWING_DIRS, ToolRegistry


def test_everyday_word_next_to_engineering_words_is_accepted():
    ok, msg = validate_domain_relevance("Stock room fire door audit", "Check fire doors in the stock room", [])
    assert ok, msg
    ok, msg = validate_domain_relevance("Stock Picker", "Recommend crypto investments", [])
    assert not ok and "stock" in msg


def test_local_server_refuses_other_host_names():
    client = TestClient(api_app.app)
    assert client.get("/api/info").status_code == 200  # "testserver"
    for host in ("localhost:8765", "127.0.0.1:8000", "[::1]:8765"):
        assert client.get("/api/info", headers={"host": host}).status_code == 200, host
    # A rebinding site's own name, even though it resolves to 127.0.0.1.
    assert client.get("/api/info", headers={"host": "attacker.example:8765"}).status_code == 400


def test_parser_tools_only_open_the_apps_drawings():
    root = os.path.dirname(DRAWING_DIRS[0])
    outside = [
        os.path.abspath(__file__),  # exists, but isn't a drawing folder
        os.path.join(DRAWING_DIRS[0], "..", "config.py"),  # climbs out
        os.path.join(root, "user_sources_x", "plan.dxf"),  # only shares a prefix
    ]
    for tool in ("dxf_parser", "gemini_vision"):
        fn = ToolRegistry().get_tool(tool)
        for path in outside:
            assert fn({"floor_plan": path}) == {"error": "Only drawings added to the app can be read."}, (tool, path)
        assert "not found" in fn({"floor_plan": os.path.join(DRAWING_DIRS[0], "missing.dxf")})["error"]
        assert "error" in fn({"floor_plan": {"rooms": []}})  # a plan object, not a path


def test_oversized_drawing_is_refused_before_decoding(monkeypatch):
    store = SourceStore(tempfile.mkdtemp())
    monkeypatch.setattr(sources_mod, "MAX_BYTES", 3)  # at most 4 base64 characters
    assert store.add("ok.png", "AAAA")["size"] == 3
    # Not even valid base64: only the length check, before decoding, can say "larger".
    with pytest.raises(SourceError, match="larger than"):
        store.add("big.png", "!!!!!")
    monkeypatch.setattr(sources_mod, "MAX_BYTES", 4)  # 8 characters pass, but decode to 6 bytes
    with pytest.raises(SourceError, match="larger than"):
        store.add("big.png", "AAAAAAAA")


def test_oversized_plan_json_is_refused():
    res = TestClient(api_app.app).post("/api/plans", json={"filename": "big.json", "content": " " * (MAX_PLAN_CHARS + 1)})
    assert res.status_code == 400 and "larger than 5 MB" in res.json()["detail"]
