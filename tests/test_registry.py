"""The tool list is shared by all requests, which run in parallel."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools.registry import ToolRegistry


def test_a_second_request_waits_until_the_tools_are_registered(monkeypatch):
    """On a fresh start, opening a plan and running an agent at once failed with a missing tool."""
    register, started = ToolRegistry._register_defaults, threading.Event()

    def slow_register(self):
        started.set()
        time.sleep(0.2)
        register(self)

    monkeypatch.setattr(ToolRegistry, "_instance", None)
    monkeypatch.setattr(ToolRegistry, "_tools", {})
    monkeypatch.setattr(ToolRegistry, "_register_defaults", slow_register)
    first = threading.Thread(target=ToolRegistry)
    first.start()
    started.wait(5)
    tool = ToolRegistry().get_tool("metrics")
    first.join()
    assert tool is not None
