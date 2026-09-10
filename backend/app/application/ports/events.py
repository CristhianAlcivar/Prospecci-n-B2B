from __future__ import annotations

from abc import ABC, abstractmethod

from ...domain.events.base import DomainEvent


class EventPublisher(ABC):
    """Publish domain events (logging now; a real bus later)."""

    @abstractmethod
    def publish(self, event: DomainEvent) -> None: ...
