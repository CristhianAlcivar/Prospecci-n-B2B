from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.sales_profile import SalesProfile


class SalesProfileRepository(ABC):
    @abstractmethod
    def add(self, profile: SalesProfile) -> SalesProfile: ...

    @abstractmethod
    def get(self, profile_id: str) -> SalesProfile | None: ...

    @abstractmethod
    def get_by_url(self, workspace_id: str, normalized_url: str) -> SalesProfile | None: ...

    @abstractmethod
    def list(self, workspace_id: str, active_only: bool = False) -> list[SalesProfile]: ...

    @abstractmethod
    def update(self, profile: SalesProfile) -> SalesProfile: ...
