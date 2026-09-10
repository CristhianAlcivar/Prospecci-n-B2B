from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class Workspace:
    """A tenant: groups users, profiles, leads and knowledge."""

    name: str
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
