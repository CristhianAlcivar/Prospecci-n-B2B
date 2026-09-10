"""Sentiment adapters implementing SentimentPort. Default wraps the pure
lexical heuristic; an LLM-backed variant is provided for later use."""
from __future__ import annotations

from ...application.ports.llm import LLMPort
from ...application.ports.sentiment import SentimentPort
from ...domain.services.sentiment import analyze_sentiment
from ...domain.value_objects.enums import Sentiment


class HeuristicSentimentAdapter(SentimentPort):
    def analyze(self, text: str | None) -> Sentiment:
        return analyze_sentiment(text)


class LLMSentimentAdapter(SentimentPort):  # pragma: no cover - optional path
    def __init__(self, llm: LLMPort) -> None:
        self._llm = llm

    def analyze(self, text: str | None) -> Sentiment:
        if not text or not text.strip():
            return Sentiment.NEUTRAL
        answer = self._llm.complete(
            f"Clasifica el sentimiento del comentario en una palabra "
            f"(positive, neutral o negative):\n{text}",
            system="Eres un clasificador de sentimiento. Responde solo una palabra.",
            max_tokens=4,
            temperature=0.0,
        ).lower()
        for value in (Sentiment.POSITIVE, Sentiment.NEGATIVE):
            if value.value in answer:
                return value
        return Sentiment.NEUTRAL
