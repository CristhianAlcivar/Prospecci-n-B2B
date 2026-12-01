"""Commercial-process catalogues and rules (account stages, follow-up tasks,
projects). Pure functions over plain values: no I/O, easy to unit-test.

The catalogue KEYS are the API contract with the frontend; the labels here are
only used to write human-readable activity summaries ("Descubrimiento →
Contacto") — the UI renders its own.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from ..value_objects.enums import (
    ActivityOutcome,
    ActivityType,
    ProjectStatus,
    SalesStage,
    TaskStatus,
)

# Funnel order (the board renders the columns in this order).
STAGES: tuple[str, ...] = tuple(s.value for s in SalesStage)
OPEN_STAGES: tuple[str, ...] = STAGES[:6]
CLOSED_STAGES: tuple[str, ...] = (SalesStage.GANADA.value, SalesStage.PERDIDA.value)
# Stages a seller has not worked yet: reaching out moves them to "contacto".
PRE_CONTACT_STAGES: tuple[str, ...] = (
    SalesStage.DESCUBRIMIENTO.value,
    SalesStage.CALIFICACION.value,
)

STAGE_LABELS: dict[str, str] = {
    "descubrimiento": "Descubrimiento",
    "calificacion": "Calificación",
    "contacto": "Contacto",
    "reunion": "Reunión",
    "propuesta": "Propuesta",
    "negociacion": "Negociación",
    "ganada": "Ganada",
    "perdida": "Perdida",
}

ACTIVITY_TYPES: tuple[str, ...] = tuple(t.value for t in ActivityType)
# What a client may log: ``cambio_etapa`` is written by the system only.
USER_ACTIVITY_TYPES: tuple[str, ...] = tuple(
    t for t in ACTIVITY_TYPES if t != ActivityType.CAMBIO_ETAPA.value
)
# Touches that count as "reaching out" (used to suggest the "contacto" stage).
OUTREACH_ACTIVITY_TYPES: tuple[str, ...] = (
    "llamada",
    "email",
    "reunion",
    "whatsapp",
    "linkedin",
    "propuesta",
)
ACTIVITY_LABELS: dict[str, str] = {
    "llamada": "Llamada",
    "email": "Email",
    "reunion": "Reunión",
    "whatsapp": "WhatsApp",
    "linkedin": "LinkedIn",
    "nota": "Nota",
    "propuesta": "Propuesta",
    "cambio_etapa": "Cambio de etapa",
}

OUTCOMES: tuple[str, ...] = tuple(o.value for o in ActivityOutcome)
TASK_STATUSES: tuple[str, ...] = tuple(s.value for s in TaskStatus)

PROJECT_STATUSES: tuple[str, ...] = tuple(s.value for s in ProjectStatus)
# Count for "monto en pipeline".
OPEN_PROJECT_STATUSES: tuple[str, ...] = ("oportunidad", "propuesta", "negociacion")
# Count for "monto ganado".
WON_PROJECT_STATUSES: tuple[str, ...] = ("ganado", "en_ejecucion", "entregado")
# Reaching one of these stamps ``closed_at``.
CLOSING_PROJECT_STATUSES: tuple[str, ...] = ("ganado", "perdido", "entregado")

# Default win probability (%) of an open project, by status. A project may
# override it (``SalesProject.probability``); won ones count 100, lost 0.
DEFAULT_PROJECT_PROBABILITY: dict[str, int] = {
    "oportunidad": 10,
    "propuesta": 40,
    "negociacion": 70,
}


def win_probability(status: str, override: int | None = None) -> int:
    """Effective win probability (0-100) used to weight the forecast."""
    if status in WON_PROJECT_STATUSES:
        return 100
    if status not in OPEN_PROJECT_STATUSES:
        return 0
    if override is not None:
        return max(0, min(100, int(override)))
    return DEFAULT_PROJECT_PROBABILITY.get(status, 0)

# The sellers work in Ecuador (UTC-5, no DST). "Hoy" / "esta semana" and the
# default hour of a relative due date are computed on this clock — a fixed
# offset on purpose: no tzdata dependency in slim containers.
BUSINESS_TZ = timezone(timedelta(hours=-5), "America/Guayaquil")
DEFAULT_DUE_HOUR = 10  # 10:00 local = 15:00 UTC


def derive_stage(*, contacted_at: datetime | None, status: str | None) -> str:
    """Stage of an account that was never explicitly moved (NULL column):
    contacted → contacto; qualified by the pipeline → calificacion; else
    descubrimiento."""
    if contacted_at is not None:
        return SalesStage.CONTACTO.value
    if status == "qualified":
        return SalesStage.CALIFICACION.value
    return SalesStage.DESCUBRIMIENTO.value


def stage_index(stage: str) -> int:
    return STAGES.index(stage)


def reaches_contact(stage: str) -> bool:
    """True for "contacto" or any later stage (closed ones included): being
    there implies the account WAS contacted."""
    return stage_index(stage) >= stage_index(SalesStage.CONTACTO.value)


def stage_label(stage: str) -> str:
    return STAGE_LABELS.get(stage, stage)


def activity_label(activity_type: str) -> str:
    return ACTIVITY_LABELS.get(activity_type, activity_type)


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; everything stored here is UTC."""
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def business_today(now: datetime) -> date:
    return as_utc(now).astimezone(BUSINESS_TZ).date()


def business_day_start(day: date) -> datetime:
    """00:00 local of ``day``, as a UTC instant."""
    local = datetime(day.year, day.month, day.day, tzinfo=BUSINESS_TZ)
    return local.astimezone(timezone.utc)


def default_due(day: date) -> datetime:
    """The instant a relative due date ("el viernes") lands on."""
    local = datetime(day.year, day.month, day.day, DEFAULT_DUE_HOUR, tzinfo=BUSINESS_TZ)
    return local.astimezone(timezone.utc)


def is_overdue(*, status: str, due_at: datetime | None, now: datetime) -> bool:
    return status == TaskStatus.PENDIENTE.value and due_at is not None and as_utc(
        due_at
    ) < as_utc(now)
