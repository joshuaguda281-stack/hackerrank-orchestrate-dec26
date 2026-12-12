"""Optional Gemini client with deterministic fallback.

The scored pipeline is fully deterministic. When ``GEMINI_API_KEY`` is present
in the environment, the client is used for the semantic tiers the challenge
highlights (brief interpretation, creative/image/video inspection, rationale
polish). Every call is retried with bounded backoff, JSON responses are
validated, and failures fall back to the deterministic path instead of
inventing content. Token usage is recorded per call so the usage report always
reflects the run that produced ``output.csv``.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .. import config
from ..utils.token_tracking import UsageReport


@dataclass
class ModelCallResult:
    ok: bool
    text: str = ""
    parsed: Any = None
    error: str | None = None
    retries: int = 0


class GeminiClient:
    """Thin wrapper around ``google-genai``; inactive without credentials."""

    def __init__(self, tracker: UsageReport | None = None) -> None:
        self.tracker = tracker or TokenTracker()
        self.model = config.GEMINI_MODEL
        self.available = bool(config.GEMINI_API_KEY)
        self._client = None
        if self.available:
            try:  # pragma: no cover - exercised only with credentials
                from google import genai  # type: ignore
                self._client = genai.Client(api_key=config.GEMINI_API_KEY)
            except Exception as exc:  # pragma: no cover
                self.available = False
                self.tracker.record_failure(str(exc))

    def generate(self, prompt: str, *, system: str | None = None,
                 expect_json: bool = False, max_retries: int = 2) -> ModelCallResult:
        if not self.available or self._client is None:
            return ModelCallResult(ok=False, error="model unavailable; deterministic fallback used")
        last_error: str | None = None
        for attempt in range(max_retries + 1):
            try:  # pragma: no cover - network path only with credentials
                response = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config={"system_instruction": system} if system else None,
                )
                text = getattr(response, "text", "") or ""
                usage = getattr(response, "usage_metadata", None)
                self.tracker.record_call(
                    provider="google", model=self.model,
                    input_tokens=getattr(usage, "prompt_token_count", None),
                    output_tokens=getattr(usage, "candidates_token_count", None))
                parsed = None
                if expect_json:
                    parsed = json.loads(text)
                return ModelCallResult(ok=True, text=text, parsed=parsed)
            except Exception as exc:  # pragma: no cover
                last_error = str(exc)
                self.tracker.record_failure(last_error)
                time.sleep(min(2 ** attempt, 8))
        return ModelCallResult(ok=False, error=last_error)


DETERMINISTIC_FALLBACK_NOTE = (
    "No model credentials were configured for this run, so every decision was produced by the "
    "deterministic evidence pipeline; no model calls were made and no model-derived claims appear "
    "in the output.")
