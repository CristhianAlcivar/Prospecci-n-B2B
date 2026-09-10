"""Port for gathering web evidence about one company (deep research).

The research agent asks for a *dossier*: the company's own site (homepage +
key internal pages) plus, optionally, pages found via web searches. The
adapter decides how to fetch; the agent only sees clean page text.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class PageContent:
    """One fetched page, reduced to LLM-ready text."""

    url: str
    text: str
    title: str | None = None
    source: str = "site"  # site (company's own pages) | web (search result)


@dataclass
class WebIntel:
    """Evidence dossier for one company."""

    pages: list[PageContent] = field(default_factory=list)
    error: str | None = None

    def as_evidence(self, *, limit: int = 12, snippet_chars: int = 240) -> list[dict]:
        """Reduce the read pages to UI-ready evidence rows: where the agent
        looked and a short snippet of what it found. Deduplicated by URL."""
        out: list[dict] = []
        seen: set[str] = set()
        for p in self.pages:
            url = (p.url or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            out.append(
                {
                    "url": url,
                    "title": (p.title or "").strip() or None,
                    "source": p.source,  # "site" | "web"
                    "snippet": " ".join((p.text or "").split())[:snippet_chars],
                }
            )
            if len(out) >= limit:
                break
        return out


class WebIntelPort(ABC):
    @abstractmethod
    def collect(
        self,
        domain: str,
        *,
        search_queries: list[str] | None = None,
        max_pages: int = 5,
    ) -> WebIntel:
        """Fetch the company's key pages (and search-result pages for the
        given queries). Best-effort: never raises, skips what fails."""
        ...
