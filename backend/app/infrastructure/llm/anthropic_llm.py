"""Anthropic (Claude) adapter (optional). Requires `anthropic` + API key."""
from __future__ import annotations

from ...application.ports.llm import LLMPort


class AnthropicLLM(LLMPort):
    def __init__(
        self,
        api_key: str,
        model: str = "claude-3-5-sonnet-latest",
        base_url: str | None = None,
    ) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "anthropic not installed. `pip install -r requirements-optional.txt`"
            ) from exc
        # Explicit endpoint: the SDK would otherwise read ANTHROPIC_BASE_URL
        # verbatim, and an empty value breaks every call (see openai_llm).
        url = (base_url or "").strip().rstrip("/") or "https://api.anthropic.com"
        self._client = anthropic.Anthropic(api_key=api_key, base_url=url)
        self._model = model

    @property
    def name(self) -> str:
        return f"anthropic:{self._model}"

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str:
        resp = self._client.messages.create(
            model=self._model,
            system=system or "",
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[{"role": "user", "content": prompt}],
        )
        parts = [block.text for block in resp.content if getattr(block, "type", "") == "text"]
        return "".join(parts).strip()
