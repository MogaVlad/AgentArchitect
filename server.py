"""Entry point for hosting the API (Vercel looks for an `app` in a root-level file).

The app itself lives in api/app.py. This file sits at the project root so the
project's own packages (config, engine, tools, llm, models, api) can always be
imported, however the host loads it.
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from api.app import app  # noqa: E402,F401
