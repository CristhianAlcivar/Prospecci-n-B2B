from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from ..entities.sales_activity import SalesActivity


class SalesActivityRepository(ABC):
    @abstractmethod
    def add(self, activity: SalesActivity) -> SalesActivity: ...

    @abstractmethod
    def get(self, activity_id: str) -> SalesActivity | None: ...

    @abstractmethod
    def delete(self, activity_id: str) -> None: ...

    @abstractmethod
    def list_by_company(self, company_id: str) -> list[SalesActivity]:
        """Newest first (by ``occurred_at``)."""

    @abstractmethod
    def list_recent(self, workspace_id: str, limit: int = 50) -> list[SalesActivity]:
        """The workspace's latest activities, newest first."""

    @abstractmethod
    def latest_by_company(self, workspace_id: str) -> dict[str, SalesActivity]:
        """The most recent activity of every account, in ONE query (board)."""

    @abstractmethod
    def count_since(self, workspace_id: str, since: datetime) -> int: ...

    @abstractmethod
    def detach_project(self, project_id: str) -> None:
        """Set ``project_id = NULL`` on every activity of a deleted project."""
