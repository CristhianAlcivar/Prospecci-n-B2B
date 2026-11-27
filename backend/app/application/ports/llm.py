from __future__ import annotations

from abc import ABC, abstractmethod


# What the offline FakeLLM answers when it has nothing canned. It is NOT
# information: any consumer that would show model text to a user must check
# ``is_simulated_text`` (or ``llm_is_simulated``) and fall back to its
# deterministic output instead.
SIMULATED_PREFIX = "[respuesta simulada"


def is_simulated_text(text: str | None) -> bool:
    """True when ``text`` is the placeholder a simulated LLM returns."""
    return (text or "").lstrip().lower().startswith(SIMULATED_PREFIX)


def llm_is_simulated(llm: object) -> bool:
    """True when ``llm`` is a simulated provider (answers are invented)."""
    return bool(getattr(llm, "is_simulated", False))


class LLMPort(ABC):
    """Text generation capability. Swap providers (fake/openai/anthropic)
    without touching use cases or agents."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    def is_simulated(self) -> bool:
        """Real providers answer from a model; the offline fake overrides."""
        return False

    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str: ...
