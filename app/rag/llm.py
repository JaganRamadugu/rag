"""OpenAI-compatible LLM client wrapper (supports Groq, OpenAI, OpenRouter, Together, etc.)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    OpenAI,
    RateLimitError,
)

from app.config import Settings


class LLMConfigError(RuntimeError):
    """Raised when required LLM API credentials are missing."""


class LLMUpstreamError(RuntimeError):
    """Raised when the upstream LLM provider rejects or fails a request."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class LLMResult:
    """Structured result returned from a chat completion call."""

    answer: str
    model: str
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None


class LLMClient:
    """Thin, error-resilient wrapper over the OpenAI Python SDK."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_configured(self) -> bool:
        return bool(self.settings.llm_api_key)

    def generate(self, messages: list[dict[str, str]]) -> LLMResult:
        """Execute a chat completion against the configured OpenAI-compatible endpoint."""
        if not self.settings.llm_api_key:
            raise LLMConfigError(
                "No LLM API key is configured. Set LLM_API_KEY (or GROQ_API_KEY) in your environment or .env file."
            )

        client = OpenAI(
            api_key=self.settings.llm_api_key,
            base_url=self.settings.llm_base_url,
            timeout=30.0,
            max_retries=1,
        )

        start = time.perf_counter()
        try:
            response = client.chat.completions.create(
                model=self.settings.llm_model,
                messages=messages,  # type: ignore[arg-type]
                temperature=self.settings.llm_temperature,
                max_tokens=self.settings.llm_max_tokens,
            )
        except AuthenticationError as exc:
            raise LLMUpstreamError(
                "LLM API authentication failed (401). Please verify your LLM_API_KEY.",
                status_code=401,
            ) from exc
        except RateLimitError as exc:
            raise LLMUpstreamError(
                "LLM API rate limit reached (429). Please wait a moment and try again.",
                status_code=429,
            ) from exc
        except APITimeoutError as exc:
            raise LLMUpstreamError(
                "Upstream LLM API timed out. Please retry your question.",
                status_code=504,
            ) from exc
        except APIConnectionError as exc:
            raise LLMUpstreamError(
                f"Could not connect to LLM endpoint ({self.settings.llm_base_url}). Check network or LLM_BASE_URL.",
                status_code=502,
            ) from exc
        except APIStatusError as exc:
            raise LLMUpstreamError(
                f"Upstream LLM API returned HTTP {exc.status_code}: {exc.message}",
                status_code=502,
            ) from exc
        except Exception as exc:
            raise LLMUpstreamError(
                f"Unexpected error calling LLM API: {exc}",
                status_code=502,
            ) from exc

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        choice = response.choices[0].message.content if response.choices else ""
        usage = getattr(response, "usage", None)

        return LLMResult(
            answer=(choice or "").strip(),
            model=getattr(response, "model", None) or self.settings.llm_model,
            latency_ms=elapsed_ms,
            prompt_tokens=getattr(usage, "prompt_tokens", None) if usage else None,
            completion_tokens=getattr(usage, "completion_tokens", None) if usage else None,
            total_tokens=getattr(usage, "total_tokens", None) if usage else None,
        )
