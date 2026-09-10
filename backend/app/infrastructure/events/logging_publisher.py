"""Minimal event publisher that logs domain events. Replace with a real
message bus (e.g. Redis/Rabbit) without touching use cases."""
from __future__ import annotations

import logging

from ...application.ports.events import EventPublisher
from ...domain.events.base import DomainEvent

logger = logging.getLogger("prospeccion.events")


class LoggingEventPublisher(EventPublisher):
    def publish(self, event: DomainEvent) -> None:
        payload = {k: v for k, v in event.__dict__.items() if k != "occurred_at"}
        logger.info("domain_event %s %s", event.name, payload)
