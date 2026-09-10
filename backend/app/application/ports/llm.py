from __future__ import annotations

from abc import ABC, abstractmethod


class LLMPort(ABC):
    """Text generation capability. Swap providers (fake/openai/anthropic)
    without touching use cases or agents."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def complete(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> str: ...
