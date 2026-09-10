"""Post discovery, topic filtering and engager extraction.

These are composable steps used by the ProspectingGraph; they transform
entities in memory and leave persistence to the workflow boundary.
"""
from __future__ import annotations

from ...domain.entities.engagement import Engagement
from ...domain.entities.linkedin_post import LinkedInPost
from ...domain.entities.sales_profile import SalesProfile
from ...domain.services.relevance import classify_relevance
from ...domain.value_objects.enums import EngagementType
from ..ports.crawler import CrawlerPort
from .leads import AnalyzeCommentSentiment

_VALID_ENGAGEMENT = {e.value for e in EngagementType}


class DiscoverRecentPosts:
    def __init__(self, crawler: CrawlerPort) -> None:
        self._crawler = crawler

    def execute(self, profile: SalesProfile, limit: int = 5) -> list[LinkedInPost]:
        raw_posts = self._crawler.discover_posts(profile.profile_url, profile.topic, limit)
        return [
            LinkedInPost(
                sales_profile_id=profile.id,
                workspace_id=profile.workspace_id,
                post_url=rp.post_url,
                author_name=rp.author_name,
                content=rp.content,
                posted_at=rp.posted_at,
                engagement_count=rp.engagement_count,
                raw=rp.raw,
            )
            for rp in raw_posts
        ]


class FilterPostsByTopic:
    """Keep posts relevant to the profile topic; annotate topic_relevance."""

    def execute(
        self,
        posts: list[LinkedInPost],
        topic: str,
        icp_keywords: list[str] | None = None,
    ) -> list[LinkedInPost]:
        for post in posts:
            result = classify_relevance(post.content, topic, icp_keywords)
            post.matched_topic = result.relevant
            post.topic_relevance = result.confidence if result.relevant else 0.0

        kept = [p for p in posts if p.matched_topic]
        # Fallback: never let an over-strict heuristic empty the pipeline.
        return kept or posts


class ExtractPostEngagers:
    def __init__(self, crawler: CrawlerPort, analyze_sentiment: "AnalyzeCommentSentiment") -> None:
        self._crawler = crawler
        self._analyze_sentiment = analyze_sentiment

    def execute(self, posts: list[LinkedInPost], limit_per_post: int = 20) -> list[Engagement]:
        engagements: list[Engagement] = []
        for post in posts:
            for r in self._crawler.extract_engagers(post.post_url, limit_per_post):
                etype = (
                    EngagementType(r.engagement_type)
                    if r.engagement_type in _VALID_ENGAGEMENT
                    else EngagementType.LIKE
                )
                sentiment = self._analyze_sentiment.execute(r.comment_text) if r.comment_text else None
                engagements.append(
                    Engagement(
                        post_id=post.id,
                        workspace_id=post.workspace_id,
                        actor_name=r.name,
                        actor_profile_url=r.profile_url,
                        actor_headline=r.headline,
                        type=etype,
                        comment_text=r.comment_text,
                        sentiment=sentiment,
                        raw=r.raw,
                    )
                )
        return engagements
