from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..entities.lead import Lead
from ..value_objects.enums import LeadStatus, PipelineStage


@dataclass
class LeadFilter:
    workspace_id: str
    status: LeadStatus | None = None
    stage: PipelineStage | None = None
    relevant: bool | None = None
    min_score: int | None = None
    search: str | None = None
    limit: int = 100
    offset: int = 0


class LeadRepository(ABC):
    """Aggregate repository: persists Lead together with its enrichment
    and current score, and reconstitutes the whole aggregate on read."""

    @abstractmethod
    def add(self, lead: Lead) -> Lead: ...

    @abstractmethod
    def get(self, lead_id: str) -> Lead | None: ...

    @abstractmethod
    def find_by_dedup_key(self, workspace_id: str, dedup_key: str) -> Lead | None: ...

    @abstractmethod
    def list(self, flt: LeadFilter) -> list[Lead]: ...

    @abstractmethod
    def update(self, lead: Lead) -> Lead: ...

    @abstractmethod
    def stats(self, workspace_id: str) -> dict: ...
