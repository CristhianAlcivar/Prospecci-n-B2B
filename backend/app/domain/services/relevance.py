"""Heuristic relevance classifier — matches lead text against the topic
and the ICP keywords (from CAG). Deterministic default; an LLM classifier
can override it at the use-case layer."""
from __future__ import annotations

from dataclasses import dataclass

from .text import tokenize

# very common words we don't want to drive a topic match
_STOPWORDS = {
    "de", "la", "el", "y", "en", "a", "los", "las", "un", "una", "para", "con",
    "the", "of", "and", "in", "to", "for", "a", "an", "with", "on",
}


@dataclass
class RelevanceResult:
    relevant: bool
    confidence: float
    reason: str
    matched_terms: list[str]


def classify_relevance(
    text: str | None,
    topic: str,
    icp_keywords: list[str] | None = None,
) -> RelevanceResult:
    icp_keywords = icp_keywords or []
    haystack = set(tokenize(text or ""))
    if not haystack:
        return RelevanceResult(False, 0.2, "No text to evaluate", [])

    topic_terms = {t for t in tokenize(topic) if t not in _STOPWORDS and len(t) > 2}
    icp_terms = {t for t in (kw.lower() for kw in icp_keywords) if t}

    matched_topic = sorted(topic_terms & haystack)
    matched_icp = sorted({k for k in icp_terms if any(part in haystack for part in k.split())})
    matched = matched_topic + matched_icp

    if matched:
        # confidence grows with the share of topic terms matched
        coverage = len(matched_topic) / max(1, len(topic_terms))
        confidence = min(0.95, 0.55 + coverage * 0.4 + (0.1 if matched_icp else 0))
        return RelevanceResult(
            relevant=True,
            confidence=round(confidence, 2),
            reason="Matched: " + ", ".join(matched),
            matched_terms=matched,
        )
    return RelevanceResult(False, 0.5, "No topic/ICP terms matched", [])
