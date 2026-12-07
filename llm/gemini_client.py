import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import List, Optional, Dict, Callable, Any

from google import genai
from google.genai import types

import config


class GeminiClient:
    """Gemini API wrapper with retries, native chat, vision, and L2 template support."""

    MAX_RETRIES = 3
    RETRY_BASE_DELAY = 2
    REQUEST_TIMEOUT_SECONDS = 30
    VISION_TIMEOUT_SECONDS = 90
    # "gemini-flash-lite-latest" is Google's alias for the current Flash-Lite model, so it
    # keeps working when versions are retired. Checked 2026-12-07 with scripts/check_models.py:
    # it answered an Egress Validator run in about 6 s, while "gemini-flash-latest" was
    # overloaded (503/504) and gemini-2.5-flash is retired for new keys. It reads text, images
    # and PDFs, so the same model serves the agents and the vision parser.
    MODEL = "gemini-flash-lite-latest"
    VISION_MODEL = "gemini-flash-lite-latest"
    # Tried in order when the main model is busy, overloaded, too slow, rate-limited or gone.
    # Fixed versions, so a moved alias can't take out the backups too. Both read text,
    # images and PDFs; gemini-3.5-flash is slower (about 26 s for the same run), so it's last.
    FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash"]
    # Upper bound on one call including retries and fallbacks, so a run never hangs.
    MAX_TOTAL_SECONDS = 60

    def __init__(self):
        self._client = None
        self._initialized = False

    def _ensure_init(self):
        if self._initialized:
            return
        try:
            # The HTTP timeout (ms) makes stuck connections close on their own.
            self._client = genai.Client(
                api_key=config.GEMINI_API_KEY,
                http_options=types.HttpOptions(timeout=(self.VISION_TIMEOUT_SECONDS + 5) * 1000),
            )
            self._initialized = True
        except Exception as e:
            print(f"Gemini init failed: {e}")

    @staticmethod
    def _response_text(response: Any) -> str:
        text = getattr(response, "text", None)
        if isinstance(text, str) and text.strip():
            return text

        candidates = getattr(response, "candidates", None)
        if candidates:
            parts = []
            for candidate in candidates:
                content = getattr(candidate, "content", None)
                if not content:
                    continue
                for part in getattr(content, "parts", []) or []:
                    part_text = getattr(part, "text", None)
                    if part_text:
                        parts.append(part_text)
            if parts:
                return "\n".join(parts)

        return str(response)

    @staticmethod
    def _is_transient(error: str) -> bool:
        e = error.lower()
        return any(k in e for k in ("429", "resource", "quota", "500", "503", "unavailable", "overloaded"))

    @staticmethod
    def _worth_another_model(error: str) -> bool:
        """Errors another model might not have: busy, overloaded, rate-limited, gone, too slow."""
        e = error.lower()
        return any(k in e for k in (
            "429", "resource", "quota", "500", "503", "unavailable", "overloaded",
            "404", "not_found", "not found", "not supported", "timeout",
            # Google's own server deadline (504 DEADLINE_EXCEEDED): this model is too slow now.
            "504", "deadline",
        ))

    def _call_with_retry(
        self,
        fn,
        *args,
        timeout_seconds: Optional[int] = None,
        status_callback: Optional[Callable[[str], None]] = None,
        deadline: Optional[float] = None,
        max_retries: Optional[int] = None,
        **kwargs,
    ) -> str:
        # status_callback may raise engine.runner.RunCancelled (a BaseException) when the user
        # stops the run: it passes through the `except Exception` handlers here, so no further
        # retry or backup model is tried. A request already in flight is left to finish.
        last_error = None
        timeout_seconds = timeout_seconds or self.REQUEST_TIMEOUT_SECONDS
        deadline = deadline or (time.monotonic() + self.MAX_TOTAL_SECONDS)
        retries = max_retries or self.MAX_RETRIES

        for attempt in range(retries):
            remaining = deadline - time.monotonic()
            if remaining <= 1:
                break
            if status_callback and attempt > 0:
                status_callback(f"Retrying API request ({attempt + 1}/{retries})...")
            # Not a "with" block: leaving one waits for the request to finish, which is
            # exactly what a timeout must not do. A stuck request is abandoned instead.
            executor = ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(fn, *args, **kwargs)
                wait = min(timeout_seconds, remaining)
                try:
                    response = future.result(timeout=wait)
                except FuturesTimeoutError:
                    future.cancel()
                    return f"[Error: Timeout after {round(wait)}s]"
                return self._response_text(response)
            except Exception as e:
                last_error = e
                if self._is_transient(str(e)):
                    delay = self.RETRY_BASE_DELAY * (2 ** attempt)
                    if attempt + 1 >= retries or time.monotonic() + delay >= deadline - 1:
                        break
                    if status_callback:
                        status_callback(f"Waiting for API... retrying in {delay}s ({attempt + 1}/{retries})")
                    print(f"Rate limit/transient error (attempt {attempt + 1}/{retries}), retrying in {delay}s...")
                    time.sleep(delay)
                    continue
                return f"[Error: {e}]"
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
        if last_error is None:
            return "[Error: Timeout: no time left for another attempt]"
        return f"[Error: API failed after retries. Last error: {last_error}]"

    def _with_fallback(
        self,
        primary: str,
        call: Callable[[str, float, int], str],
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Ask the primary model; if it is busy or gone, try the fallback models in order,
        all within MAX_TOTAL_SECONDS. `call(model, deadline, max_retries)` makes one request."""
        deadline = time.monotonic() + self.MAX_TOTAL_SECONDS
        models = [primary] + [m for m in self.FALLBACK_MODELS if m != primary]
        response = "[Error: No model was tried]"
        for i, model in enumerate(models):
            if i > 0:
                if time.monotonic() >= deadline - 2:
                    break
                if status_callback:
                    status_callback(f"Trying the backup model {model}...")
                print(f"Model {models[i - 1]} failed; trying {model}", flush=True)
            response = call(model, deadline, self.MAX_RETRIES if i == 0 else 1)
            if not response.startswith("[Error") or not self._worth_another_model(response):
                return response
        return response

    # ── L2 mode: simple prompt ──────────────────────────────────────

    def send_prompt(
        self,
        prompt_text: str,
        status_callback: Optional[Callable[[str], None]] = None,
        timeout_seconds: Optional[int] = None,
    ) -> str:
        self._ensure_init()
        if not self._client:
            return "[Error: Gemini not initialized. Check API key.]"
        return self._with_fallback(
            self.MODEL,
            lambda model, deadline, retries: self._call_with_retry(
                self._client.models.generate_content,
                model=model,
                contents=prompt_text,
                timeout_seconds=timeout_seconds,
                status_callback=status_callback,
                deadline=deadline,
                max_retries=retries,
                config=types.GenerateContentConfig(temperature=0.4, max_output_tokens=4096),
            ),
            status_callback,
        )

    def send_with_template(
        self,
        template_path: str,
        data: str,
        extra_data: Optional[Dict[str, str]] = None,
        status_callback: Optional[Callable[[str], None]] = None,
        timeout_seconds: Optional[int] = None,
    ) -> str:
        """L2 mode: load a prompt template, replace placeholders, send.

        Returns the "[Error ...]" text when the model fails. Falling back to a saved
        answer is the caller's job, so it can say plainly that the answer is saved.
        """
        try:
            with open(template_path, "r", encoding="utf-8") as f:
                template = f.read()
        except FileNotFoundError:
            return f"[Error: Template not found: {template_path}]"

        template = template.replace("{{DATA}}", data)
        if extra_data:
            for key, value in extra_data.items():
                template = template.replace(f"{{{{{key}}}}}", value)

        l2_guardrails = (
            "L2 MODE CONSTRAINTS:\n"
            "- Single-shot answer only (no multi-turn interaction).\n"
            "- Plain text narrative output only.\n"
            "- Do not output JSON, markdown tables, or code blocks.\n"
            "- Do not claim access to computational tools."
        )

        return self.send_prompt(
            f"{l2_guardrails}\n\n{template}",
            status_callback=status_callback,
            timeout_seconds=timeout_seconds,
        )

    # ── L3 mode: context-aware conversation ─────────────────────────

    def send_with_context(
        self,
        system_prompt: str,
        user_message: str,
        history: Optional[List[dict]] = None,
        status_callback: Optional[Callable[[str], None]] = None,
        timeout_seconds: Optional[int] = None,
    ) -> str:
        self._ensure_init()
        if not self._client:
            return "[Error: Gemini not initialized. Check API key.]"

        def call(model: str, deadline: float, retries: int) -> str:
            try:
                return self._context_request(
                    model, system_prompt, user_message, history, status_callback, timeout_seconds, deadline, retries,
                )
            except Exception as e:
                return f"[Error: {e}]"

        return self._with_fallback(self.MODEL, call, status_callback)

    def _context_request(
        self,
        model: str,
        system_prompt: str,
        user_message: str,
        history: Optional[List[dict]],
        status_callback: Optional[Callable[[str], None]],
        timeout_seconds: Optional[int],
        deadline: float,
        retries: int,
    ) -> str:
        is_gemma = "gemma" in model.lower()

        turns = []
        for msg in history or []:
            role = msg.get("role", "user")
            gemini_role = "model" if role in ("agent", "model", "assistant") else "user"
            turns.append([gemini_role, msg.get("content", "")])

        # Gemma has no system_instruction support, so the system prompt
        # (agent role, constraints, tool results) must travel inside the
        # first user turn — on every request, including follow-ups.
        if is_gemma:
            if not turns:
                user_message = f"System Instructions:\n{system_prompt}\n\nUser Input:\n{user_message}"
            elif turns[0][0] == "user":
                turns[0][1] = f"System Instructions:\n{system_prompt}\n\nUser Input:\n{turns[0][1]}"
            else:
                # Follow-ups start with the agent's own answer; open with a
                # user turn so roles alternate user/model/user.
                turns.insert(0, ["user", f"System Instructions:\n{system_prompt}"])

        gemini_history = [
            types.Content(role=role, parts=[types.Part.from_text(text=text)])
            for role, text in turns
        ]

        config_kwargs = {
            "temperature": 0.4,
            "max_output_tokens": 4096,
        }
        if not is_gemma:
            config_kwargs["system_instruction"] = system_prompt

        chat = self._client.chats.create(
            model=model,
            config=types.GenerateContentConfig(**config_kwargs),
            history=gemini_history,
        )
        return self._call_with_retry(
            chat.send_message,
            user_message,
            timeout_seconds=timeout_seconds,
            status_callback=status_callback,
            deadline=deadline,
            max_retries=retries,
        )

    # ── Vision mode ─────────────────────────────────────────────────

    def parse_document(
        self,
        path: str,
        prompt: str,
        mime_type: str = "application/pdf",
        status_callback: Optional[Callable[[str], None]] = None,
        timeout_seconds: Optional[int] = None,
    ) -> str:
        """Send a whole document (e.g. a PDF floor plan) to the vision model as inline data."""
        self._ensure_init()
        if not self._client:
            return "[Error: Gemini Vision not initialized.]"
        try:
            with open(path, "rb") as f:
                data = f.read()
            part = types.Part.from_bytes(data=data, mime_type=mime_type)
            return self._with_fallback(
                self.VISION_MODEL or self.MODEL,
                lambda model, deadline, retries: self._call_with_retry(
                    self._client.models.generate_content,
                    model=model,
                    contents=[prompt, part],
                    timeout_seconds=timeout_seconds or self.VISION_TIMEOUT_SECONDS,
                    status_callback=status_callback,
                    deadline=deadline,
                    max_retries=retries,
                    config=types.GenerateContentConfig(temperature=0.3, max_output_tokens=4096),
                ),
                status_callback,
            )
        except FileNotFoundError:
            return f"[Error: Document not found: {path}]"
        except Exception as e:
            return f"[Error: {e}]"

    def parse_image(
        self,
        image_path: str,
        prompt: str,
        status_callback: Optional[Callable[[str], None]] = None,
        timeout_seconds: Optional[int] = None,
    ) -> str:
        self._ensure_init()
        if not self._client:
            return "[Error: Gemini Vision not initialized.]"
        try:
            from PIL import Image

            img = Image.open(image_path)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            return self._with_fallback(
                self.VISION_MODEL or self.MODEL,
                lambda model, deadline, retries: self._call_with_retry(
                    self._client.models.generate_content,
                    model=model,
                    contents=[prompt, img],
                    timeout_seconds=timeout_seconds or self.VISION_TIMEOUT_SECONDS,
                    status_callback=status_callback,
                    deadline=deadline,
                    max_retries=retries,
                    config=types.GenerateContentConfig(temperature=0.3, max_output_tokens=4096),
                ),
                status_callback,
            )
        except FileNotFoundError:
            return f"[Error: Image not found: {image_path}]"
        except Exception as e:
            return f"[Error: {e}]"
