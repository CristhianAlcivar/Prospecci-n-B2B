from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..entities.sales_task import SalesTask


@dataclass
class SalesTaskFilter:
    workspace_id: str
    status: str | None = None  # None = any
    company_id: str | None = None
    limit: int = 1000


class SalesTaskRepository(ABC):
    @abstractmethod
    def add(self, task: SalesTask) -> SalesTask: ...

    @abstractmethod
    def get(self, task_id: str) -> SalesTask | None: ...

    @abstractmethod
    def update(self, task: SalesTask) -> SalesTask: ...

    @abstractmethod
    def delete(self, task_id: str) -> None: ...

    @abstractmethod
    def list(self, flt: SalesTaskFilter) -> list[SalesTask]:
        """Ordered by ``due_at`` ascending, undated ones last."""

    @abstractmethod
    def detach_project(self, project_id: str) -> None:
        """Set ``project_id = NULL`` on every task of a deleted project."""
