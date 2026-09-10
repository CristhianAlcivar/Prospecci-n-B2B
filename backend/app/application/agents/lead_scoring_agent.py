"""LeadScoringAgent — relevance + scoring skill over a lead."""
from __future__ import annotations

from ...domain.entities.lead import Lead
from ...domain.value_objects.enums import EngagementType
from ..use_cases.leads import ScoreLead


class LeadScoringAgent:
    def __init__(self, score_lead: ScoreLead) -> None:
        self._score_lead = score_lead

    def score(
        self,
        lead: Lead,
        *,
        topic: str,
        icp_keywords: list[str] | None = None,
        engagement_type: EngagementType | None = None,
        topic_relevance: float = 0.0,
    ) -> Lead:
        return self._score_lead.execute(
            lead,
            topic=topic,
            icp_keywords=icp_keywords,
            engagement_type=engagement_type,
            topic_relevance=topic_relevance,
        )
