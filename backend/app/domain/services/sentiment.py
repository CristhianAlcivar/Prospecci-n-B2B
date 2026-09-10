"""Lexical sentiment heuristic (ES/EN) — deterministic offline default.

Used by AnalyzeCommentSentiment when no LLM sentiment provider is set.
Pure function: easy to unit-test and free to run.
"""
from __future__ import annotations

from ..value_objects.enums import Sentiment
from .text import tokenize

_POSITIVE = {
    # es
    "excelente", "genial", "increíble", "increible", "gracias", "útil", "util",
    "interesante", "encanta", "encantó", "encanto", "bueno", "buena", "buenísimo",
    "felicidades", "enhorabuena", "totalmente", "acuerdo", "potente", "valioso",
    "love", "great", "awesome", "amazing", "helpful", "insightful", "thanks",
    "excellent", "fantastic", "agree", "valuable", "brilliant", "perfect", "win",
}
_NEGATIVE = {
    # es
    "malo", "mala", "terrible", "pésimo", "pesimo", "horrible", "no", "nunca",
    "desacuerdo", "spam", "inútil", "inutil", "decepción", "decepcion", "caro",
    "problema", "fraude", "estafa", "aburrido", "lento",
    "bad", "terrible", "awful", "useless", "spam", "scam", "boring", "overrated",
    "disagree", "waste", "expensive", "poor", "worst", "hate",
}
_NEGATORS = {"no", "not", "nunca", "never", "sin", "tampoco"}


def analyze_sentiment(text: str | None) -> Sentiment:
    if not text or not text.strip():
        return Sentiment.NEUTRAL

    tokens = tokenize(text)
    score = 0
    for i, tok in enumerate(tokens):
        # A negator within the previous 2 tokens flips polarity
        # (handles "no excelente" and "no es excelente").
        negated = any(w in _NEGATORS for w in tokens[max(0, i - 2):i])
        if tok in _POSITIVE:
            score += -1 if negated else 1
        elif tok in _NEGATIVE and tok not in _NEGATORS:
            score += 1 if negated else -1

    if score > 0:
        return Sentiment.POSITIVE
    if score < 0:
        return Sentiment.NEGATIVE
    return Sentiment.NEUTRAL
