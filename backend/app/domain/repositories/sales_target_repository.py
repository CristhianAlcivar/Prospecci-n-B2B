from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.sales_target import SalesTarget


class SalesTargetRepository(ABC):
    @abstractmethod
    def list(self, workspace_id: str, *, year: int | None = None) -> list[SalesTarget]: ...

    @abstractmethod
    def get(self, workspace_id: str, owner: str, year: int, month: int) -> SalesTarget | None: ...

    @abstractmethod
    def upsert(self, target: SalesTarget) -> SalesTarget:
        """Insert, or replace the amount of the existing (owner, year, month)."""

    @abstractmethod
    def delete(self, workspace_id: str, owner: str, year: int, month: int) -> None: ...
