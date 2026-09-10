from __future__ import annotations

from abc import ABC, abstractmethod

from ...domain.value_objects.enums import Sentiment


class SentimentPort(ABC):
    """Comment sentiment. Default is a lexical heuristic; an LLM-backed
    adapter can be swapped in without changing the use case."""

    @abstractmethod
    def analyze(self, text: str | None) -> Sentiment: ...
