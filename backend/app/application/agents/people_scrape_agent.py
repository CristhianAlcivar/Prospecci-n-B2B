"""PeopleScrapeAgent — pull a company's officials/team from PUBLIC web pages.

Scrapes the company's own site (team / "quiénes somos" / leadership pages) plus
public web mentions of its executives, then has the LLM extract the named people
and their roles WITH the source URL. This is public-page scraping only — never
LinkedIn (ToS); Apollo remains the licensed source for the full employee roster.

Best-effort and offline-safe: with no WebIntel / FakeLLM it returns nothing.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ...domain.entities.target_company import TargetCompany
from ..llm_json import extract_json_object
from ..ports.llm import LLMPort
from ..ports.web_intel import WebIntel, WebIntelPort

logger = logging.getLogger("prospeccion.people_scrape")

_SYSTEM = (
    "Eres un analista que extrae personas (funcionarios, directivos, ejecutivos, "
    "equipo) mencionadas EXPLÍCITAMENTE en páginas web públicas. Respondes SIEMPRE "
    "con JSON válido y nada más. NUNCA inventes nombres: solo los que aparezcan "
    "literalmente en la evidencia."
)

_PAGE_CHARS = 1200
_MAX_PAGES = 8


@dataclass
class ScrapedPerson:
    name: str
    title: str | None = None
    source_url: str | None = None


class PeopleScrapeAgent:
    def __init__(self, llm: LLMPort, web_intel: WebIntelPort | None = None) -> None:
        self._llm = llm
        self._web = web_intel

    def extract(self, company: TargetCompany, *, limit: int = 15) -> list[ScrapedPerson]:
        dossier = self._collect(company)
        if dossier is None or not dossier.pages:
            return []
        data = self._ask(company, dossier)
        if not data:
            return []
        out: list[ScrapedPerson] = []
        seen: set[str] = set()
        for raw in data.get("personas") or []:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("nombre") or "").strip()
            key = name.lower()
            # Guard against the model echoing the company name or junk.
            if not name or len(name) < 4 or key in seen or " " not in name:
                continue
            if company.name.strip().lower() in key:
                continue
            seen.add(key)
            out.append(
                ScrapedPerson(
                    name=name[:160],
                    title=(str(raw.get("cargo")).strip()[:160] or None)
                    if raw.get("cargo")
                    else None,
                    source_url=(str(raw.get("fuente")).strip()[:500] or None)
                    if raw.get("fuente")
                    else None,
                )
            )
            if len(out) >= limit:
                break
        return out

    def _collect(self, company: TargetCompany) -> WebIntel | None:
        if self._web is None or not company.domain:
            return None
        queries = [
            f'"{company.name}" (gerente OR director OR CEO OR presidente OR '
            'fundador OR "equipo directivo" OR ejecutivo)',
            f'"{company.name}" ("quiénes somos" OR "nuestro equipo" OR directorio)',
        ]
        try:
            return self._web.collect(company.domain, search_queries=queries, max_pages=_MAX_PAGES)
        except Exception as exc:  # best-effort
            logger.warning("people scrape web intel failed for %s: %s", company.domain, exc)
            return None

    def _ask(self, company: TargetCompany, dossier: WebIntel) -> dict | None:
        pages = []
        for p in dossier.pages[:_MAX_PAGES]:
            head = f"### {p.url}" + (f" — {p.title}" if p.title else "")
            pages.append(f"{head}\n{p.text[:_PAGE_CHARS]}")
        prompt = (
            f"## EMPRESA\n{company.name} ({company.domain})\n\n"
            "## PÁGINAS LEÍDAS (evidencia)\n" + "\n\n".join(pages) + "\n\n"
            "## TAREA\nExtrae las PERSONAS (funcionarios/directivos/ejecutivos/equipo) "
            "mencionadas con nombre y apellido en la evidencia, con su cargo y la URL "
            "donde aparecen. SOLO nombres reales presentes en el texto; NO inventes. "
            "Devuelve SOLO este JSON:\n"
            '{ "personas": [{"nombre": "Nombre Apellido", "cargo": "cargo o null", '
            '"fuente": "url o null"}] }\n'
            "Si no hay personas, devuelve personas: []."
        )
        try:
            raw = self._llm.complete(prompt, system=_SYSTEM, temperature=0.1, max_tokens=600)
        except Exception as exc:
            logger.warning("people scrape LLM failed for %s: %s", company.domain, exc)
            return None
        return extract_json_object(raw)
