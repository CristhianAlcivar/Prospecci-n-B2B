"""Crawl4AI adapter (optional, experimental).

Crawl4AI gives LLM-friendly markdown extraction; Crawlee+Playwright are
the path for dynamic navigation. Real LinkedIn engager extraction is
ToS-restricted, so this adapter focuses on generic page content and
falls back to the mock crawler for engagers.
"""
from __future__ import annotations

import asyncio

from ...application.dto.external import RawEngager, RawPost
from ...application.ports.crawler import CrawlerPort
from ...domain.clock import utcnow
from .mock_crawler import MockCrawler


class Crawl4AICrawler(CrawlerPort):
    def __init__(self) -> None:
        try:
            from crawl4ai import AsyncWebCrawler  # noqa: F401
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "crawl4ai not installed. `pip install -r requirements-optional.txt` "
                "and `playwright install chromium`."
            ) from exc
        self._fallback = MockCrawler()

    def discover_posts(self, profile_url: str, topic: str, limit: int = 10) -> list[RawPost]:
        try:
            markdown = asyncio.run(self._crawl_markdown(profile_url))
        except Exception:  # pragma: no cover - network/runtime dependent
            return self._fallback.discover_posts(profile_url, topic, limit)
        snippet = (markdown or "").strip()[:2000]
        if not snippet:
            return self._fallback.discover_posts(profile_url, topic, limit)
        return [
            RawPost(
                post_url=profile_url,
                author_name="(crawl4ai)",
                content=snippet,
                posted_at=utcnow(),
                raw={"source": "crawl4ai"},
            )
        ]

    def extract_engagers(self, post_url: str, limit: int = 50) -> list[RawEngager]:
        # Public engager lists are not reliably accessible; defer to mock.
        return self._fallback.extract_engagers(post_url, limit)

    async def _crawl_markdown(self, url: str) -> str:  # pragma: no cover - optional
        from crawl4ai import AsyncWebCrawler

        async with AsyncWebCrawler() as crawler:
            result = await crawler.arun(url=url)
            return getattr(result, "markdown", "") or ""
