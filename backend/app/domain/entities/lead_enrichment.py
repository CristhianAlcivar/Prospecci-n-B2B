from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class LeadEnrichment:
    """Public / provider data attached to a lead (replaceable source)."""

    lead_id: str
    email: str | None = None
    phone: str | None = None
    company: str | None = None
    company_domain: str | None = None
    company_size: str | None = None
    industry: str | None = None
    seniority: str | None = None
    country: str | None = None
    source: str = "mock"
    confidence: float = 0.0
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    raw: dict = field(default_factory=dict)

    @property
    def completeness(self) -> float:
        """Fraction of useful fields that were resolved (0..1)."""
        fields = [
            self.email,
            self.phone,
            self.company,
            self.industry,
            self.seniority,
            self.country,
        ]
        filled = sum(1 for f in fields if f)
        return filled / len(fields)
