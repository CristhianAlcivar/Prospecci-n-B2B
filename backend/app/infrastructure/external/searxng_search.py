"""Web search through a self-hosted SearXNG instance (JSON API, no key).

SearXNG fans one query out to Google, Bing, Brave, DuckDuckGo... and merges
the answers, parking the engines that turn it away. It is a drop-in search API
for :class:`HttpWebIntel` and the domain finder: same ``results`` /
``result_urls`` / ``raw_results`` / ``profile_results`` / ``find_*`` surface as
:class:`SerperSearch`, whose row handling it inherits — only where the organic
rows come from changes.

One difference on purpose: Serper swallows its failures and answers "nothing",
but a dead SearXNG, or one whose upstream engines ALL refused, raises
:class:`SearchUnavailable`. Its callers (``HttpWebIntel``, ``ChainedSearch``,
``CompositeDomainFinder``, the SRI resolver) catch it and fall back to the next
source; an empty list would read as a confident "no results" and stop them.

:class:`ChainedSearch` puts one source in front of another (SearXNG ->
OpenSERP -> Serper / OpenAI): the next is asked only when the previous fails or
finds nothing. Chains nest, so any number of sources line up.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

from .http_search import SerperSearch

logger = logging.getLogger("prospeccion.search_api")


class SearchUnavailable(RuntimeError):
    """The search source could not search (down, refused, every engine out)."""


class SearxngSearch(SerperSearch):
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 15.0,
        language: str = "es",
    ) -> None:
        super().__init__(api_key="", base_url=base_url, timeout=timeout)
        self._language = language

    def _organic(self, query: str) -> list[dict]:
        try:
            resp = httpx.get(
                f"{self._base}/search",
                params={"q": query, "format": "json", "language": self._language, "safesearch": 0},
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise SearchUnavailable(f"SearXNG inaccesible: {type(exc).__name__}") from exc
        if resp.status_code == 403:
            # The instance answers but refuses JSON: search.formats lacks "json".
            raise SearchUnavailable("SearXNG rechaza format=json (revisa search.formats)")
        if resp.status_code >= 400:
            raise SearchUnavailable(f"SearXNG respondió HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise SearchUnavailable("SearXNG devolvió algo que no es JSON") from exc
        # Brave, vía SearXNG, a veces devuelve su redirector sin host
        # («http:///go/v1/...»): no es un resultado que se pueda leer.
        rows = [
            r
            for r in (data.get("results") or [])
            if isinstance(r, dict) and urlparse(str(r.get("url") or "")).netloc
        ]
        down = data.get("unresponsive_engines") or []
        if not rows and down:
            # Zero results because every engine it asked failed is not
            # "nothing exists": let the next source try.
            names = ", ".join(str(d[0]) if isinstance(d, list) and d else str(d) for d in down)
            logger.warning("SearXNG: no engine answered %r (%s)", query, names)
            raise SearchUnavailable(f"ningún buscador de SearXNG respondió ({names})")
        # Map to Serper's row shape so every inherited method reads it as is.
        return [
            {"link": r["url"], "title": r.get("title"), "snippet": r.get("content")}
            for r in rows
        ]


class ChainedSearch:
    """``primary`` (SearXNG) first, ``secondary`` (Serper / OpenAI) when the
    primary fails or finds nothing. A method the secondary lacks (OpenAI has
    no ``raw_results``) just leaves the primary's answer standing."""

    def __init__(self, primary, secondary) -> None:
        self._primary = primary
        self._secondary = secondary

    def _chain(self, method: str, *args, **kwargs):
        error: Exception | None = None
        try:
            found = getattr(self._primary, method)(*args, **kwargs)
        except Exception as exc:
            logger.info("primary search %s failed: %s", method, exc)
            found, error = None, exc
        if found:
            return found
        fallback = getattr(self._secondary, method, None)
        if not callable(fallback):
            if error is not None:
                raise error
            return found
        return fallback(*args, **kwargs)

    def results(self, query: str, *, limit: int = 5) -> list[dict]:
        return self._chain("results", query, limit=limit)

    def result_urls(self, query: str, *, limit: int = 5) -> list[str]:
        return [r["url"] for r in self.results(query, limit=limit)]

    def raw_results(self, query: str, *, limit: int = 6) -> list[dict]:
        return self._chain("raw_results", query, limit=limit)

    def profile_results(self, query: str, *, limit: int = 10) -> list[dict]:
        return self._chain("profile_results", query, limit=limit)

    def find_domain(self, name: str, hint: str = "") -> str | None:
        return self._chain("find_domain", name, hint)

    def find_candidates(
        self, name: str, ruc: str = "", province: str = "", limit: int = 6
    ) -> list[str]:
        return self._chain("find_candidates", name, ruc, province, limit)
