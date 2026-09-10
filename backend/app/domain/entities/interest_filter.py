from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class InterestFilter:
    """The editable 'filtro de interés' that drives weekly company discovery.

    One per workspace. Mirrors the Apollo prospect-search filters plus an
    on/off switch so the scheduler knows whether to run for this workspace.
    """

    workspace_id: str
    name: str = "Filtro de interés"
    titles: list[str] = field(default_factory=list)
    seniorities: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    org_locations: list[str] = field(default_factory=list)
    employee_ranges: list[str] = field(default_factory=list)
    keywords: str | None = None
    enabled: bool = True
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def touch(self) -> None:
        self.updated_at = utcnow()
