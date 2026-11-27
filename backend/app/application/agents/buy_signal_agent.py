"""BuySignalAgent — Fase 4: detect a company's buy signals (the "real
intelligence"): recent CX hiring, expansion, digital transformation, growth,
or visible service problems. Produces a structured list + a 0-30 score that
feeds the account scoring (replacing the technographic proxy).

Best-effort: gathers public web evidence (when a WebIntel adapter exists) and
has the LLM extract signals; any failure degrades to an inference from the
data already on hand (offline-safe with the FakeLLM).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.entities.target_company import TargetCompany
from ..llm_json import clamp_int, extract_json_object
from ..passages import select_passages
from ..ports.llm import LLMPort
from ..ports.web_intel import WebIntel, WebIntelPort
from ..prompt_context import SALES_DOC_TYPES, ContextAssembler, PromptContext
from ..web_scope import home_country, scope_to_country
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.buy_signals")

_SYSTEM = (
    "Eres un analista de inteligencia comercial B2B. Detectas señales de "
    "intención de compra en CX/contact center. Respondes SIEMPRE con JSON "
    "válido y nada más, en español, SIN inventar hechos: si la evidencia no "
    "respalda una señal, no la inventes."
)

_CATEGORIES = {"contratacion", "expansion", "transformacion", "crecimiento", "problema"}
_STRENGTHS = {"alta", "media", "baja"}
_PAGE_CHARS = 900
_MAX_PAGES = 8
_MAX_SNIPPETS = 12
# Passage selection: the part of a page that talks about hiring, expansion,
# digital channels or complaints — not its menu.
_SIGNAL_KEYWORDS = (
    "vacante", "empleo", "contrata", "postula", "se busca", "oferta laboral",
    "call center", "contact center", "experiencia del cliente", "servicio al cliente",
    "expansion", "nueva sucursal", "nueva agencia", "inaugura", "abre", "lanza",
    "app", "ecommerce", "e-commerce", "transformacion digital", "digital",
    "whatsapp", "chatbot", "omnicanal", "crecimiento", "inversion", "millones",
    "queja", "reclamo", "mala atencion", "demora", "denuncia",
)


@dataclass
class BuySignal:
    category: str
    description: str
    strength: str  # alta | media | baja
    source: str | None = None

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "description": self.description,
            "strength": self.strength,
            "source": self.source,
        }


@dataclass
class BuySignalResult:
    signals: list[BuySignal] = field(default_factory=list)
    score: int = 0  # 0-30
    summary: str = ""
    # Web pages read while looking for signals (each {url,title,source,snippet}).
    evidence: list[dict] = field(default_factory=list)


_STRENGTH_PTS = {"alta": 12, "media": 7, "baja": 3}


class BuySignalAgent:
    def __init__(
        self,
        llm: LLMPort,
        context: ContextAssembler | None = None,
        web_intel: WebIntelPort | None = None,
    ) -> None:
        self._llm = llm
        self._context = context
        self._web = web_intel

    def detect(
        self, company: TargetCompany, *, dossier: WebIntel | None = None
    ) -> BuySignalResult:
        """``dossier``: evidence another pass of the same investigation
        already gathered. Reused when it holds web evidence (no new
        searches); otherwise this agent runs its own signal searches."""
        evidence_text, evidence = self._gather(company, dossier)
        data = self._ask(company, evidence_text)
        if data is None:
            result = self._fallback(company)
            result.evidence = evidence
            return result

        signals: list[BuySignal] = []
        for raw in data.get("senales") or []:
            if not isinstance(raw, dict):
                continue
            cat = str(raw.get("categoria") or "").strip().lower()
            desc = str(raw.get("descripcion") or "").strip()
            strg = str(raw.get("fuerza") or "media").strip().lower()
            if cat not in _CATEGORIES or not desc:
                continue
            signals.append(
                BuySignal(
                    category=cat,
                    description=desc[:300],
                    strength=strg if strg in _STRENGTHS else "media",
                    source=(str(raw.get("fuente")).strip()[:300] or None)
                    if raw.get("fuente")
                    else None,
                )
            )
        score = clamp_int(data.get("score_0_30"), lo=0, hi=30)
        if score is None:
            score = min(30, sum(_STRENGTH_PTS.get(s.strength, 5) for s in signals))
        summary = str(data.get("resumen") or "").strip()[:400]
        return BuySignalResult(
            signals=signals[:8], score=score, summary=summary, evidence=evidence
        )

    def _gather(
        self, company: TargetCompany, dossier: WebIntel | None = None
    ) -> tuple[str, list[dict]]:
        """Returns (prompt evidence text, UI evidence rows)."""
        blocks: list[str] = []
        evidence: list[dict] = []
        if company.research_summary:
            blocks.append(
                "Investigación previa: " + wrap_untrusted(company.research_summary[:500])
            )
        if company.tech_verdict:
            blocks.append(f"Tecnología CX detectada: {company.tech_verdict}")
        intel = dossier if dossier is not None and dossier.has_web_evidence() else None
        if intel is None and self._web is not None:
            intel = self._safe_collect(company)
        if intel is not None and (intel.pages or intel.hits):
            # External pages first: signals live in news and job boards more
            # than on the company's own site.
            pages = sorted(intel.pages, key=lambda p: 0 if p.source == "web" else 1)
            for p in pages[:_MAX_PAGES]:
                head = f"[{p.url}]" + (f" {p.title}" if p.title else "")
                blocks.append(
                    f"{head}\n{wrap_untrusted(select_passages(p.text, _SIGNAL_KEYWORDS, _PAGE_CHARS))}"
                )
            snippets = [
                f"- [{h.url}] " + " — ".join(filter(None, (h.title, h.snippet)))
                for h in intel.hits[:_MAX_SNIPPETS]
                if h.title or h.snippet
            ]
            if snippets:
                blocks.append("Resultados de búsqueda:\n" + wrap_untrusted("\n".join(snippets)))
            evidence = intel.as_evidence()
        return "\n\n".join(blocks), evidence

    def _safe_collect(self, company: TargetCompany):
        queries = [
            f'"{company.name}" (contrata OR vacante OR empleo) '
            '("experiencia del cliente" OR "contact center" OR "call center" OR CX)',
            f'"{company.name}" (nueva sucursal OR expansión OR inaugura OR '
            'lanza OR app OR ecommerce OR "transformación digital")',
        ]
        try:
            intel = self._web.collect(company.domain, search_queries=queries, max_pages=0)
        except Exception as exc:  # adapter promised best-effort, but be safe
            logger.warning("buy-signal web intel failed for %s: %s", company.domain, exc)
            return None
        # A namesake's job ad in another country is not THIS company hiring.
        return scope_to_country(intel, home_country(company))

    def _ask(self, company: TargetCompany, evidence: str) -> dict | None:
        try:
            raw = self._llm.complete(
                self._prompt(company, evidence),
                system=with_untrusted_notice(_SYSTEM),
                temperature=0.2,
                max_tokens=600,
            )
        except Exception as exc:
            logger.warning("buy-signal LLM failed for %s: %s", company.domain, exc)
            return None
        return extract_json_object(raw)

    def _prompt(self, c: TargetCompany, evidence: str) -> str:
        # CAG + RAG first: a "signal" is only a signal relative to what we
        # sell and to whom. Until this was wired the agent received the
        # commercial context and silently ignored it, so it scored intent
        # against the model's generic idea of a CX buyer, not the ICP.
        blocks = list(self._build_context(c).blocks())
        blocks.append(f"## EMPRESA\n{c.name} ({c.domain}) — {c.industry or 'industria s/d'}")
        if evidence:
            blocks.append(f"## EVIDENCIA WEB\n{evidence}")
        else:
            blocks.append(
                "## EVIDENCIA WEB\n(sin evidencia web; infiere con cautela a partir "
                "de la industria y el tamaño, marcando las señales como fuerza baja)"
            )
        blocks.append(
            "## TAREA\n"
            "Identifica SEÑALES DE INTENCIÓN DE COMPRA para soluciones de CX/contact "
            "center. Categorías válidas: contratacion (contrata roles CX/digital), "
            "expansion (nuevas sucursales/países), transformacion (app, e-commerce, "
            "canales digitales), crecimiento (contrataciones masivas, nuevos productos), "
            "problema (quejas/mala reputación de servicio). Devuelve SOLO este JSON:\n"
            "{\n"
            '  "senales": [{"categoria": "...", "descripcion": "qué señal y por qué importa", '
            '"fuerza": "alta|media|baja", "fuente": "url o null"}],\n'
            '  "score_0_30": entero 0-30 (suma de la relevancia de las señales),\n'
            '  "resumen": "1 frase de la oportunidad de timing"\n'
            "}\n"
            "Si no hay señales reales, devuelve senales: [] y score_0_30: 0."
        )
        return "\n\n".join(blocks)

    def _build_context(self, company: TargetCompany) -> PromptContext:
        if self._context is None:
            return PromptContext()
        return self._context.for_company(
            company,
            extra="señales de intención de compra criterios de calificación",
            doc_types=SALES_DOC_TYPES,
        )

    # --- offline / failure inference ----------------------------------
    def _fallback(self, c: TargetCompany) -> BuySignalResult:
        signals: list[BuySignal] = []
        if c.tech_category == "competitor":
            techs = ", ".join(c.technologies) if c.technologies else "un CCaaS de la competencia"
            signals.append(
                BuySignal(
                    category="transformacion",
                    description=(
                        f"Ya invierte en CX con {techs}: presupuesto activo y plataforma "
                        "desplazable hacia Genesys."
                    ),
                    strength="media",
                )
            )
        elif c.tech_category == "none":
            signals.append(
                BuySignal(
                    category="transformacion",
                    description=(
                        "Sin CCaaS detectado: posible operación de atención fragmentada, "
                        "candidata a digitalizar (greenfield)."
                    ),
                    strength="baja",
                )
            )
        score = min(30, sum(_STRENGTH_PTS.get(s.strength, 5) for s in signals))
        return BuySignalResult(
            signals=signals,
            score=score,
            summary="Señales inferidas de la tecnología detectada (sin evidencia web).",
        )
