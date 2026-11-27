"""ConsultiveHypothesisAgent — turns a company's evidence into a consultative
angle a Seteinfo AE can open a conversation with: probable pain, value
hypothesis (how Genesys helps) and 3 discovery questions.

Context comes from `ContextAssembler`: the cached commercial context (CAG) plus
the knowledge-base chunks that match THIS account (RAG). Without the retrieved
half the model can only argue from its own priors, which is exactly how a brief
ends up promising a capability Seteinfo does not sell.

Best-effort: any LLM/parse/network failure degrades to a solid template so a
brief is always produced (offline-safe with the FakeLLM).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.entities.target_company import TargetCompany
from ..llm_json import extract_json_object, str_list
from ..ports.llm import LLMPort
from ..prompt_context import SALES_DOC_TYPES, ContextAssembler, PromptContext
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.consultive")

_SYSTEM = (
    "Eres un consultor de ventas B2B experto en Customer Experience, contact "
    "center, IA y automatización (vendes Genesys Cloud). Respondes SIEMPRE con "
    "JSON válido y nada más, en español, sin inventar hechos que no estén en la "
    "evidencia; las hipótesis se formulan como probabilidades, no certezas."
)


@dataclass
class ConsultiveHypothesis:
    pain: str
    value: str
    questions: list[str] = field(default_factory=list)
    # Knowledge-base documents that grounded this hypothesis, best match
    # first. Empty when nothing cleared the relevance floor — which is the
    # honest signal that the brief rests on the model's priors alone.
    sources: list[str] = field(default_factory=list)


class ConsultiveHypothesisAgent:
    def __init__(self, llm: LLMPort, context: ContextAssembler | None = None) -> None:
        self._llm = llm
        self._context = context

    def generate(self, company: TargetCompany) -> ConsultiveHypothesis:
        ctx = self._build_context(company)
        data = self._ask(company, ctx)
        if data is None:
            return self._fallback(company)
        pain = str(data.get("dolor") or "").strip()
        value = str(data.get("hipotesis_valor") or "").strip()
        questions = str_list(data.get("preguntas"), limit=3, max_len=200)
        if not pain or not value or len(questions) < 2:
            return self._fallback(company)
        return ConsultiveHypothesis(
            pain=pain[:600],
            value=value[:600],
            questions=questions[:3],
            sources=ctx.sources,
        )

    def _build_context(self, company: TargetCompany) -> PromptContext:
        if self._context is None:
            return PromptContext()
        # "dolor" / "caso de éxito" steer retrieval towards the pain-and-proof
        # material the brief actually needs, instead of whatever the account's
        # own industry words happen to be nearest to.
        return self._context.for_company(
            company,
            extra="dolor operativo caso de éxito propuesta de valor",
            doc_types=SALES_DOC_TYPES,
        )

    def _ask(self, company: TargetCompany, ctx: PromptContext) -> dict | None:
        try:
            raw = self._llm.complete(
                self._prompt(company, ctx), system=with_untrusted_notice(_SYSTEM), temperature=0.4, max_tokens=500
            )
        except Exception as exc:  # provider/network failure -> template
            logger.warning("consultive LLM failed for %s: %s", company.domain, exc)
            return None
        return extract_json_object(raw)

    def _prompt(self, c: TargetCompany, ctx: PromptContext) -> str:
        evidence = [f"- Empresa: {c.name} ({c.domain})"]
        if c.industry:
            evidence.append(f"- Industria: {c.industry}")
        if c.size or c.employee_count:
            evidence.append(f"- Tamaño: {c.employee_count or c.size} empleados")
        if c.research_summary:
            evidence.append(f"- Qué hace: {wrap_untrusted(c.research_summary[:500])}")
        if c.tech_verdict:
            evidence.append(f"- Tecnología CX detectada: {c.tech_verdict}")
        if c.technologies:
            evidence.append(f"- Stack CCaaS: {', '.join(c.technologies)}")
        roles = ", ".join(filter(None, (k.title for k in c.key_contacts)))[:240]
        if roles:
            evidence.append(f"- Cargos identificados: {roles}")

        # Stable blocks (CAG, then RAG) before the account's own evidence: the
        # prompt reads rules → proof → this case → task, and the unchanging
        # prefix is what provider-side caching can reuse across the weekly run.
        blocks = [*ctx.blocks(), "\n".join(["## EVIDENCIA DE LA CUENTA", *evidence])]
        grounding = (
            "Apóyate en el CONOCIMIENTO INTERNO para la hipótesis de valor y "
            "cita entre corchetes el número del fragmento que la respalda "
            "(p. ej. «…redujo el AHT [2]»). "
            if ctx.chunk_count
            else "No hay conocimiento interno recuperado para esta cuenta: "
            "mantén la hipótesis de valor genérica y no cites casos ni cifras. "
        )
        blocks.append(
            "## TAREA\n"
            "Genera una hipótesis consultiva para que un vendedor abra una "
            "conversación de valor (no un pitch). "
            + grounding
            + "Devuelve SOLO este JSON:\n"
            "{\n"
            '  "dolor": "dolor probable del negocio en CX/atención, ligado a su industria y señales (1-2 frases)",\n'
            '  "hipotesis_valor": "cómo Genesys Cloud podría ayudar concretamente (1-2 frases)",\n'
            '  "preguntas": ["3 preguntas de discovery abiertas, específicas para esta cuenta"]\n'
            "}"
        )
        return "\n\n".join(blocks)

    # --- offline / failure template -----------------------------------
    def _fallback(self, c: TargetCompany) -> ConsultiveHypothesis:
        techs = ", ".join(c.technologies) if c.technologies else None
        if c.tech_category == "competitor":
            pain = (
                f"{c.name} ya invierte en CX"
                + (f" con {techs}" if techs else "")
                + ", lo que suele traer costos por agente elevados, silos entre "
                "voz y canales digitales, y reporting fragmentado."
            )
            value = (
                "Genesys Cloud unificaría voz, WhatsApp y canales digitales en una "
                "sola plataforma con IA y analítica, reduciendo costos y tiempos de atención."
            )
        elif c.tech_category == "target":
            pain = (
                f"{c.name} ya usa Genesys; el reto típico es aprovechar todo su "
                "potencial (IA, automatización, omnicanalidad) y demostrar ROI."
            )
            value = (
                "Una optimización/expansión del uso de Genesys (bots, WEM, analítica) "
                "puede subir CSAT y bajar costos sin cambiar de plataforma."
            )
        else:
            pain = (
                f"Si {c.name} gestiona la atención con herramientas dispersas o manuales, "
                "es probable que tenga fricción omnicanal y poca trazabilidad del servicio."
            )
            value = (
                "Genesys Cloud centralizaría la atención (voz + digital) con automatización "
                "e IA, mejorando la experiencia y la visibilidad de métricas."
            )
        questions = [
            "¿Cómo gestionan hoy sus canales de atención (voz, WhatsApp, web, redes)?",
            "¿Qué métricas de servicio monitorean (CSAT, AHT, tasa de abandono)?",
            "¿Qué desafíos tienen con escalabilidad o con la integración de canales?",
        ]
        return ConsultiveHypothesis(pain=pain, value=value, questions=questions)
