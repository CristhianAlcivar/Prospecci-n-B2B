"""OutreachAgent — drafts a SUGGESTED outreach message (never sends).

Combines CAG (static brand/ICP/constraints) with RAG (retrieved playbook
snippets) and the lead context, then asks the LLM for a short message.
The result is always a draft pending human approval.

The CAG+RAG half is delegated to `ContextAssembler` — this agent used to hold
the only hand-rolled copy of that combination, and the rest of the system
diverged from it.
"""
from __future__ import annotations

from ...domain.entities.lead import Lead
from ...domain.entities.message_draft import MessageDraft
from ...domain.value_objects.enums import DraftChannel
from ..ports.llm import LLMPort
from ..prompt_context import SALES_DOC_TYPES, ContextAssembler, PromptContext
from ..untrusted import with_untrusted_notice, wrap_untrusted

_SYSTEM = (
    "Eres un asistente de ventas B2B. Redactas mensajes de prospección "
    "breves, personalizados y honestos. Nunca haces spam ni promesas falsas. "
    "Respetas estrictamente el contexto comercial y sus restricciones. "
    "El mensaje será revisado por un humano antes de enviarse."
)


class OutreachAgent:
    def __init__(self, llm: LLMPort, context: ContextAssembler | None = None) -> None:
        self._llm = llm
        self._context = context

    def generate(
        self,
        lead: Lead,
        channel: DraftChannel = DraftChannel.LINKEDIN,
        instructions: str | None = None,
    ) -> MessageDraft:
        ctx = self._build_context(lead)
        icp = ctx.commercial.icp if ctx.commercial else ""

        sentiment = lead.sentiment.value if lead.sentiment else "desconocido"
        lead_block = f"""## DATOS DEL LEAD
- nombre: {lead.full_name}
- titular: {wrap_untrusted(lead.headline) or "n/d"}
- empresa: {lead.company or "n/d"}
- tema: {icp or "n/d"}
- sentimiento: {sentiment}
- canal: {channel.value}"""
        task = f"""## INSTRUCCIONES
{instructions or "Redacta un primer mensaje de contacto."}
REDACTA UN MENSAJE de prospección de máximo 90 palabras, en {ctx.language()},
con un gancho personalizado basado en el titular del lead y una llamada a la
acción suave. No incluyas asunto ni firma."""
        prompt = "\n\n".join([*ctx.blocks(), lead_block, task])

        content = self._llm.complete(prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.5, max_tokens=300).strip()

        band = lead.score_band.value if lead.score_band else "n/d"
        rationale = (
            f"Generado por {self._llm.name} | score={lead.score_value or 0} ({band}) | "
            f"sentimiento={sentiment} | fragmentos_rag={ctx.chunk_count}"
        )
        return MessageDraft(
            lead_id=lead.id,
            workspace_id=lead.workspace_id,
            channel=channel,
            content=content,
            rationale=rationale,
            created_by="OutreachAgent",
        )

    def _build_context(self, lead: Lead) -> PromptContext:
        if self._context is None:
            return PromptContext()
        commercial = self._context.commercial()
        # The ICP joins the query so a lead with a thin headline still pulls
        # the playbook written for the segment we actually sell to.
        query = " ".join(
            filter(None, [lead.headline, lead.company, commercial.icp if commercial else ""])
        )
        return self._context.build(
            lead.workspace_id, query, doc_types=SALES_DOC_TYPES, top_k=3
        )
