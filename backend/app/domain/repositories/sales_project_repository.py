from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..entities.sales_project import SalesProject


@dataclass
class SalesProjectFilter:
    workspace_id: str
    status: str | None = None
    company_id: str | None = None
    search: str | None = None  # project name/description or account name
    limit: int = 1000


class SalesProjectRepository(ABC):
    @abstractmethod
    def add(self, project: SalesProject) -> SalesProject: ...

    @abstractmethod
    def get(self, project_id: str) -> SalesProject | None: ...

    @abstractmethod
    def update(self, project: SalesProject) -> SalesProject: ...

    @abstractmethod
    def delete(self, project_id: str) -> None: ...

    @abstractmethod
    def list(self, flt: SalesProjectFilter) -> list[SalesProject]:
        """Most recently updated first."""
