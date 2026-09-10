"""CompanyResearchAgent — the LLM brain of the company pipeline.

Skills:
  * ``research_company`` — deep-research one discovered company: gathers a
    web dossier (its site's key pages + accessible search results via the
    ``WebIntelPort``), has the LLM produce a structured investigation (what
    the company does, fit 0-100 vs the interest filter, why, suggested
    approach) and, when the model says critical info is missing, runs ONE
    extra round of targeted searches before finalizing (bounded deep-research
    loop).
  * ``plan_search_queries`` — turn the interest filter into several distinct
    web-search queries so scraping discovery actually finds companies.

Every method is best-effort: any LLM/parse/network failure degrades (shallow
evidence, or None) and the pipeline keeps running (offline-safe with FakeLLM).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.entities.target_company import TargetCompany
from ..dto.external import ProspectFilters, TechDetection
from ..llm_json import clamp_int, extract_json_array, extract_json_object, str_list
from ..ports.context import CommercialContextPort
from ..ports.llm import LLMPort
from ..ports.web_intel import WebIntel, WebIntelPort

logger = logging.getLogger("prospeccion.research")

_SYSTEM = (
    "Eres un analista de inteligencia comercial B2B. Respondes SIEMPRE con "
    "JSON válido y nada más, en español, sin inventar datos que no estén en "
    "la evidencia o que no sean conocimiento general verificable."
)

# Hard cap on extra search rounds per company (cost/latency guard).
_MAX_EXTRA_ROUNDS = 1
# Per-page and total caps when rendering the dossier into the prompt.
_PAGE_CHARS = 1100
_MAX_PROMPT_PAGES = 8


@dataclass
class CompanyResearch:
    """Structured result of investigating one company."""

    summary: str
    fit_score: int | None = None
    fit_reason: str = ""
    suggested_approach: str = ""
    industry: str | None = None
    size_estimate: str | None = None
    # Pages the agent actually read while researching (site + web), so the
    # UI can show what was scraped. Each: {url, title, source, snippet}.
    evidence: list[dict] = field(default_factory=list)


class CompanyResearchAgent:
    def __init__(
        self,
        llm: LLMPort,
        context: CommercialContextPort | None = None,
        web_intel: WebIntelPort | None = None,
        max_pages: int = 5,
    ) -> None:
        self._llm = llm
        self._context = context
        self._web = web_intel
        self._max_pages = max_pages

    # --- skill 1: per-company deep investigation ----------------------
    def research_company(
        self,
        company: TargetCompany,
        intel: TechDetection | None = None,
        *,
        filter_summary: str = "",
    ) -> CompanyResearch | None:
        dossier = self._collect_dossier(company)
        data = self._ask(company, intel, filter_summary, dossier, final=self._web is None)
        if data is None:
            return None

        # Bounded deep-research loop: the model may request extra targeted
        # searches once; we fetch them and ask for the final verdict.
        extra_queries = str_list(data.get("busquedas_adicionales"), limit=2)
        if extra_queries and self._web is not None and _MAX_EXTRA_ROUNDS > 0:
            logger.info("research %s: extra round for %s", company.domain, extra_queries)
            extra = self._safe_collect(company.domain, extra_queries, max_pages=0)
            if extra is not None and extra.pages:
                dossier = WebIntel(pages=(dossier.pages if dossier else []) + extra.pages)
            refined = self._ask(company, intel, filter_summary, dossier, final=True)
            if refined is not None:
                data = refined  # keep round-1 answer if refinement failed

        summary = str(data.get("resumen") or "").strip()
        if not summary:
            return None
        return CompanyResearch(
            summary=summary[:1200],
            fit_score=clamp_int(data.get("fit_score")),
            fit_reason=str(data.get("fit_razon") or "").strip()[:800],
            suggested_approach=str(data.get("enfoque_sugerido") or "").strip()[:800],
            industry=(str(data.get("industria")).strip()[:120] or None)
            if data.get("industria")
            else None,
            size_estimate=(str(data.get("tamano_estimado")).strip()[:50] or None)
            if data.get("tamano_estimado")
            else None,
            evidence=dossier.as_evidence() if dossier else [],
        )

    def _ask(
        self,
        company: TargetCompany,
        intel: TechDetection | None,
        filter_summary: str,
        dossier: WebIntel | None,
        *,
        final: bool,
    ) -> dict | None:
        try:
            raw = self._llm.complete(
                self._research_prompt(company, intel, filter_summary, dossier, final=final),
                system=_SYSTEM,
                temperature=0.2,
                max_tokens=600,
            )
        except Exception as exc:  # provider/network failure must not kill the run
            logger.warning("research LLM failed for %s: %s", company.domain, exc)
            return None
        data = extract_json_object(raw)
        if data is None:
            logger.info("research: non-JSON reply for %s (LLM=%s)", company.domain, self._llm.name)
        return data

    def _collect_dossier(self, company: TargetCompany) -> WebIntel | None:
        """Round 1: the company's own key pages + one generic mention search."""
        if self._web is None:
            return None
        return self._safe_collect(
            company.domain,
            [f'"{company.name}" {company.domain}'],
            max_pages=self._max_pages,
        )

    def _safe_collect(
        self, domain: str, queries: list[str], *, max_pages: int
    ) -> WebIntel | None:
        try:
            return self._web.collect(domain, search_queries=queries, max_pages=max_pages)
        except Exception as exc:  # adapter promised best-effort, but be safe
            logger.warning("web intel failed for %s: %s", domain, exc)
            return None

    def _research_prompt(
        self,
        c: TargetCompany,
        intel: TechDetection | None,
        filter_summary: str,
        dossier: WebIntel | None,
        *,
        final: bool,
    ) -> str:
        evidence: list[str] = [f"- Empresa: {c.name} (dominio: {c.domain})"]
        if c.tech_verdict:
            evidence.append(f"- Veredicto CCaaS del escaneo: {c.tech_verdict}")
        if c.technologies:
            evidence.append(f"- Tecnologías CCaaS detectadas: {', '.join(c.technologies)}")
        if intel is not None:
            if intel.title:
                evidence.append(f"- Título de la web: {intel.title}")
            if intel.description:
                evidence.append(f"- Meta descripción: {intel.description}")
            if intel.stack:
                evidence.append(f"- Stack web detectado: {', '.join(intel.stack)}")
            if intel.page_text and not (dossier and dossier.pages):
                # The dossier supersedes the single-page homepage text.
                evidence.append(f"- Texto visible de la portada:\n{intel.page_text}")
        if c.key_contacts:
            roles = ", ".join(filter(None, (k.title for k in c.key_contacts)))[:300]
            evidence.append(f"- Contactos conocidos: {len(c.key_contacts)} ({roles or 's/d'})")

        blocks = ["## EVIDENCIA RECOPILADA", *evidence]

        if dossier is not None and dossier.pages:
            pages = []
            for p in dossier.pages[:_MAX_PROMPT_PAGES]:
                label = "WEB EXTERNA" if p.source == "web" else "SITIO DE LA EMPRESA"
                head = f"### [{label}] {p.url}" + (f" — {p.title}" if p.title else "")
                pages.append(f"{head}\n{p.text[:_PAGE_CHARS]}")
            blocks.append("## PÁGINAS LEÍDAS\n" + "\n\n".join(pages))

        if self._context is not None:
            try:
                blocks.append(self._context.get().as_prompt_block())
            except Exception:  # pragma: no cover - CAG is optional context
                logger.exception("commercial context unavailable")
        if filter_summary:
            blocks.append(f"## FILTRO DE INTERÉS DEL USUARIO\n{filter_summary}")

        extra_line = (
            '  "busquedas_adicionales": []\n'
            if final
            else '  "busquedas_adicionales": ["máx 2 consultas web SOLO si falta info '
            'crítica para el fit; [] si la evidencia basta"]\n'
        )
        closing = (
            "Esta es la ronda final: NO pidas más búsquedas, entrega tu mejor veredicto."
            if final
            else "Si pides busquedas_adicionales, igualmente completa todos los demás campos "
            "con tu mejor estimación actual."
        )
        blocks.append(
            "## TAREA\n"
            "Investiga la empresa con la evidencia anterior y devuelve SOLO este JSON:\n"
            "{\n"
            '  "resumen": "qué hace la empresa y a quién sirve (2-4 frases, concreto)",\n'
            '  "industria": "industria principal o null",\n'
            '  "tamano_estimado": "p.ej. 51-200 empleados o null si no hay señales",\n'
            '  "fit_score": 0-100 (encaje con el filtro de interés y el contexto comercial),\n'
            '  "fit_razon": "por qué encaja o no (1-2 frases citando la evidencia)",\n'
            '  "enfoque_sugerido": "ángulo de contacto recomendado para ventas (1-2 frases)",\n'
            + extra_line
            + "}\n"
            + closing
        )
        return "\n\n".join(blocks)

    # --- skill 2: search-query planning -------------------------------
    def plan_search_queries(self, filters: ProspectFilters, *, max_queries: int = 4) -> list[str]:
        """Distinct web-search queries that would surface COMPANY websites
        matching the filter (not directories/listicles)."""
        parts: list[str] = []
        if filters.keywords:
            parts.append(f"- Palabras clave: {filters.keywords}")
        if filters.titles:
            parts.append(f"- Cargos objetivo: {', '.join(filters.titles[:6])}")
        if filters.org_locations:
            parts.append(f"- Ubicaciones: {', '.join(filters.org_locations[:6])}")
        if not parts:
            return []
        prompt = (
            "## FILTRO DE INTERÉS\n" + "\n".join(parts) + "\n\n## TAREA\n"
            f"Genera {max_queries} consultas de búsqueda web DISTINTAS (idioma local "
            "de cada ubicación; mezcla sinónimos del sector) para encontrar SITIOS "
            "WEB DE EMPRESAS que encajen con el filtro. Evita consultas que devuelvan "
            "directorios, rankings o noticias. Devuelve SOLO un array JSON de strings."
        )
        try:
            raw = self._llm.complete(prompt, system=_SYSTEM, temperature=0.5, max_tokens=300)
        except Exception as exc:
            logger.warning("query planning LLM failed: %s", exc)
            return []
        queries = str_list(extract_json_array(raw), limit=max_queries)
        if queries:
            logger.info("planned %d search queries via %s", len(queries), self._llm.name)
        return queries
