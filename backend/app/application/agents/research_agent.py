"""ResearchAgent — discovery skill: posts -> topic filter -> engagers.

Thin orchestrator over the discovery use cases so the workflow can speak
in terms of agents.
"""
from __future__ import annotations

from ...domain.entities.engagement import Engagement
from ...domain.entities.linkedin_post import LinkedInPost
from ...domain.entities.sales_profile import SalesProfile
from ..use_cases.discovery import (
    DiscoverRecentPosts,
    ExtractPostEngagers,
    FilterPostsByTopic,
)


class ResearchAgent:
    def __init__(
        self,
        discover: DiscoverRecentPosts,
        filter_by_topic: FilterPostsByTopic,
        extract_engagers: ExtractPostEngagers,
    ) -> None:
        self._discover = discover
        self._filter = filter_by_topic
        self._extract = extract_engagers

    def discover_posts(self, profile: SalesProfile, limit: int = 5) -> list[LinkedInPost]:
        return self._discover.execute(profile, limit)

    def filter_posts(
        self, posts: list[LinkedInPost], topic: str, icp_keywords: list[str] | None = None
    ) -> list[LinkedInPost]:
        return self._filter.execute(posts, topic, icp_keywords)

    def extract_engagers(self, posts: list[LinkedInPost], limit_per_post: int = 20) -> list[Engagement]:
        return self._extract.execute(posts, limit_per_post)
