"""Real web search via an HTTP API (default: Serper.dev = Google results as
JSON), as a drop-in for the domain-finder methods used by the EC commercial
identity resolver and company enrichment.

Why: search-engine SCRAPING (DuckDuckGo/Bing HTML) is blocked on many networks
and datacenters — they return bot-challenge pages with no results — so the
"find the company's real website" step silently yields nothing. With a search
API key this works reliably; without one, the container falls back to scraping.
"""
from __future__ import annotations

import logging

import httpx

from .web_scraping_search import WebScrapingProspectSearch

logger = logging.getLogger("prospeccion.search_api")

# Reuse the scraper's host helpers so the deny-list (social/directories) and
# domain normalization stay identical across providers.
_domain_of = WebScrapingProspectSearch._domain_of
_is_denied = WebScrapingProspectSearch._is_denied


class SerperSearch:
    """Domain discovery via Serper.dev. Exposes the same ``find_domain`` /
    ``find_candidates`` surface as :class:`WebScrapingProspectSearch`."""

    def __init__(
        self, api_key: str, base_url: str = "https://google.serper.dev", *, timeout: float = 15.0
    ) -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def find_domain(self, name: str, hint: str = "") -> str | None:
        query = " ".join(p for p in (name, hint, "sitio web oficial") if p).strip()
        if not query:
            return None
        doms = self._search(query, limit=1)
        return doms[0] if doms else None

    def find_candidates(
        self, name: str, ruc: str = "", province: str = "", limit: int = 6
    ) -> list[str]:
        queries = [
            " ".join(p for p in (name, "Ecuador", "sitio web oficial") if p),
            " ".join(p for p in (name, province, "Ecuador") if p),
        ]
        if ruc:
            queries.append(f"{name} RUC {ruc}")
        out: list[str] = []
        seen: set[str] = set()
        for query in queries:
            if not query.strip():
                continue
            for dom in self._search(query, limit=limit):
                if dom not in seen:
                    seen.add(dom)
                    out.append(dom)
            if len(out) >= limit:
                break
        return out[:limit]

    def result_urls(self, query: str, *, limit: int = 5) -> list[str]:
        """Full result-page URLs in rank order (one per domain), skipping
        social networks and directories. Used by the web-intel adapter to
        gather deep-research evidence pages — unlike ``find_*``, which
        collapse results to bare domains."""
        return [r["url"] for r in self.results(query, limit=limit)]

    def results(self, query: str, *, limit: int = 5) -> list[dict]:
        """Like ``result_urls`` but keeping what Google already says about
        each result: ``{url, title, snippet}``. The snippet comes free with
        the API call and is often the very sentence the research needs
        ("Banco X atiende por WhatsApp..."), so the web-intel adapter uses it
        as evidence without downloading the page."""
        if not query.strip():
            return []
        out: list[dict] = []
        seen: set[str] = set()
        for item in self._organic(query):
            link = item.get("link") or ""
            dom = _domain_of(link)
            if not dom or dom in seen or _is_denied(dom):
                continue
            seen.add(dom)
            out.append(
                {
                    "url": link,
                    "title": str(item.get("title") or "").strip() or None,
                    "snippet": str(item.get("snippet") or "").strip() or None,
                }
            )
            if len(out) >= limit:
                break
        return out

    def raw_results(self, query: str, *, limit: int = 6) -> list[dict]:
        """Every organic row as ``{url, title, snippet}``, social hosts and
        repeated domains included — for looking one named person up."""
        if not query.strip():
            return []
        return [
            {
                "url": str(item.get("link") or ""),
                "title": str(item.get("title") or "").strip() or None,
                "snippet": str(item.get("snippet") or "").strip() or None,
            }
            for item in self._organic(query)
            if item.get("link")
        ][:limit]

    def profile_results(self, query: str, *, limit: int = 10) -> list[dict]:
        """LinkedIn profile results (``/in/``) as ``{url, title, snippet}``.
        ``results`` drops social hosts and keeps one row per domain — right
        for research, wrong here, where every row is a different person on
        the same host."""
        if not query.strip():
            return []
        out: list[dict] = []
        for item in self._organic(query):
            link = str(item.get("link") or "")
            if "linkedin.com/in/" not in link:
                continue
            out.append(
                {
                    "url": link,
                    "title": str(item.get("title") or "").strip() or None,
                    "snippet": str(item.get("snippet") or "").strip() or None,
                }
            )
            if len(out) >= limit:
                break
        return out

    def _search(self, query: str, *, limit: int) -> list[str]:
        return self._parse({"organic": self._organic(query)}, limit)

    def _organic(self, query: str) -> list[dict]:
        try:
            resp = httpx.post(
                f"{self._base}/search",
                headers={"X-API-KEY": self._key, "Content-Type": "application/json"},
                # gl/hl bias results to Ecuador / Spanish.
                json={"q": query, "gl": "ec", "hl": "es", "num": 10},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # network / auth / quota -> caller falls back
            logger.warning("Serper search failed for %r: %s", query, exc)
            return []
        return [i for i in (data.get("organic") or []) if isinstance(i, dict)]

    @staticmethod
    def _parse(data: dict, limit: int) -> list[str]:
        """External result domains, in rank order, skipping social/directories."""
        out: list[str] = []
        seen: set[str] = set()
        for item in (data.get("organic") or []):
            if not isinstance(item, dict):
                continue
            dom = _domain_of(item.get("link") or "")
            if not dom or dom in seen or _is_denied(dom):
                continue
            seen.add(dom)
            out.append(dom)
            if len(out) >= limit:
                break
        return out


class CompositeDomainFinder:
    """Try the primary finder (e.g. a search API) and fall back to the
    secondary (scraping) when it errors or returns nothing — so a quota/outage
    on the API never leaves resolution blind."""

    def __init__(self, primary, fallback) -> None:
        self._primary = primary
        self._fallback = fallback

    def find_domain(self, name: str, hint: str = "") -> str | None:
        try:
            found = self._primary.find_domain(name, hint)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("primary find_domain failed: %s", exc)
            found = None
        if found:
            return found
        return self._fallback.find_domain(name, hint)

    def find_candidates(
        self, name: str, ruc: str = "", province: str = "", limit: int = 6
    ) -> list[str]:
        try:
            found = self._primary.find_candidates(name, ruc, province, limit)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("primary find_candidates failed: %s", exc)
            found = []
        if found:
            return found
        return self._fallback.find_candidates(name, ruc, province, limit)
