"""requirements.txt and pyproject.toml must list the same server packages.

Vercel installs from pyproject.toml when it exists; local installs use
requirements.txt. If they drift apart, the online demo breaks on deploy
(as it did once with "No module named 'fastapi'").
"""
import os
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _requirements() -> list[str]:
    with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith(("#", "-"))]


def test_pyproject_lists_the_same_packages_as_requirements():
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as f:
        project = tomllib.load(f)["project"]
    assert sorted(project["dependencies"]) == sorted(_requirements())


def test_the_server_packages_include_what_the_api_imports():
    names = {r.split("[")[0].lower() for r in _requirements()}
    assert {"fastapi", "google-genai", "python-dotenv", "ezdxf", "pillow"} <= names
