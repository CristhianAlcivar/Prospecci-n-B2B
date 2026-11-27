"""Domain enumerations. Framework-free, shared across the model."""
from __future__ import annotations

from enum import Enum


class LeadStatus(str, Enum):
    NEW = "new"
    QUALIFIED = "qualified"
    DISQUALIFIED = "disqualified"
    CONTACTED = "contacted"
    REPLIED = "replied"
    WON = "won"
    LOST = "lost"


class PipelineStage(str, Enum):
    DISCOVERY = "discovery"
    QUALIFICATION = "qualification"
    OUTREACH = "outreach"
    CONVERSATION = "conversation"
    OPPORTUNITY = "opportunity"
    CLOSED = "closed"


class Sentiment(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class ScoreBand(str, Enum):
    COLD = "cold"
    WARM = "warm"
    HOT = "hot"


class AgentRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class EngagementType(str, Enum):
    LIKE = "like"
    COMMENT = "comment"
    REPOST = "repost"
    REACTION = "reaction"


class DraftChannel(str, Enum):
    LINKEDIN = "linkedin"
    EMAIL = "email"
    WHATSAPP = "whatsapp"


class DraftStatus(str, Enum):
    SUGGESTED = "suggested"
    APPROVED = "approved"
    REJECTED = "rejected"
    SENT = "sent"


class MessageDirection(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"
    INTERNAL = "internal"


class KnowledgeType(str, Enum):
    PLAYBOOK = "playbook"
    COMPANY = "company"
    OFFER = "offer"
    CONVERSATION = "conversation"
    PROFILE = "profile"
    LEAD = "lead"
    OTHER = "other"


# --- Commercial process (account stages, follow-up, projects) -----------
# The VALUES are stable API keys shared with the frontend, which owns the
# human labels. Order matters: it is the funnel order the board renders.
class SalesStage(str, Enum):
    DESCUBRIMIENTO = "descubrimiento"
    CALIFICACION = "calificacion"
    CONTACTO = "contacto"
    REUNION = "reunion"
    PROPUESTA = "propuesta"
    NEGOCIACION = "negociacion"
    GANADA = "ganada"
    PERDIDA = "perdida"


class ActivityType(str, Enum):
    LLAMADA = "llamada"
    EMAIL = "email"
    REUNION = "reunion"
    WHATSAPP = "whatsapp"
    LINKEDIN = "linkedin"
    NOTA = "nota"
    PROPUESTA = "propuesta"
    CAMBIO_ETAPA = "cambio_etapa"  # system-generated only


class ActivityOutcome(str, Enum):
    POSITIVO = "positivo"
    NEUTRAL = "neutral"
    NEGATIVO = "negativo"
    SIN_RESPUESTA = "sin_respuesta"


class TaskStatus(str, Enum):
    PENDIENTE = "pendiente"
    HECHA = "hecha"


class ProjectStatus(str, Enum):
    OPORTUNIDAD = "oportunidad"
    PROPUESTA = "propuesta"
    NEGOCIACION = "negociacion"
    GANADO = "ganado"
    EN_EJECUCION = "en_ejecucion"
    ENTREGADO = "entregado"
    PERDIDO = "perdido"
