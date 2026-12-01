"""OpenAI chat adapter (optional). Requires `openai` and OPENAI_API_KEY."""
from __future__ import annotations

from ...application.ports.llm import LLMPort

OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"


def openai_base_url(base_url: str | None = None) -> str:
    """Always hand the SDK an explicit endpoint.

    Left to itself the SDK reads ``OPENAI_BASE_URL`` from the environment and
    uses it verbatim, so an empty value (docker-compose renders
    ``${OPENAI_BASE_URL:-}`` as ``""``) becomes an empty base URL and every
    call fails with a bare ``Connection error``.
    """
    url = (base_url or "").strip().rstrip("/")
    return url or OPENAI_DEFAULT_BASE_URL


# A reasoning model spends its thinking out of the same completion budget as
# the answer. Callers size ``max_tokens`` for the answer alone, so without this
# room a long prompt comes back empty (finish_reason="length").
_REASONING_HEADROOM = 4000


class OpenAILLM(LLMPort):
    def __init__(
        self, api_key: str, model: str = "gpt-4o-mini", base_url: str | None = None
    ) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "openai not installed. `pip install -r requirements-optional.txt`"
            ) from exc
        self._client = OpenAI(api_key=api_key, base_url=openai_base_url(base_url))
        self._model = model
        # Reasoning families only accept the default temperature; learned on
        # the first rejected call so the adapter stays model-agnostic.
        self._reasoning = False

    @property
    def name(self) -> str:
        return f"openai:{self._model}"

    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        from openai import BadRequestError

        try:
            resp = self._create(messages, temperature, max_tokens)
        except BadRequestError as exc:
            if self._reasoning or getattr(exc, "param", None) != "temperature":
                raise
            self._reasoning = True
            resp = self._create(messages, temperature, max_tokens)
        choice = resp.choices[0]
        text = (choice.message.content or "").strip()
        if not text and self._reasoning and choice.finish_reason == "length":
            # The whole budget went to thinking: answer without it rather
            # than hand the agent an empty string.
            resp = self._create(messages, temperature, max_tokens, reasoning_effort="none")
            text = (resp.choices[0].message.content or "").strip()
        return text

    def _create(self, messages: list, temperature: float, max_tokens: int, **extra):
        # max_completion_tokens: `max_tokens` is rejected by gpt-5+ models.
        if self._reasoning:
            return self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                max_completion_tokens=max_tokens + _REASONING_HEADROOM,
                **extra,
            )
        return self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            temperature=temperature,
            max_completion_tokens=max_tokens,
        )
