"""Web search through OpenAI's hosted ``web_search`` tool, as a drop-in search
API for :class:`HttpWebIntel` (same ``results`` / ``result_urls`` /
``profile_results`` surface as :class:`SerperSearch`).

Why: engine scraping is turned away on most networks and Serper needs its own
key. A workspace that already runs on an OpenAI key can search with it instead
(``SEARCH_API_PROVIDER=openai``).

The model only RELAYS what the search tool returned, and is not trusted to: a
row is kept only when its URL is among the sources the tool itself reports, and
a LinkedIn profile only when its title matches the profile's URL slug. Costs a
model call per query (~10 s, several thousand tokens) — far more than Serper.
"""
from __future__ import annotations

import logging
import unicodedata
from urllib.parse import unquote, urlparse

from ...application.llm_json import extract_json_object

logger = logging.getLogger("prospeccion.search_api")

_PROMPT = (
    "Busca en la web EXACTAMENTE esta consulta, sin reformularla:\n{query}\n\n"
    "Devuelve SOLO este JSON con hasta {limit} resultados, en el orden del buscador, "
    "copiando el título y el extracto tal como los muestra el resultado (no los "
    "redactes ni completes de memoria):\n"
    '{{"resultados": [{{"url": "...", "titulo": "...", "extracto": "... o null"}}]}}\n'
    "Si la búsqueda no devuelve nada, responde resultados: []."
)


def _norm(url: str) -> str:
    """URL without query/fragment/trailing slash, for matching a relayed row
    to a reported source (the tool appends its own tracking parameters)."""
    p = urlparse(unquote((url or "").strip()))
    return f"{p.netloc.lower()}{p.path.rstrip('/').lower()}"


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


class OpenAIWebSearch:
    def __init__(self, api_key: str, model: str, *, timeout: float = 60.0) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "openai not installed. `pip install -r requirements-optional.txt`"
            ) from exc
        from ..llm.openai_llm import openai_base_url

        self._client = OpenAI(api_key=api_key, timeout=timeout, base_url=openai_base_url())
        self._model = model

    def results(self, query: str, *, limit: int = 5) -> list[dict]:
        """``{url, title, snippet}`` rows the search tool vouches for."""
        if not query.strip():
            return []
        return self._search(query, limit)[:limit]

    def raw_results(self, query: str, *, limit: int = 6) -> list[dict]:
        """Like ``results``; here for parity with the other search APIs, whose
        ``results`` filter social hosts out."""
        return self.results(query, limit=limit)

    def result_urls(self, query: str, *, limit: int = 5) -> list[str]:
        return [r["url"] for r in self.results(query, limit=limit)]

    def profile_results(self, query: str, *, limit: int = 10) -> list[dict]:
        """LinkedIn profile results (``/in/``) whose title names the person
        the profile URL belongs to."""
        if not query.strip():
            return []
        out = [
            row
            for row in self._search(query, limit)
            if "linkedin.com/in/" in row["url"] and self._title_matches_slug(row)
        ]
        return out[:limit]

    @staticmethod
    def _title_matches_slug(row: dict) -> bool:
        """LinkedIn slugs carry the person's name (``/in/ana-ruiz-1a2b``), so a
        title naming somebody else is a mix-up between results — drop it."""
        slug = _fold(unquote(urlparse(row["url"]).path.split("/in/", 1)[-1]))
        name = _fold((row.get("title") or "").split(" - ")[0].split("|")[0])
        return any(len(w) > 2 and w in slug for w in name.split())

    def _search(self, query: str, limit: int) -> list[dict]:
        response = self._client.responses.create(
            model=self._model,
            tools=[{"type": "web_search"}],
            tool_choice="required",
            include=["web_search_call.action.sources"],
            input=_PROMPT.format(query=query, limit=limit),
        )
        sources: set[str] = set()
        text = ""
        for item in response.output:
            if item.type == "web_search_call":
                for src in getattr(item.action, "sources", None) or []:
                    sources.add(_norm(getattr(src, "url", "") or ""))
            elif item.type == "message":
                text += "".join(getattr(part, "text", "") or "" for part in item.content)
        data = extract_json_object(text) or {}
        rows: list[dict] = []
        seen: set[str] = set()
        for raw in data.get("resultados") or []:
            if not isinstance(raw, dict):
                continue
            url = str(raw.get("url") or "").strip()
            key = _norm(url)
            if not url.startswith("http") or key in seen or key not in sources:
                continue  # not a result the tool reported: the model made it up
            seen.add(key)
            rows.append(
                {
                    "url": url,
                    "title": str(raw.get("titulo") or "").strip() or None,
                    "snippet": str(raw.get("extracto") or "").strip() or None,
                }
            )
        if data.get("resultados") and not rows:
            logger.info("openai search: no relayed row matched a source for %r", query)
        return rows
