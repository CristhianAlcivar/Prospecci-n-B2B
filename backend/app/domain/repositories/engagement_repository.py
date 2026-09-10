from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.engagement import Engagement


class EngagementRepository(ABC):
    @abstractmethod
    def add_many(self, engagements: list[Engagement]) -> list[Engagement]: ...

    @abstractmethod
    def list_by_post(self, post_id: str) -> list[Engagement]: ...
