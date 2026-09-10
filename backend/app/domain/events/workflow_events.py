from __future__ import annotations

from dataclasses import dataclass, field

from .base import DomainEvent


@dataclass
class ProspectingCompleted(DomainEvent):
    run_id: str = ""
    workspace_id: str = ""
    stats: dict = field(default_factory=dict)
