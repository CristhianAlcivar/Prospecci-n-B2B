"""Lead scoring policy — pure, deterministic, transparent.

This is the *business rule* for scoring. It takes primitive signals
(not infrastructure) so it is trivial to unit-test, and its weights can
be overridden from the CAG "scoring rules" static context.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..entities.lead_score import LeadScore
from ..value_objects.enums import EngagementType, Sentiment


@dataclass
class ScoringSignals:
    relevant: bool | None = None
    sentiment: Sentiment | None = None
    seniority: str | None = None
    engagement_type: EngagementType | None = None
    enrichment_completeness: float = 0.0  # 0..1
    has_email: bool = False
    topic_relevance: float = 0.0  # 0..1


@dataclass
class ScoringConfig:
    """Tunable weights. Defaults mirror ``commercial_context.yaml`` (CAG)."""

    relevant_yes: float = 30
    relevant_unknown: float = 10
    sentiment_positive: float = 20
    sentiment_neutral: float = 8
    sentiment_negative: float = -5
    sentiment_unknown: float = 5
    engagement_comment: float = 15
    engagement_repost: float = 12
    engagement_reaction: float = 6
    enrichment_weight: float = 10
    email_bonus: float = 5
    topic_weight: float = 10
    seniority_points: dict[str, float] = field(
        default_factory=lambda: {
            "c-level": 25,
            "founder": 25,
            "owner": 22,
            "vp": 22,
            "director": 18,
            "head": 16,
            "manager": 12,
            "lead": 10,
        }
    )
    seniority_default: float = 5

    @classmethod
    def from_mapping(cls, data: dict | None) -> "ScoringConfig":
        if not data:
            return cls()
        base = cls()
        for key, value in data.items():
            if hasattr(base, key):
                setattr(base, key, value)
        return base


class LeadScoringPolicy:
    def __init__(self, config: ScoringConfig | None = None) -> None:
        self.config = config or ScoringConfig()

    def _seniority_points(self, seniority: str | None) -> float:
        if not seniority:
            return self.config.seniority_default
        low = seniority.lower()
        for keyword, points in self.config.seniority_points.items():
            if keyword in low:
                return points
        return self.config.seniority_default

    def compute(self, lead_id: str, signals: ScoringSignals) -> LeadScore:
        c = self.config
        breakdown: dict[str, float] = {}

        if signals.relevant is True:
            breakdown["relevance"] = c.relevant_yes
        elif signals.relevant is None:
            breakdown["relevance"] = c.relevant_unknown
        else:
            breakdown["relevance"] = 0.0

        sentiment_map = {
            Sentiment.POSITIVE: c.sentiment_positive,
            Sentiment.NEUTRAL: c.sentiment_neutral,
            Sentiment.NEGATIVE: c.sentiment_negative,
            None: c.sentiment_unknown,
        }
        breakdown["sentiment"] = sentiment_map[signals.sentiment]

        breakdown["seniority"] = self._seniority_points(signals.seniority)

        engagement_map = {
            EngagementType.COMMENT: c.engagement_comment,
            EngagementType.REPOST: c.engagement_repost,
            EngagementType.REACTION: c.engagement_reaction,
            EngagementType.LIKE: c.engagement_reaction,
            None: 0.0,
        }
        breakdown["engagement"] = engagement_map.get(signals.engagement_type, 0.0)

        breakdown["enrichment"] = round(signals.enrichment_completeness * c.enrichment_weight, 1)
        breakdown["topic"] = round(signals.topic_relevance * c.topic_weight, 1)
        if signals.has_email:
            breakdown["email"] = c.email_bonus

        total = sum(breakdown.values())
        rationale = self._rationale(breakdown)
        return LeadScore.from_value(lead_id, total, breakdown=breakdown, rationale=rationale)

    @staticmethod
    def _rationale(breakdown: dict[str, float]) -> str:
        parts = [f"{k}: {v:+g}" for k, v in breakdown.items() if v]
        return "; ".join(parts) if parts else "no positive signals"
