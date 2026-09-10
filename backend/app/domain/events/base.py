from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow


@dataclass
class DomainEvent:
    """Base class for domain events. Subclasses add payload fields."""

    occurred_at: datetime = field(default_factory=utcnow)

    @property
    def name(self) -> str:
        return type(self).__name__
