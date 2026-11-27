"""Quick note in natural language → a DRAFT activity the seller confirms.

"Llamé a Ana, le interesó, quiere propuesta el viernes" becomes
``{type: llamada, outcome: positivo, contact_name: Ana, suggested_stage:
propuesta, next_step: {Enviar propuesta, viernes 10:00}}``. Nothing is
persisted here.

The LLM reads the note when a real provider is configured; whatever it
returns is re-validated against the catalogues (an off-catalogue value is
dropped, never trusted). If the LLM fails, answers without JSON or is the
simulated one, the deterministic keyword heuristic answers instead — the
endpoint never fails because of the LLM.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from ...domain.clock import utcnow
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.sales_note import NoteDraft, forward_only, interpret_note
from ...domain.services.sales_process import (
    BUSINESS_TZ,
    OUTCOMES,
    USER_ACTIVITY_TYPES,
    business_today,
)
from ..errors import ValidationError
from ..llm_json import extract_json_object
from ..ports.llm import LLMPort
from .sales_stage import require_company

logger = logging.getLogger("prospeccion.sales")

_MAX_TEXT = 2000

_SYSTEM = (
    "Eres el asistente de un vendedor B2B. Conviertes su nota rápida en un "
    "registro de actividad estructurado. Respondes SOLO con un objeto JSON."
)

_PROMPT = """Nota del vendedor sobre la cuenta "{company}" (etapa actual: {stage}):
\"\"\"{text}\"\"\"

Hoy es {today} ({weekday}); zona horaria de Ecuador (UTC-5).

Devuelve SOLO este JSON:
{{
  "type": "llamada|email|reunion|whatsapp|linkedin|nota|propuesta",
  "summary": "resumen breve y claro en español de lo que pasó",
  "outcome": "positivo|neutral|negativo|sin_respuesta" o null,
  "contact_name": "nombre de la persona con quien habló" o null,
  "suggested_stage": "descubrimiento|calificacion|contacto|reunion|propuesta|negociacion|ganada|perdida" o null,
  "next_step": {{"title": "acción concreta", "due_at": "AAAA-MM-DDTHH:MM:SS-05:00" o null}} o null
}}
Reglas: no inventes datos que la nota no diga; si la nota no menciona un
próximo paso usa null; suggested_stage solo si la nota indica avanzar."""

_WEEKDAY_NAMES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


@dataclass
class NoteInterpretation:
    type: str
    summary: str
    outcome: str | None
    contact_name: str | None
    suggested_stage: str | None
    next_step_title: str | None
    next_step_due: datetime | None
    source: str  # llm | heuristic


class InterpretSalesNote:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        llm: LLMPort,
        *,
        llm_is_simulated: bool = False,
    ) -> None:
        self._companies = companies
        self._llm = llm
        # The simulated LLM never answers JSON: skip the round-trip.
        self._simulated = llm_is_simulated

    def execute(
        self, workspace_id: str, company_id: str, text: str, *, now: datetime | None = None
    ) -> NoteInterpretation:
        company = require_company(self._companies, workspace_id, company_id)
        note = " ".join((text or "").split())
        if not note:
            raise ValidationError("Escribe la nota a interpretar.")
        if len(note) > _MAX_TEXT:
            raise ValidationError(f"La nota admite como máximo {_MAX_TEXT} caracteres.")
        now = now or utcnow()
        heuristic = interpret_note(note, now=now, current_stage=company.stage)
        data = None if self._simulated else self._ask_llm(note, company.name, company.stage, now)
        if not data:
            return _from_draft(heuristic, source="heuristic")
        return _merge(data, heuristic, current_stage=company.stage)

    def _ask_llm(self, text: str, company: str, stage: str, now: datetime) -> dict | None:
        today = business_today(now)
        try:
            raw = self._llm.complete(
                _PROMPT.format(
                    company=company,
                    stage=stage,
                    text=text,
                    today=today.isoformat(),
                    weekday=_WEEKDAY_NAMES[today.weekday()],
                ),
                system=_SYSTEM,
                temperature=0.1,
                max_tokens=400,
            )
        except Exception as exc:  # provider/network failure -> heuristic
            logger.warning("sales note LLM failed: %s", exc)
            return None
        return extract_json_object(raw)


def _from_draft(draft: NoteDraft, *, source: str) -> NoteInterpretation:
    return NoteInterpretation(
        type=draft.type,
        summary=draft.summary,
        outcome=draft.outcome,
        contact_name=draft.contact_name,
        suggested_stage=draft.suggested_stage,
        next_step_title=draft.next_step_title,
        next_step_due=draft.next_step_due,
        source=source,
    )


def _text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    clean = " ".join(value.split())[:limit]
    return clean or None


def _parse_due(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=BUSINESS_TZ)  # the prompt speaks Ecuador time
    return parsed.astimezone(timezone.utc)


def _merge(data: dict, heuristic: NoteDraft, *, current_stage: str) -> NoteInterpretation:
    """Trust the LLM field by field, but only within the catalogues. The type
    and summary are mandatory, so they fall back to the heuristic."""
    kind = str(data.get("type") or "").strip().lower()
    if kind not in USER_ACTIVITY_TYPES:
        kind = heuristic.type
    outcome = str(data.get("outcome") or "").strip().lower() or None
    if outcome not in OUTCOMES:
        outcome = None
    stage = str(data.get("suggested_stage") or "").strip().lower() or None
    title = due = None
    step = data.get("next_step")
    if isinstance(step, dict):
        title = _text(step.get("title"), 300)
        due = _parse_due(step.get("due_at")) if title else None
    return NoteInterpretation(
        type=kind,
        summary=_text(data.get("summary"), 2000) or heuristic.summary,
        outcome=outcome,
        contact_name=_text(data.get("contact_name"), 200),
        suggested_stage=forward_only(stage, current_stage),
        next_step_title=title,
        next_step_due=due,
        source="llm",
    )
