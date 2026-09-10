from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id
from ..value_objects.linkedin_url import LinkedInUrl


@dataclass
class SalesProfile:
    """A LinkedIn target profile to monitor for a given topic.

    Maps the n8n input row: ``profile_url``, ``name``, ``tema`` (topic).
    """

    workspace_id: str
    profile_url: str
    name: str
    topic: str
    active: bool = True
    notes: str | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    last_run_at: datetime | None = None

    def __post_init__(self) -> None:
        # Validate/normalize the URL through the value object.
        self.profile_url = LinkedInUrl(self.profile_url).normalized

    def touch(self) -> None:
        self.updated_at = utcnow()

    def mark_run(self) -> None:
        self.last_run_at = utcnow()
        self.touch()

    def activate(self) -> None:
        self.active = True
        self.touch()

    def deactivate(self) -> None:
        self.active = False
        self.touch()
