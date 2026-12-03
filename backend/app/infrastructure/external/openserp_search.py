"""Web search through a self-hosted OpenSERP instance (JSON API, no key).

OpenSERP (MIT, https://github.com/karust/openserp) loads Google, Bing,
DuckDuckGo... in a real Chromium and returns the organic results as JSON. It
is slower than SearXNG (a browser per query, ~5-10 s) but turned away less
often, so the container chains it right AFTER SearXNG.

Same drop-in surface as :class:`SerperSearch` (``results`` / ``raw_results`` /
``profile_results`` / ``find_*``); only where the organic rows come from
changes. Like :class:`SearxngSearch` it raises :class:`SearchUnavailable` when
it could not search at all (down, or every engine blocked), so the chain moves
on instead of reading "no results".
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

from .http_search import SerperSearch
from .searxng_search import SearchUnavailable

logger = logging.getLogger("prospeccion.search_api")

# Engines that index Ecuadorian companies and LinkedIn profiles. Asked in
# parallel ("balanced" megasearch) and merged.
DEFAULT_ENGINES = ("google", "bing", "duckduckgo")


class OpenserpSearch(SerperSearch):
    def __init__(
        self,
        base_url: str,
        *,
        engines: tuple[str, ...] = DEFAULT_ENGINES,
        timeout: float = 45.0,
        language: str = "ES",
    ) -> None:
        super().__init__(api_key="", base_url=base_url, timeout=timeout)
        self._engines = ",".join(engines)
        self._language = language

    def _organic(self, query: str) -> list[dict]:
        try:
            resp = httpx.get(
                f"{self._base}/mega/search",
                params={
                    "text": query,
                    "engines": self._engines,
                    "mode": "balanced",
                    "limit": 10,
                    "lang": self._language,
                },
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise SearchUnavailable(f"OpenSERP inaccesible: {type(exc).__name__}") from exc
        if resp.status_code >= 400:
            # 502 all_engines_failed / 403 when every engine was blocked: the
            # body says which and why («google: rate_limited»).
            try:
                why = (resp.json() or {}).get("message")
            except ValueError:
                why = None
            raise SearchUnavailable(
                f"OpenSERP respondió HTTP {resp.status_code}" + (f": {why}" if why else "")
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise SearchUnavailable("OpenSERP devolvió algo que no es JSON") from exc
        rows = [
            r
            for r in (data.get("results") or [])
            if isinstance(r, dict)
            and (r.get("type") or "organic") == "organic"
            and urlparse(str(r.get("url") or "")).netloc
        ]
        meta = data.get("meta") or {}
        if not rows and meta.get("engines_failed") and not meta.get("engines_responded"):
            errors = ", ".join(
                f"{e.get('engine')}: {e.get('message') or e.get('error')}"
                for e in meta.get("engine_errors") or []
                if isinstance(e, dict)
            ) or ", ".join(map(str, meta["engines_failed"]))
            logger.warning("OpenSERP: no engine answered %r (%s)", query, errors)
            raise SearchUnavailable(f"ningún buscador de OpenSERP respondió ({errors})")
        return [
            {"link": r["url"], "title": r.get("title"), "snippet": r.get("snippet")}
            for r in rows
        ]
