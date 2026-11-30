"""Turn the Gemini client's raw error strings into plain explanations for the UI.

The raw text never leaves the server: it can contain request details, and it
means little to the people using the app. Each error is matched to a known
kind with a fixed, human-written explanation and fix.
"""
import re
from typing import Dict, Optional

import config

# Order matters: the first matching kind wins.
_KINDS = [
    (
        "demo",
        re.compile(r"\[Error: model off\]"),
        "Online demo",
        "This online demo doesn't call the model.",
        "",
    ),
    (
        "no_key",
        re.compile(r"not initialized|api_key.*(missing|required)|no api key", re.I),
        "No API key is set",
        "The app has no Gemini API key, so it can't ask the model.",
        "Add GEMINI_API_KEY=your-key to the .env file in the project folder, then restart the server.",
    ),
    (
        "bad_key",
        re.compile(r"api.?key not valid|api_key_invalid|invalid api key|\b401\b|unauthenticated|\b403\b|permission_denied", re.I),
        "The API key was refused",
        "Google refused the Gemini API key, so the model couldn't be asked.",
        "Check GEMINI_API_KEY in the .env file (create a new key in Google AI Studio if needed), then restart the server.",
    ),
    (
        "model_unavailable",
        re.compile(r"\b404\b|not_found|not found|is not supported|unsupported model|does not exist", re.I),
        "The model isn't available",
        "Google doesn't offer the model \"{model}\" or its backup models any more, or the names are wrong.",
        "Set MODEL and FALLBACK_MODELS in llm/gemini_client.py to models your API key can use (the README explains how to list them), then restart the server.",
    ),
    (
        "rate_limited",
        re.compile(r"\b429\b|resource_exhausted|quota|rate limit", re.I),
        "The API limit was reached",
        "Gemini's rate limit or daily quota for this key has been used up.",
        "Wait a few minutes and run the agent again, or use a key with a higher quota.",
    ),
    (
        "timeout",
        re.compile(r"timeout|timed out|deadline", re.I),
        "The model took too long",
        "The model didn't answer within the time limit.",
        "Run the agent again. If it keeps happening, the Gemini service may be slow right now.",
    ),
    (
        "offline",
        re.compile(r"connect|connection|getaddrinfo|name resolution|network|unreachable|ssl", re.I),
        "The model couldn't be reached",
        "The app couldn't connect to the Gemini API.",
        "Check the internet connection (and any proxy or firewall), then run the agent again.",
    ),
    (
        "service_error",
        re.compile(r"\b50[0-4]\b|unavailable|internal|overloaded", re.I),
        "The model service had a problem",
        "The Gemini service returned a temporary error.",
        "Run the agent again in a minute.",
    ),
]

_UNKNOWN = (
    "unknown",
    "The model returned an error",
    "The model couldn't produce an answer, for a reason the app doesn't recognise.",
    "Run the agent again. The server's terminal shows the technical details.",
)

_KEY_LIKE = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")


def redact(raw: str) -> str:
    """Remove anything key-like from an error before it is logged on the server."""
    text = _KEY_LIKE.sub("[redacted key]", raw or "")
    key = getattr(config, "GEMINI_API_KEY", "") or ""
    if key:
        text = text.replace(key, "[redacted key]")
    return text[:500]


def describe_model_error(raw: Optional[str], model: str) -> Dict[str, str]:
    """A fixed, plain explanation for a raw model error. Never includes the raw text."""
    text = raw or ""
    for kind, pattern, title, detail, fix in _KINDS:
        if pattern.search(text):
            return {"kind": kind, "title": title, "detail": detail.format(model=model), "fix": fix}
    kind, title, detail, fix = _UNKNOWN
    return {"kind": kind, "title": title, "detail": detail, "fix": fix}
