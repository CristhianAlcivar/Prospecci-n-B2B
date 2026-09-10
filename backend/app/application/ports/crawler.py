from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import RawEngager, RawPost


class CrawlerPort(ABC):
    """Discovery of posts and their engagers.

    Implementations: a deterministic mock (default), Crawl4AI for
    LLM-friendly extraction, or Crawlee+Playwright for dynamic navigation.
    """

    @abstractmethod
    def discover_posts(self, profile_url: str, topic: str, limit: int = 10) -> list[RawPost]: ...

    @abstractmethod
    def extract_engagers(self, post_url: str, limit: int = 50) -> list[RawEngager]: ...
