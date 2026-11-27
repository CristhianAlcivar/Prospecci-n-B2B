"""Port for gathering web evidence about one company (deep research).

The research agent asks for a *dossier*: the company's own site (homepage +
key internal pages) plus, optionally, pages found via web searches. The
adapter decides how to fetch; the agent only sees clean page text.

Besides full pages, a dossier carries the search *hits* themselves (title +
snippet per result). Engines already summarise each result in that snippet,
so the agent gets evidence even for results whose page it never downloads
(budget) or cannot download (paywall, timeout).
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
    # The search query that surfaced this page (web pages only), so agents
    # can tell which research topic the page is evidence for.
    query: str | None = None


@dataclass
class SearchHit:
    """One search-engine result: where it points and what the engine says
    about it. Cheap evidence — no page download involved."""

    url: str
    title: str | None = None
    snippet: str | None = None
    query: str | None = None


@dataclass
class WebIntel:
    """Evidence dossier for one company."""

    pages: list[PageContent] = field(default_factory=list)
    error: str | None = None
    # Search results (with snippets) for the requested queries.
    hits: list[SearchHit] = field(default_factory=list)
    # Queries actually sent to a search engine/API. ``None`` means the adapter
    # does not report it (callers then assume every requested query ran);
    # a query skipped because every engine was parked is NOT listed.
    queries_run: list[str] | None = None

    def has_web_evidence(self) -> bool:
        """True when the searches returned something usable (a result
        snippet or an external page), i.e. evidence beyond the company's
        own site."""
        return bool(self.hits) or any(p.source == "web" for p in self.pages)

    def merged(self, other: WebIntel | None) -> WebIntel:
        """A new dossier with ``other``'s evidence appended (extra rounds)."""
        if other is None:
            return self
        runs = None
        if self.queries_run is not None or other.queries_run is not None:
            runs = list(self.queries_run or []) + list(other.queries_run or [])
        return WebIntel(
            pages=self.pages + other.pages,
            error=self.error or other.error,
            hits=self.hits + other.hits,
            queries_run=runs,
        )

    def as_evidence(self, *, limit: int = 12, snippet_chars: int = 240) -> list[dict]:
        """Reduce the read pages to UI-ready evidence rows: where the agent
        looked and a short snippet of what it found. Deduplicated by URL.
        Search hits whose page was not downloaded follow the pages, with the
        engine's snippet — they were evidence too."""
        out: list[dict] = []
        seen: set[str] = set()
        rows = [(p.url, p.title, p.source, p.text) for p in self.pages] + [
            (h.url, h.title, "web", h.snippet) for h in self.hits
        ]
        for url, title, source, text in rows:
            url = (url or "").strip()
            if not url or url in seen:
                continue
            seen.add(url)
            out.append(
                {
                    "url": url,
                    "title": (title or "").strip() or None,
                    "source": source,  # "site" | "web"
                    "snippet": " ".join((text or "").split())[:snippet_chars],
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

    def profile_hits(self, queries: list[str], *, limit: int = 10) -> list[SearchHit]:
        """Public social-network PROFILE results (LinkedIn ``/in/``) for the
        given queries: what the search engine shows about each profile (title
        + snippet), never the profile page itself — the network is not
        visited. Optional capability: adapters without a search ladder return
        nothing."""
        return []

    def person_hits(self, queries: list[str], *, limit: int = 6) -> list[list[SearchHit]]:
        """Raw search results per query, UNFILTERED (social hosts and repeated
        hosts included): what the web says about one named person. Title +
        snippet only, no page is fetched. Same length and order as
        ``queries``; optional like ``profile_hits``."""
        return [[] for _ in queries]
