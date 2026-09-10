"""No-op crawler. Returns no posts and no engagers, so the prospecting
workflow runs end-to-end but produces ZERO leads.

Use CRAWLER_PROVIDER=none when you want the app to stay empty instead of
generating sample data. Real LinkedIn engager discovery is ToS-restricted
and not implemented; contrast with MockCrawler, which fabricates a fixed
demo pool of 12 people on every run."""
from __future__ import annotations

from ...application.dto.external import RawEngager, RawPost
from ...application.ports.crawler import CrawlerPort


class NullCrawler(CrawlerPort):
    def discover_posts(self, profile_url: str, topic: str, limit: int = 10) -> list[RawPost]:
        return []

    def extract_engagers(self, post_url: str, limit: int = 50) -> list[RawEngager]:
        return []
