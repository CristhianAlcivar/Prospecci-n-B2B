from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..clock import utcnow
from ..services.sales_process import (
    CLOSING_PROJECT_STATUSES,
    OPEN_PROJECT_STATUSES,
    PROJECT_STATUSES,
    WON_PROJECT_STATUSES,
    win_probability,
)
from ..value_objects.enums import ProjectStatus
from ..value_objects.identifiers import new_id


@dataclass
class SalesProject:
    """A deal/engagement with an account (an account may have several):
    "Migración contact center a Genesys Cloud", USD 45.000, cierre en dic."""

    workspace_id: str
    company_id: str
    name: str
    description: str = ""
    status: str = ProjectStatus.OPORTUNIDAD.value
    amount: float | None = None
    currency: str = "USD"
    expected_close_date: date | None = None
    start_date: date | None = None
    end_date: date | None = None
    owner: str = ""
    # Manual win probability (0-100) while open; None = the status default.
    probability: int | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    closed_at: datetime | None = None

    def touch(self) -> None:
        self.updated_at = utcnow()

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_PROJECT_STATUSES

    @property
    def is_won(self) -> bool:
        return self.status in WON_PROJECT_STATUSES

    @property
    def win_probability(self) -> int:
        return win_probability(self.status, self.probability)

    @property
    def weighted_amount(self) -> float:
        return (self.amount or 0.0) * self.win_probability / 100.0

    def set_status(self, status: str, *, when: datetime | None = None) -> None:
        """Closing statuses (ganado/perdido/entregado) stamp ``closed_at`` once;
        going back to an open status clears it. ``en_ejecucion`` keeps
        whatever it had (it comes after "ganado")."""
        if status not in PROJECT_STATUSES:
            raise ValueError(f"Estado de proyecto no válido: {status}")
        if status in CLOSING_PROJECT_STATUSES:
            self.closed_at = self.closed_at or when or utcnow()
        elif status in OPEN_PROJECT_STATUSES:
            self.closed_at = None
        self.status = status
        self.touch()
