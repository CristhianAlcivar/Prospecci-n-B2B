from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class LinkedInPost:
    """A post discovered for a monitored sales profile."""

    sales_profile_id: str
    workspace_id: str
    post_url: str
    author_name: str
    content: str
    posted_at: datetime | None = None
    topic_relevance: float = 0.0  # 0..1, set by FilterPostsByTopic
    matched_topic: bool = False
    engagement_count: int = 0
    id: str = field(default_factory=new_id)
    discovered_at: datetime = field(default_factory=utcnow)
    raw: dict = field(default_factory=dict)
