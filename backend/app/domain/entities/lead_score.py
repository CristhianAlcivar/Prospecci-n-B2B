from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import ScoreBand
from ..value_objects.identifiers import new_id
from ..value_objects.score import Score


@dataclass
class LeadScore:
    """A computed lead score with a transparent component breakdown."""

    lead_id: str
    value: int
    band: ScoreBand
    breakdown: dict[str, float] = field(default_factory=dict)
    rationale: str = ""
    model: str = "rule-based-v1"
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)

    @classmethod
    def from_value(
        cls,
        lead_id: str,
        raw_value: float,
        breakdown: dict[str, float] | None = None,
        rationale: str = "",
        model: str = "rule-based-v1",
    ) -> "LeadScore":
        score = Score.clamped(raw_value)
        return cls(
            lead_id=lead_id,
            value=score.value,
            band=score.band,
            breakdown=breakdown or {},
            rationale=rationale,
            model=model,
        )
