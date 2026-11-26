"""Check that the configured Gemini models answer, and show exactly why if they don't.

Run from the project root:
    py -3.13 scripts/check_models.py

It sends one tiny prompt ("Reply with the word OK") to MODEL and each of
FALLBACK_MODELS, one request each, and prints the result. Anything that
looks like an API key is removed from the printed errors.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

import config  # noqa: E402
from api.model_errors import describe_model_error, redact  # noqa: E402
from llm.gemini_client import GeminiClient  # noqa: E402


def main() -> int:
    key = config.GEMINI_API_KEY or ""
    print(f"API key loaded from .env: {'yes' if key else 'NO'}" + (f" (ends in ...{key[-4:]})" if len(key) > 8 else ""))
    if not key:
        print("Add GEMINI_API_KEY=your-key to the .env file in the project folder.")
        return 1

    client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000))
    models = [GeminiClient.MODEL] + [m for m in GeminiClient.FALLBACK_MODELS if m != GeminiClient.MODEL]
    working = 0
    for model in models:
        start = time.monotonic()
        try:
            response = client.models.generate_content(
                model=model,
                contents="Reply with the word OK.",
                config=types.GenerateContentConfig(max_output_tokens=10),
            )
            text = (getattr(response, "text", "") or "").strip()
            print(f"\n[OK]   {model}  ({time.monotonic() - start:.1f} s)  answered: {text[:40]!r}")
            working += 1
        except Exception as e:  # show the real error, minus anything key-like
            raw = f"{type(e).__name__}: {e}"
            kind = describe_model_error(raw, model)
            print(f"\n[FAIL] {model}  ({time.monotonic() - start:.1f} s)")
            print(f"       {kind['title']}: {kind['detail']}")
            print(f"       Raw error: {redact(raw)}")

    print(f"\n{working} of {len(models)} models answered.")
    return 0 if working else 2


if __name__ == "__main__":
    sys.exit(main())
