from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..services.sales_process import stage_label
from ..value_objects.enums import ActivityType
from ..value_objects.identifiers import new_id


@dataclass
class SalesActivity:
    """Something that happened with an account: a call, an email, a meeting,
    a note… or a stage change (``cambio_etapa``, written by the system).

    ``occurred_at`` is when it happened (the seller may log it later);
    ``created_at`` is when it was recorded.
    """

    workspace_id: str
    company_id: str
    type: str
    summary: str
    project_id: str | None = None
    outcome: str | None = None  # positivo | neutral | negativo | sin_respuesta
    contact_name: str | None = None
    occurred_at: datetime = field(default_factory=utcnow)
    created_by: str = ""
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)

    @classmethod
    def stage_change(
        cls,
        *,
        workspace_id: str,
        company_id: str,
        previous: str,
        new: str,
        note: str = "",
        lost_reason: str = "",
        created_by: str = "",
        when: datetime | None = None,
    ) -> "SalesActivity":
        """The automatic trail of a stage move: "Descubrimiento → Contacto"."""
        parts = [f"{stage_label(previous)} → {stage_label(new)}"]
        if lost_reason:
            parts.append(f"Motivo: {lost_reason}")
        if note:
            parts.append(note)
        moment = when or utcnow()
        return cls(
            workspace_id=workspace_id,
            company_id=company_id,
            type=ActivityType.CAMBIO_ETAPA.value,
            summary=" · ".join(parts)[:2000],
            occurred_at=moment,
            created_by=created_by,
            created_at=moment,
        )
