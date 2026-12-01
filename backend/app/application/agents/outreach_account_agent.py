"""ConsultiveOutreachAgent — turns a company's brief (pain/value/questions)
into a ready-to-send first contact: a consultative email, a short LinkedIn
message and a call-opening script, personalized by industry (selling Genesys).

Best-effort: any LLM/parse failure degrades to a solid template so the AE
always gets something to copy (offline-safe with the FakeLLM).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ...domain.entities.target_company import TargetCompany
from ..llm_json import extract_json_object
from ..ports.llm import LLMPort
from ..prompt_context import SALES_DOC_TYPES, ContextAssembler, PromptContext
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.outreach_account")

_SYSTEM = (
    "Eres un SDR/consultor de ventas B2B experto en Customer Experience, "
    "contact center, IA y automatización (vendes Genesys Cloud). Escribes en "
    "español, breve, humano y honesto, sin spam ni promesas falsas, con UNA "
    "llamada a la acción suave. Respondes SIEMPRE con JSON válido y nada más."
)


@dataclass(frozen=True)
class OutreachRecipient:
    """A quién va dirigido el mensaje y con qué ángulo (rol en el comité)."""

    name: str
    title: str | None
    role_label: str
    angle: str


@dataclass
class AccountOutreach:
    email_subject: str
    email_body: str
    linkedin: str
    call_script: str
    # Texto que el redactor tuvo a la vista (evidencia + material interno):
    # el validador comprueba contra él que no se citen cifras inventadas.
    evidence: str = field(default="", repr=False)
    from_template: bool = False

    def as_dict(self) -> dict:
        return {
            "email_subject": self.email_subject,
            "email_body": self.email_body,
            "linkedin": self.linkedin,
            "call_script": self.call_script,
        }


class ConsultiveOutreachAgent:
    def __init__(self, llm: LLMPort, context: ContextAssembler | None = None) -> None:
        self._llm = llm
        self._context = context

    @property
    def model_name(self) -> str:
        """El modelo que contestó (en una cadena con respaldo, el que respondió)."""
        return getattr(self._llm, "last_used", None) or self._llm.name

    def generate(
        self,
        company: TargetCompany,
        recipient: OutreachRecipient | None = None,
        feedback: list[str] | None = None,
    ) -> AccountOutreach:
        prompt, evidence = self._prompt(company, recipient, feedback)
        data = self._ask(company, prompt)
        if data is None:
            return self._fallback(company, recipient, evidence)
        out = AccountOutreach(
            email_subject=str(data.get("email_asunto") or "").strip()[:160],
            email_body=str(data.get("email_cuerpo") or "").strip()[:1500],
            linkedin=str(data.get("linkedin") or "").strip()[:700],
            call_script=str(data.get("guion_llamada") or "").strip()[:1500],
            evidence=evidence,
        )
        if not out.email_body or not out.linkedin or not out.call_script:
            return self._fallback(company, recipient, evidence)
        return out

    def _ask(self, company: TargetCompany, prompt: str) -> dict | None:
        try:
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.6, max_tokens=700
            )
        except Exception as exc:  # provider/network failure -> template
            logger.warning("outreach LLM failed for %s: %s", company.domain, exc)
            return None
        return extract_json_object(raw)

    def _prompt(
        self,
        c: TargetCompany,
        recipient: OutreachRecipient | None = None,
        feedback: list[str] | None = None,
    ) -> tuple[str, str]:
        ev = [f"- Empresa: {c.name} ({c.domain})"]
        if c.industry:
            ev.append(f"- Industria: {c.industry}")
        if c.employee_count or c.size:
            ev.append(f"- Tamaño: {c.employee_count or c.size} empleados")
        if c.research_summary:
            ev.append(f"- Qué hace: {wrap_untrusted(c.research_summary[:300])}")
        if c.tech_verdict:
            ev.append(f"- Tecnología CX: {c.tech_verdict}")
        if c.pain_hypothesis:
            ev.append(f"- Dolor probable: {wrap_untrusted(c.pain_hypothesis)}")
        if c.value_hypothesis:
            ev.append(f"- Hipótesis de valor: {wrap_untrusted(c.value_hypothesis)}")
        if c.discovery_questions:
            ev.append("- Preguntas de discovery: " + " / ".join(c.discovery_questions[:3]))
        if recipient is None:
            # A named decision-maker makes the messages feel personal.
            dm = next((k for k in c.key_contacts if k.title), None)
            if dm:
                ev.append(f"- Contacto sugerido: {dm.name} ({dm.title})")

        ctx = self._build_context(c)
        # Stable first (CAG, then RAG), the account's own evidence last —
        # same ordering as the brief agent, see prompt_context.py.
        blocks = [*ctx.blocks(), "\n".join(["## EVIDENCIA DE LA CUENTA", *ev])]
        if recipient is not None:
            blocks.append(
                "## DESTINATARIO\n"
                f"- Nombre: {recipient.name}\n"
                f"- Cargo: {recipient.title or 'no conocido'}\n"
                f"- Rol en la compra: {recipient.role_label}\n"
                f"- Qué le importa: {recipient.angle}\n"
                "Escríbele a ESTA persona: salúdala por su nombre y enfoca el dolor y "
                "el valor desde lo que le importa a su rol."
            )
        if feedback:
            blocks.append(
                "## CORRECCIONES DEL REVISOR (versión anterior)\n"
                + "\n".join(f"- {f}" for f in feedback[:8])
                + "\nCorrige TODAS en esta versión."
            )
        blocks.append(
            "## TAREA\n"
            "Redacta el PRIMER CONTACTO para esta cuenta, personalizado por su "
            "industria, su dolor probable"
            + (" y el rol del destinatario" if recipient is not None else "")
            + ". Tono consultivo (despierta curiosidad, "
            "no vendas la herramienta de entrada). "
            + (
                "Toma el ángulo y las pruebas del CONOCIMIENTO INTERNO; no cites "
                "cifras ni casos que no estén ahí. "
                if ctx.chunk_count
                else "No cites cifras, casos de éxito ni nombres de clientes: no "
                "hay material interno que los respalde. "
            )
            + "Devuelve SOLO este JSON:\n"
            "{\n"
            '  "email_asunto": "asunto corto y relevante (máx 8 palabras)",\n'
            '  "email_cuerpo": "email de máx 110 palabras: gancho por industria, dolor probable, '
            "una frase de valor, y una CTA suave (charla breve). Sin firma.\",\n"
            '  "linkedin": "mensaje de conexión de máx 55 palabras y menos de 280 caracteres, cercano y específico",\n'
            '  "guion_llamada": "guion de apertura de llamada: 1 frase de apertura, las 3 preguntas '
            "de discovery en viñetas, y 1 frase de encuadre de valor\"\n"
            "}"
        )
        evidence = "\n\n".join([*ctx.blocks(), "\n".join(ev)])
        return "\n\n".join(blocks), evidence

    def _build_context(self, company: TargetCompany) -> PromptContext:
        if self._context is None:
            return PromptContext()
        # Retrieval steered at messaging material (how we open, what objections
        # come back) rather than the product facts the brief already carries.
        return self._context.for_company(
            company,
            extra="mensaje de primer contacto objeciones frecuentes gancho por industria",
            doc_types=SALES_DOC_TYPES,
        )

    # --- offline / failure template -----------------------------------
    def _fallback(
        self,
        c: TargetCompany,
        recipient: OutreachRecipient | None = None,
        evidence: str = "",
    ) -> AccountOutreach:
        sector = (c.industry or "su sector").split(",")[0].strip().lower()
        dm = recipient or next((k for k in c.key_contacts if k.name), None)
        saludo = f"Hola {dm.name.split()[0]}," if dm else "Hola,"
        pain = c.pain_hypothesis or (
            f"En {sector}, mantener una atención ágil y omnicanal suele ser un reto "
            "cuando los canales (voz, WhatsApp, web) están separados."
        )
        value = c.value_hypothesis or (
            "Genesys Cloud unifica esos canales con IA y analítica, bajando costos y "
            "tiempos de atención."
        )
        questions = c.discovery_questions or [
            "¿Cómo gestionan hoy sus canales de atención (voz, WhatsApp, web)?",
            "¿Qué métricas de servicio monitorean (CSAT, AHT, abandono)?",
            "¿Qué retos tienen con escalabilidad o integración de canales?",
        ]
        email_body = (
            f"{saludo} estuve viendo a {c.name} y me llamó la atención su operación en "
            f"{sector}. {pain} Trabajamos justamente eso: {value} "
            "¿Tendrías 15 minutos esta semana para contrastar si aplica a su caso? "
            "Si no es el momento, sin problema."
        )
        linkedin = (
            f"{saludo} sigo a {c.name} y su trabajo en {sector}. Ayudamos a equipos de "
            "atención a unificar voz y canales digitales con Genesys Cloud. "
            "¿Te parece si conectamos y comparto una idea concreta para su operación?"
        )
        call_script = (
            f"Apertura: «{saludo} te llamo de SETEINFO; trabajamos experiencia de cliente "
            f"con Genesys y vi que {c.name} tiene una operación de atención relevante.»\n"
            "Preguntas de discovery:\n"
            + "\n".join(f"  • {q}" for q in questions[:3])
            + f"\nEncuadre de valor: «Según lo que me cuentes, {value}»"
        )
        return AccountOutreach(
            email_subject=f"Idea para la atención al cliente de {c.name}"[:160],
            email_body=email_body,
            linkedin=linkedin,
            call_script=call_script,
            evidence=evidence,
            from_template=True,
        )
