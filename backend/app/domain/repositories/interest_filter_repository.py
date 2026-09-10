from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.interest_filter import InterestFilter


class InterestFilterRepository(ABC):
    @abstractmethod
    def get_for_workspace(self, workspace_id: str) -> InterestFilter | None: ...

    @abstractmethod
    def upsert(self, flt: InterestFilter) -> InterestFilter: ...

    @abstractmethod
    def list_enabled(self) -> list[InterestFilter]:
        """All enabled filters across workspaces (drives the scheduler)."""
