from __future__ import annotations

from dataclasses import dataclass

from .base import DomainEvent


@dataclass
class LeadCreated(DomainEvent):
    lead_id: str = ""
    workspace_id: str = ""
    full_name: str = ""


@dataclass
class LeadScored(DomainEvent):
    lead_id: str = ""
    score: int = 0
    band: str = ""


@dataclass
class LeadDisqualified(DomainEvent):
    lead_id: str = ""
    reason: str = ""


@dataclass
class DraftGenerated(DomainEvent):
    lead_id: str = ""
    draft_id: str = ""
    channel: str = ""
