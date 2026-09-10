from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import EngagementType, Sentiment
from ..value_objects.identifiers import new_id


@dataclass
class Engagement:
    """A person who interacted with a post (like/comment/repost)."""

    post_id: str
    workspace_id: str
    actor_name: str
    type: EngagementType
    actor_profile_url: str | None = None
    actor_headline: str | None = None
    comment_text: str | None = None
    sentiment: Sentiment | None = None
    occurred_at: datetime | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    raw: dict = field(default_factory=dict)
