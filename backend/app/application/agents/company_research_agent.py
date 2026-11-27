"""CompanyResearchAgent — the LLM brain of the company pipeline.

Skills:
  * ``research_company`` — deep-research one discovered company: gathers a
    web dossier (its site's key pages + search results via the
    ``WebIntelPort``) with one targeted query per *sales topic* of a contact-
    center deal (current platform, service channels, size of the operation,
    decision makers, public complaints, CX job openings, expansion news), has
    the LLM produce a structured investigation (what the company does, fit
    0-100 vs the interest filter, why, suggested approach) plus ``sales_intel``
    — evidence-backed findings per topic and the gaps it could not fill — and,
    when the model says critical info is missing, runs ONE extra round of
    targeted searches before finalizing (bounded deep-research loop).
  * ``plan_search_queries`` — turn the interest filter into several distinct
    web-search queries so scraping discovery actually finds companies.

Every method is best-effort: any LLM/parse/network failure degrades (shallow
evidence, or None) and the pipeline keeps running (offline-safe with FakeLLM).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from urllib.parse import urlparse

from .. import progress
from ...domain.clock import utcnow
from ...domain.entities.target_company import TargetCompany
from ..dto.external import ProspectFilters, TechDetection
from ..llm_json import clamp_int, extract_json_array, extract_json_object, str_list
from ..passages import keyword_hits, normalize, select_passages
from ..ports.context import CommercialContextPort
from ..ports.llm import LLMPort
from ..ports.web_intel import WebIntel, WebIntelPort
from ..web_scope import home_country, scope_to_country
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.research")

_SYSTEM = (
    "Eres un analista de inteligencia comercial B2B. Respondes SIEMPRE con "
    "JSON válido y nada más, en español, sin inventar datos que no estén en "
    "la evidencia o que no sean conocimiento general verificable."
)

# Hard cap on extra search rounds per company (cost/latency guard).
_MAX_EXTRA_ROUNDS = 1
# Topics with a source-backed finding after round 1 from which the extra round
# is skipped: it costs two more model/search waits to refine a ficha that
# already covers most of the deal.
_ENOUGH_TOPICS = 5
# Per-page and total caps when rendering the dossier into the prompt.
_PAGE_CHARS = 1100
_MAX_PROMPT_PAGES = 12
# Search-result snippets rendered per topic (they are short: ~300 chars).
_SNIPPETS_PER_TOPIC = 4
_MAX_FINDINGS = 20

_CONFIDENCE = ("alta", "media", "baja")

# Ceiling on the model's fit score after a deep research, by how many sales
# topics ended up with a solid (alta/media) finding: the model happily gives
# 85/100 on a homepage and two snippets. 0 topics -> 40, 5+ topics -> 100.
_FIT_CAP_BASE = 40
_FIT_CAP_PER_TOPIC = 12

# The sales topics of a contact-center deal, in priority order (when the
# query budget is smaller than the list, the first topics win). Each has
# the query that hunts for it — short and natural on purpose: scraped
# engines handle long OR-chains badly, and Google does fine with these — the
# keywords that pick the relevant passages out of a long page, the label of
# its gap when nothing is found, and the stems that tell whether the model
# already reported that gap in its own words.
_TOPICS: dict[str, dict] = {
    "plataforma": {
        "query": '"{name}" contact center Genesys OR Avaya OR Five9 OR Cisco OR NICE OR Twilio',
        "keywords": (
            "genesys", "avaya", "five9", "nice", "cisco", "twilio", "zendesk",
            "freshdesk", "salesforce", "talkdesk", "amazon connect", "3cx",
            "asterisk", "issabel", "vicidial", "mitel", "ivr", "pbx", "centralita",
            "telefonia", "omnicanal", "plataforma", "caso de exito", "contact center",
            "call center",
        ),
        "gap": "Plataforma o telefonía de contact center que usa hoy",
        "stems": ("plataforma", "telefon", "proveedor"),
    },
    "canales": {
        "query": '"{name}" Ecuador servicio al cliente WhatsApp línea de atención',
        "keywords": (
            "whatsapp", "chat", "chatbot", "call center", "contact center",
            "linea", "telefono", "1800", "1-800", "correo", "redes sociales",
            "atencion al cliente", "servicio al cliente", "app", "banca movil",
            "canal", "24/7", "horario",
        ),
        "gap": "Canales de atención (WhatsApp, chat, call center propio o tercerizado)",
        "stems": ("canal", "whatsapp"),
    },
    "operacion": {
        "query": '"{name}" Ecuador "call center" OR "contact center" agentes',
        "keywords": (
            "agentes", "asesores", "operadores", "ejecutivos de servicio",
            "sucursales", "agencias", "oficinas", "sedes", "colaboradores",
            "empleados", "tercerizado", "outsourcing", "bpo", "turnos",
            "llamadas", "posiciones", "call center", "contact center",
        ),
        "gap": "Tamaño de la operación de atención (agentes, sedes)",
        "stems": ("operaci", "agentes", "tamano", "sedes"),
    },
    "decisores": {
        "query": '"{name}" gerente servicio al cliente OR experiencia del cliente OR operaciones',
        "keywords": (
            "gerente", "director", "directora", "jefe", "jefa", "head",
            "vicepresidente", "coordinador", "experiencia del cliente", "cx",
            "servicio al cliente", "operaciones", "tecnologia", "sistemas", "ti",
            "cio", "cto", "transformacion digital",
        ),
        "gap": "Decisores de servicio al cliente / CX / operaciones / TI",
        "stems": ("decisor", "gerente", "contacto clave"),
    },
    "quejas": {
        "query": '"{name}" Ecuador quejas reclamos atención al cliente',
        "keywords": (
            "queja", "reclamo", "mala atencion", "no contestan", "demora",
            "espera", "denuncia", "defensoria", "insatisf", "pesimo", "malo",
            "nadie responde", "colgaron",
        ),
        "gap": "Quejas públicas sobre su servicio al cliente",
        "stems": ("queja", "reclam", "reputaci"),
    },
    "vacantes": {
        "query": '"{name}" vacante servicio al cliente OR "call center" OR "contact center" Ecuador',
        "keywords": (
            "vacante", "empleo", "contrata", "postula", "busca", "oferta laboral",
            "trabajo", "requisitos", "asesor", "agente", "ejecutivo", "call center",
            "contact center", "servicio al cliente", "atencion al cliente",
            "experiencia del cliente", "experiencia al cliente",
        ),
        "gap": "Vacantes de atención al cliente / CX",
        "stems": ("vacante", "empleo", "contrata"),
    },
    "noticias": {
        "query": '"{name}" Ecuador expansión OR "transformación digital" OR "nueva agencia"',
        "keywords": (
            "expansion", "nueva", "nuevo", "inaugura", "abre", "lanza",
            "transformacion digital", "digital", "inversion", "crecimiento",
            "alianza", "adquisicion", "millones", "app",
        ),
        "gap": "Noticias de expansión o transformación digital",
        "stems": ("noticia", "expansi", "transformaci"),
    },
}
_ALL_KEYWORDS: tuple[str, ...] = tuple(
    dict.fromkeys(kw for t in _TOPICS.values() for kw in t["keywords"])
)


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
    # Contact-center sales intelligence: {findings, gaps, queries,
    # web_evidence, generated_at} — see ``CompanyResearchAgent`` for the
    # exact shape. Empty when the research did not run.
    sales_intel: dict = field(default_factory=dict)
    # The raw dossier, so later passes of the same investigation (buy
    # signals, people) can reuse it instead of re-searching. Not persisted.
    dossier: WebIntel | None = field(default=None, repr=False, compare=False)


class CompanyResearchAgent:
    def __init__(
        self,
        llm: LLMPort,
        context: CommercialContextPort | None = None,
        web_intel: WebIntelPort | None = None,
        max_pages: int = 5,
        *,
        max_queries: int = 7,
    ) -> None:
        self._llm = llm
        self._context = context
        self._web = web_intel
        self._max_pages = max_pages
        # Topic queries per company in round 1 (the extra round adds <= 2).
        # Seven = one per sales topic: enough to cover the deal, and with the
        # adapter's politeness interval it keeps scraping at ~30 s per company.
        self._max_queries = max(0, max_queries)

    # --- skill 1: per-company deep investigation ----------------------
    def research_company(
        self,
        company: TargetCompany,
        intel: TechDetection | None = None,
        *,
        filter_summary: str = "",
        max_queries: int | None = None,
    ) -> CompanyResearch | None:
        """``max_queries`` overrides the constructor's per-company query
        budget for this call (the batch pipeline researches up to 20
        companies per run and must stay cheap; the one-click investigation
        uses the full budget)."""
        topic_queries = self.research_queries(company, limit=max_queries)
        if self._web is not None:
            progress.step(
                f"Lee el sitio {company.domain} y lanza {len(topic_queries)} "
                "búsquedas web, una por tema de venta",
                agent="investigacion",
                detail=[f"Sitio: https://{company.domain}"]
                + [f"Búsqueda web ({topic}): {q}" for q, topic in topic_queries.items()],
            )
        dossier = self._collect_dossier(company, list(topic_queries))
        if dossier is not None:
            progress.step(
                f"Analiza la evidencia: {len(dossier.pages)} página(s) leída(s) y "
                f"{len(dossier.hits)} resultado(s) web",
                agent="investigacion",
                detail=[f"Leyó: {p.url}" for p in dossier.pages[:14]],
            )
        data = self._ask(
            company, intel, filter_summary, dossier, topic_queries, final=self._web is None
        )
        if data is None:
            progress.done("investigacion", "El modelo no devolvió un análisis")
            return None
        requested = list(topic_queries)

        # Bounded deep-research loop: the model may request extra targeted
        # searches once; we fetch them and ask for the final verdict.
        extra_queries = str_list(data.get("busquedas_adicionales"), limit=2)
        covered = {
            f["topic"]
            for f in self._sales_intel(company, intel, data, dossier, requested)["findings"]
        }
        if len(covered) >= _ENOUGH_TOPICS:
            extra_queries = []
        if extra_queries and self._web is not None and _MAX_EXTRA_ROUNDS > 0:
            logger.info("research %s: extra round for %s", company.domain, extra_queries)
            progress.step(
                "Faltan datos: lanza búsquedas adicionales",
                agent="investigacion",
                detail=[f"Búsqueda web: {q}" for q in extra_queries],
            )
            extra = self._safe_collect(company, extra_queries, max_pages=0)
            requested += extra_queries
            if extra is not None and (extra.pages or extra.hits or extra.queries_run):
                dossier = (dossier or WebIntel()).merged(extra)
            progress.step("Análisis final con la evidencia ampliada", agent="investigacion")
            refined = self._ask(
                company, intel, filter_summary, dossier, topic_queries, final=True
            )
            if refined is not None:
                data = refined  # keep round-1 answer if refinement failed

        summary = str(data.get("resumen") or "").strip()
        if not summary:
            progress.done("investigacion", "El análisis no produjo un resumen utilizable")
            return None
        sales_intel = self._sales_intel(company, intel, data, dossier, requested)
        fit_score, fit_reason = self._bounded_fit(
            clamp_int(data.get("fit_score")),
            str(data.get("fit_razon") or "").strip()[:800],
            sales_intel["findings"],
        )
        progress.done(
            "investigacion",
            f"{len(sales_intel['findings'])} hallazgo(s) con fuente; encaje "
            f"{fit_score}/100",
            detail=[f"{f['topic']}: {f['finding']}" for f in sales_intel["findings"]],
        )
        return CompanyResearch(
            summary=summary[:1200],
            fit_score=fit_score,
            fit_reason=fit_reason,
            suggested_approach=str(data.get("enfoque_sugerido") or "").strip()[:800],
            industry=(str(data.get("industria")).strip()[:120] or None)
            if data.get("industria")
            else None,
            size_estimate=(str(data.get("tamano_estimado")).strip()[:50] or None)
            if data.get("tamano_estimado")
            else None,
            evidence=dossier.as_evidence() if dossier else [],
            sales_intel=sales_intel,
            dossier=dossier,
        )

    def _bounded_fit(
        self, fit_score: int | None, fit_reason: str, findings: list[dict]
    ) -> tuple[int | None, str]:
        """Cap the fit score by the evidence behind it (see ``_FIT_CAP_BASE``).
        Only after a deep research: without web intel nothing was searched, so
        an empty ``sales_intel`` says nothing about the evidence."""
        if self._web is None or fit_score is None:
            return fit_score, fit_reason
        solid = {f["topic"] for f in findings if f["confidence"] != "baja"}
        cap = _FIT_CAP_BASE + _FIT_CAP_PER_TOPIC * len(solid)
        if fit_score <= cap:
            return fit_score, fit_reason
        note = (
            f"(Encaje limitado a {cap}/100: solo {len(solid)} tema(s) de venta "
            "con evidencia sólida.)"
        )
        return cap, f"{fit_reason[: 800 - len(note) - 1]} {note}".strip()

    # --- research plan --------------------------------------------------
    def research_queries(
        self, company: TargetCompany, *, limit: int | None = None
    ) -> dict[str, str]:
        """query -> topic for round 1, in topic priority order, capped by
        ``limit`` (default: the constructor's ``max_queries``). Spanish,
        Ecuador-biased, company name quoted so a generic name does not drown
        in unrelated results."""
        name = " ".join((company.name or "").replace('"', " ").split())
        if not name:
            name = (company.domain or "").strip()
        if not name:
            return {}
        out: dict[str, str] = {}
        cap = self._max_queries if limit is None else max(0, limit)
        for topic, spec in list(_TOPICS.items())[:cap]:
            out[spec["query"].format(name=name)] = topic
        return out

    # --- sales intel ------------------------------------------------------
    def _sales_intel(
        self,
        company: TargetCompany,
        intel: TechDetection | None,
        data: dict,
        dossier: WebIntel | None,
        requested: list[str],
    ) -> dict:
        """Validate the model's findings against the evidence actually read.

        The hard rule: a finding must cite a URL that is in the dossier (or
        the homepage, for facts from the technographic scan of the site).
        Anything else is dropped — the model must not turn general knowledge
        into "evidence". Topics left without findings become gaps, so the
        salesperson sees what is unknown instead of a blank.
        """
        known = self._known_sources(company, intel, dossier)
        findings: list[dict] = []
        seen: set[tuple[str, str]] = set()
        raw_findings = data.get("hallazgos")
        for raw in raw_findings if isinstance(raw_findings, list) else []:
            if not isinstance(raw, dict):
                continue
            topic = normalize(str(raw.get("tema") or "")).strip()
            text = " ".join(str(raw.get("hallazgo") or "").split())[:400]
            if topic not in _TOPICS or not text:
                continue
            source = known.get(_url_key(str(raw.get("fuente") or "")))
            if source is None:
                logger.info("sales intel: dropped unbacked finding for %s: %s", company.domain, text)
                continue
            if (topic, text.lower()) in seen:
                continue
            seen.add((topic, text.lower()))
            conf = normalize(str(raw.get("confianza") or "")).strip()
            if conf not in _CONFIDENCE or not keyword_hits(text, _TOPICS[topic]["keywords"]):
                # A real source, but the sentence says nothing about the topic
                # it was filed under ("ofrece banca móvil" as the size of the
                # operation): kept, never as a confident finding.
                conf = "baja"
            findings.append(
                {
                    "topic": topic,
                    "finding": text,
                    "confidence": conf,
                    "source": source,
                }
            )
            if len(findings) >= _MAX_FINDINGS:
                break

        web_evidence = bool(dossier and dossier.has_web_evidence())
        gaps: list[str] = []
        if self._web is not None and not web_evidence:
            gaps.append(
                "Sin evidencia web: los buscadores no devolvieron resultados utilizables "
                "(bloqueo o sin resultados); solo se leyó el sitio propio."
            )
        model_gaps = str_list(data.get("vacios"), limit=10, max_len=200)
        gaps += model_gaps
        covered = {f["topic"] for f in findings}
        norm_gaps = [normalize(g) for g in model_gaps]
        for topic, spec in _TOPICS.items():
            if topic in covered:
                continue
            if any(stem in g for g in norm_gaps for stem in spec["stems"]):
                continue  # the model already explained this gap
            gaps.append(f"Sin evidencia: {spec['gap']}")

        if dossier is None:
            queries: list[str] = []
        elif dossier.queries_run is not None:
            queries = list(dict.fromkeys(dossier.queries_run))
        else:  # adapter does not report: assume what we asked for ran
            queries = list(dict.fromkeys(requested))
        return {
            "findings": findings,
            "gaps": gaps,
            "queries": queries,
            "web_evidence": web_evidence,
            "generated_at": utcnow().isoformat(timespec="seconds"),
        }

    @staticmethod
    def _known_sources(
        company: TargetCompany, intel: TechDetection | None, dossier: WebIntel | None
    ) -> dict[str, str]:
        """Normalized URL -> canonical URL of every source the model saw."""
        known: dict[str, str] = {}
        if dossier is not None:
            for url in [p.url for p in dossier.pages] + [h.url for h in dossier.hits]:
                if url:
                    known.setdefault(_url_key(url), url)
        if company.domain and (
            intel is not None or company.tech_verdict or company.technologies
        ):
            home = f"https://{company.domain}"
            known.setdefault(_url_key(home), home)
        known.pop("", None)
        return known

    def _ask(
        self,
        company: TargetCompany,
        intel: TechDetection | None,
        filter_summary: str,
        dossier: WebIntel | None,
        topic_queries: dict[str, str] | None = None,
        *,
        final: bool,
    ) -> dict | None:
        try:
            raw = self._llm.complete(
                self._research_prompt(
                    company, intel, filter_summary, dossier, topic_queries or {}, final=final
                ),
                system=with_untrusted_notice(_SYSTEM),
                temperature=0.2,
                max_tokens=1600,
            )
        except Exception as exc:  # provider/network failure must not kill the run
            logger.warning("research LLM failed for %s: %s", company.domain, exc)
            return None
        data = extract_json_object(raw)
        if data is None:
            logger.info("research: non-JSON reply for %s (LLM=%s)", company.domain, self._llm.name)
        return data

    def _collect_dossier(self, company: TargetCompany, queries: list[str]) -> WebIntel | None:
        """Round 1: the company's own key pages + one search per sales topic."""
        if self._web is None:
            return None
        return self._safe_collect(company, queries, max_pages=self._max_pages)

    def _safe_collect(
        self, company: TargetCompany, queries: list[str], *, max_pages: int
    ) -> WebIntel | None:
        """The dossier, minus results from namesakes in other countries."""
        try:
            intel = self._web.collect(
                company.domain, search_queries=queries, max_pages=max_pages
            )
        except Exception as exc:  # adapter promised best-effort, but be safe
            logger.warning("web intel failed for %s: %s", company.domain, exc)
            return None
        return scope_to_country(intel, home_country(company))

    def _research_prompt(
        self,
        c: TargetCompany,
        intel: TechDetection | None,
        filter_summary: str,
        dossier: WebIntel | None,
        topic_queries: dict[str, str] | None = None,
        *,
        final: bool,
    ) -> str:
        topic_queries = topic_queries or {}
        home = f"https://{c.domain}" if c.domain else ""
        scan_src = f" (fuente: {home})" if home else ""
        evidence: list[str] = [f"- Empresa: {c.name} (dominio: {c.domain})"]
        if c.tech_verdict:
            evidence.append(f"- Veredicto CCaaS del escaneo del sitio{scan_src}: {c.tech_verdict}")
        if c.technologies:
            evidence.append(
                f"- Tecnologías CCaaS detectadas en el sitio{scan_src}: {', '.join(c.technologies)}"
            )
        if intel is not None:
            if intel.title:
                evidence.append(f"- Título de la web: {wrap_untrusted(intel.title)}")
            if intel.description:
                evidence.append(f"- Meta descripción: {wrap_untrusted(intel.description)}")
            if intel.stack:
                evidence.append(f"- Stack web detectado: {', '.join(intel.stack)}")
            if intel.page_text and not (dossier and dossier.pages):
                # The dossier supersedes the single-page homepage text.
                evidence.append(
                    f"- Texto visible de la portada:\n{wrap_untrusted(intel.page_text)}"
                )
        if c.key_contacts:
            roles = ", ".join(filter(None, (k.title for k in c.key_contacts)))[:300]
            evidence.append(f"- Contactos conocidos: {len(c.key_contacts)} ({roles or 's/d'})")

        blocks = ["## EVIDENCIA RECOPILADA", *evidence]

        if dossier is not None and dossier.pages:
            pages = []
            for p in self._prompt_pages(dossier):
                label = "WEB EXTERNA" if p.source == "web" else "SITIO DE LA EMPRESA"
                topic = topic_queries.get(p.query or "")
                tag = f" (tema: {topic})" if topic else ""
                head = f"### [{label}]{tag} {p.url}" + (f" — {p.title}" if p.title else "")
                keywords = _TOPICS[topic]["keywords"] if topic else _ALL_KEYWORDS
                pages.append(
                    f"{head}\n{wrap_untrusted(select_passages(p.text, keywords, _PAGE_CHARS))}"
                )
            blocks.append("## PÁGINAS LEÍDAS\n" + "\n\n".join(pages))

        if dossier is not None and dossier.hits:
            blocks.append(self._snippets_block(dossier, topic_queries))
        if self._web is not None and dossier is not None and not dossier.has_web_evidence():
            blocks.append(
                "## RESULTADOS DE BÚSQUEDA\n(los buscadores no devolvieron resultados "
                "utilizables: solo hay evidencia del sitio propio. NO inventes hallazgos "
                "externos; repórtalos como vacíos)"
            )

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
        topics = "|".join(_TOPICS)
        blocks.append(
            "## TAREA\n"
            "Investiga la empresa con la evidencia anterior pensando en vender una "
            "plataforma de contact center (Genesys Cloud). Para cada tema de venta "
            f"({', '.join(_TOPICS)}) extrae hallazgos CONCRETOS. Regla dura: cada "
            "hallazgo debe estar respaldado por una página o resultado de búsqueda "
            "listado arriba y citar en \"fuente\" su URL EXACTA; lo que no esté en la "
            "evidencia NO es un hallazgo (no uses conocimiento general): va a \"vacios\". "
            "Una página sobre una filial u homónimo de OTRO país (mismo nombre, otra "
            "empresa) tampoco es un hallazgo. "
            "Devuelve SOLO este JSON:\n"
            "{\n"
            '  "resumen": "qué hace la empresa y a quién sirve (2-4 frases, concreto)",\n'
            '  "industria": "industria principal o null",\n'
            '  "tamano_estimado": "p.ej. 51-200 empleados o null si no hay señales",\n'
            '  "fit_score": 0-100 (encaje con el filtro de interés y el contexto comercial),\n'
            '  "fit_razon": "por qué encaja o no (1-2 frases citando la evidencia)",\n'
            '  "enfoque_sugerido": "ángulo de contacto recomendado para ventas (1-2 frases, '
            'apoyado en los hallazgos)",\n'
            f'  "hallazgos": [{{"tema": "{topics}", "hallazgo": "dato concreto (qué, '
            'cuánto, quién)", "confianza": "alta|media|baja", "fuente": "URL exacta de la '
            'evidencia"}],\n'
            '  "vacios": ["qué no se pudo averiguar, en frases cortas"],\n'
            + extra_line
            + "}\n"
            + closing
        )
        return "\n\n".join(blocks)

    @staticmethod
    def _prompt_pages(dossier: WebIntel) -> list:
        """Site pages first (bounded), then external pages: a big site must
        not push every external page out of the prompt."""
        site = [p for p in dossier.pages if p.source != "web"]
        web = [p for p in dossier.pages if p.source == "web"]
        keep_site = max(_MAX_PROMPT_PAGES - len(web), _MAX_PROMPT_PAGES // 2)
        return (site[:keep_site] + web)[:_MAX_PROMPT_PAGES]

    @staticmethod
    def _snippets_block(dossier: WebIntel, topic_queries: dict[str, str]) -> str:
        """Search-result snippets grouped by the topic of their query."""
        groups: dict[str, list[str]] = {}
        for h in dossier.hits:
            text = " ".join(filter(None, (h.title, h.snippet)))
            if not text:
                continue
            label = topic_queries.get(h.query or "") or "otras búsquedas"
            rows = groups.setdefault(label, [])
            if len(rows) < _SNIPPETS_PER_TOPIC:
                rows.append(f"- {h.url} — {text}")
        lines = ["## RESULTADOS DE BÚSQUEDA (fragmentos del buscador)"]
        for label, rows in groups.items():
            lines.append(f"### Tema: {label}")
            lines.append(wrap_untrusted("\n".join(rows)))
        return "\n".join(lines)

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
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.5, max_tokens=300
            )
        except Exception as exc:
            logger.warning("query planning LLM failed: %s", exc)
            return []
        queries = str_list(extract_json_array(raw), limit=max_queries)
        if queries:
            logger.info("planned %d search queries via %s", len(queries), self._llm.name)
        return queries


def _url_key(url: str) -> str:
    """Comparable form of a URL: no scheme, no www, no trailing slash, no
    fragment — so "https://www.x.com/a/" and "http://x.com/a" match."""
    url = (url or "").strip()
    if not url:
        return ""
    if "//" not in url:
        url = "//" + url
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    if not host:
        return ""
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{host}{path}{query}"
