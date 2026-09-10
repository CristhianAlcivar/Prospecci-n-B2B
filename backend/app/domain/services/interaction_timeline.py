"""Interaction timeline — the conversation seen as one lane per participant.

The chronological history answers "what was said". This answers "who did what,
and when": each participant (every agent that touched the lead, the human who
approves, the contact) gets its own lane over a shared time axis, the way a
Genesys interaction detail lays out customer / IVR / queue / agent. The waits
become visible — a draft suggested on Monday and approved on Thursday reads as
a three-day segment instead of two unrelated rows.

Every event is anchored to a timestamp some entity already recorded
(``lead.created_at``, ``enrichment.created_at``, ``score.created_at``,
``draft.created_at`` / ``approved_at`` / ``sent_at``, ``message.created_at``).
Nothing is estimated: a step that never ran leaves no lane, which is why an
empty timeline is information and not a bug.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from ..entities.conversation import Conversation, ConversationMessage
from ..entities.lead import Lead
from ..entities.message_draft import MessageDraft
from ..value_objects.enums import DraftStatus, MessageDirection


class ParticipantRole(str, Enum):
    """Why the participant is in the conversation (Genesys calls this purpose)."""

    AGENT = "agent"  # one of the pipeline's AI agents
    HUMAN = "human"  # the salesperson: imports, approves, rejects, sends
    CONTACT = "contact"  # the lead itself
    SYSTEM = "system"  # recorded by the platform, no identifiable actor


class EventKind(str, Enum):
    DISCOVERY = "discovery"
    IMPORT = "import"
    ENRICHMENT = "enrichment"
    SCORING = "scoring"
    DRAFT = "draft"
    APPROVAL = "approval"
    REJECTION = "rejection"
    SENT = "sent"
    MESSAGE_IN = "message_in"
    MESSAGE_OUT = "message_out"
    NOTE = "note"
    SUMMARY = "summary"


HUMAN_KEY = "human"
HUMAN_NAME = "Vendedor (humano)"
CONTACT_KEY = "contact"
SYSTEM_KEY = "system"
SYSTEM_NAME = "Sistema"
INTAKE_KEY = "intake"
INTAKE_NAME = "Alta del lead"
RESEARCH_AGENT = "ResearchAgent"
SCORING_AGENT = "LeadScoringAgent"
MEMORY_AGENT = "ConversationMemoryAgent"

# Long bodies are for the conversation view; a lane tooltip only needs the gist.
_DETAIL_CHARS = 220


@dataclass
class TimelineEvent:
    """One thing a participant did, at a real recorded instant."""

    at: datetime
    kind: EventKind
    label: str
    detail: str = ""
    # Set when the event occupies a span rather than an instant: a suggested
    # draft "lasts" until a human decides on it.
    ends_at: datetime | None = None
    channel: str | None = None
    status: str | None = None
    draft_id: str | None = None

    @property
    def duration_seconds(self) -> float | None:
        if self.ends_at is None:
            return None
        return max(0.0, (self.ends_at - self.at).total_seconds())


@dataclass
class TimelineParticipant:
    """A lane: everything one actor did, in order."""

    key: str
    name: str
    role: ParticipantRole
    events: list[TimelineEvent] = field(default_factory=list)

    @property
    def first_at(self) -> datetime | None:
        return min((e.at for e in self.events), default=None)

    @property
    def last_at(self) -> datetime | None:
        return max((e.ends_at or e.at for e in self.events), default=None)


@dataclass
class InteractionTimeline:
    participants: list[TimelineParticipant] = field(default_factory=list)

    @property
    def started_at(self) -> datetime | None:
        return min((p.first_at for p in self.participants if p.first_at), default=None)

    @property
    def ended_at(self) -> datetime | None:
        return max((p.last_at for p in self.participants if p.last_at), default=None)

    @property
    def event_count(self) -> int:
        return sum(len(p.events) for p in self.participants)

    @property
    def duration_seconds(self) -> float | None:
        if self.started_at is None or self.ended_at is None:
            return None
        return (self.ended_at - self.started_at).total_seconds()


def build_interaction_timeline(
    lead: Lead,
    drafts: list[MessageDraft] | None = None,
    conversation: Conversation | None = None,
) -> InteractionTimeline:
    """Assemble the per-participant lanes from what the entities already know."""
    lanes = _Lanes()
    drafts = drafts or []

    _add_origin(lanes, lead)
    _add_enrichment(lanes, lead)
    _add_score(lanes, lead)
    for draft in sorted(drafts, key=lambda d: _utc(d.created_at)):
        _add_draft(lanes, draft)
    if conversation is not None:
        covered = {d.id for d in drafts}
        for message in conversation.messages:
            _add_message(lanes, lead, message, covered)
        _add_summary(lanes, conversation)

    return InteractionTimeline(participants=lanes.ordered())


# --- per-source lanes -----------------------------------------------------
def _add_origin(lanes: "_Lanes", lead: Lead) -> None:
    """Where the lead came from.

    Only an engagement/post origin identifies an actor: that lead was extracted
    by the research agent. Everything else arrived through ``ImportLeads``,
    which three callers share (a human's upload, the qualification pipeline, the
    prospect search) and none of them records which — so the lane stays neutral
    instead of crediting an actor we cannot name.
    """
    relevance = ""
    if lead.relevant is not None:
        verdict = "relevante" if lead.relevant else "no relevante"
        reason = f" — {lead.relevance_reason}" if lead.relevance_reason else ""
        relevance = f"Clasificado como {verdict}{reason}."

    if lead.source_engagement_id or lead.source_post_id:
        lanes.add(
            RESEARCH_AGENT,
            RESEARCH_AGENT,
            ParticipantRole.AGENT,
            TimelineEvent(
                at=_utc(lead.created_at),
                kind=EventKind.DISCOVERY,
                label="Lead descubierto",
                detail=_join(_headline(lead), relevance),
            ),
        )
        return

    origin = f"Importado · etiquetas: {', '.join(lead.tags)}." if lead.tags else "Importado."
    lanes.add(
        INTAKE_KEY,
        INTAKE_NAME,
        ParticipantRole.SYSTEM,
        TimelineEvent(
            at=_utc(lead.created_at),
            kind=EventKind.IMPORT,
            label="Lead registrado",
            detail=_join(_headline(lead), origin, relevance),
        ),
    )


def _add_enrichment(lanes: "_Lanes", lead: Lead) -> None:
    e = lead.enrichment
    if e is None:
        return
    found = [
        label
        for label, value in (
            ("email", e.email),
            ("teléfono", e.phone),
            ("empresa", e.company),
            ("sector", e.industry),
            ("seniority", e.seniority),
            ("país", e.country),
        )
        if value
    ]
    detail = f"Resolvió: {', '.join(found)}." if found else "Sin campos nuevos."
    lanes.add(
        f"enrichment:{e.source}",
        f"Enriquecimiento · {e.source}",
        ParticipantRole.AGENT,
        TimelineEvent(
            at=_utc(e.created_at),
            kind=EventKind.ENRICHMENT,
            label="Datos enriquecidos",
            detail=f"{detail} Confianza {e.confidence:.0%} · completitud {e.completeness:.0%}.",
        ),
    )


def _add_score(lanes: "_Lanes", lead: Lead) -> None:
    s = lead.score
    if s is None:
        return
    lanes.add(
        SCORING_AGENT,
        SCORING_AGENT,
        ParticipantRole.AGENT,
        TimelineEvent(
            at=_utc(s.created_at),
            kind=EventKind.SCORING,
            label=f"Score {s.value} · {s.band.value}",
            detail=_join(s.rationale, f"Modelo {s.model}."),
        ),
    )


def _add_draft(lanes: "_Lanes", draft: MessageDraft) -> None:
    """The agent suggests; the human decides. Both sides get their event.

    The suggestion is a span that closes when the human acted, so the lane
    shows how long the message sat waiting for approval.
    """
    decided_at = _decision_time(draft)
    lanes.add(
        draft.created_by,
        draft.created_by,
        ParticipantRole.AGENT,
        TimelineEvent(
            at=_utc(draft.created_at),
            kind=EventKind.DRAFT,
            label=f"Borrador sugerido · {draft.channel.value}",
            detail=_join(_clip(draft.content), draft.rationale),
            ends_at=decided_at,
            channel=draft.channel.value,
            status=draft.status.value,
            draft_id=draft.id,
        ),
    )

    if draft.approved_at is not None:
        lanes.add(
            HUMAN_KEY,
            HUMAN_NAME,
            ParticipantRole.HUMAN,
            TimelineEvent(
                at=_utc(draft.approved_at),
                kind=EventKind.APPROVAL,
                label="Borrador aprobado",
                detail=f"Aprobó el mensaje de {draft.channel.value} sugerido por {draft.created_by}.",
                channel=draft.channel.value,
                draft_id=draft.id,
            ),
        )
    elif draft.status == DraftStatus.REJECTED:
        lanes.add(
            HUMAN_KEY,
            HUMAN_NAME,
            ParticipantRole.HUMAN,
            TimelineEvent(
                at=_utc(draft.updated_at),
                kind=EventKind.REJECTION,
                label="Borrador rechazado",
                detail=f"Descartó el mensaje de {draft.channel.value} sugerido por {draft.created_by}.",
                channel=draft.channel.value,
                draft_id=draft.id,
            ),
        )

    if draft.sent_at is not None:
        lanes.add(
            HUMAN_KEY,
            HUMAN_NAME,
            ParticipantRole.HUMAN,
            TimelineEvent(
                at=_utc(draft.sent_at),
                kind=EventKind.SENT,
                label=f"Mensaje enviado · {draft.channel.value}",
                detail=_clip(draft.content),
                channel=draft.channel.value,
                draft_id=draft.id,
            ),
        )


def _add_message(
    lanes: "_Lanes",
    lead: Lead,
    message: ConversationMessage,
    covered_draft_ids: set[str],
) -> None:
    """Conversation entries, minus the ones a draft event already carries.

    ``GenerateOutreachDraft`` records the suggestion twice — as a draft and as
    an outbound message with the same ``draft_id`` — so without this the agent
    lane would show every suggestion doubled.
    """
    if message.draft_id and message.draft_id in covered_draft_ids:
        return

    if message.direction == MessageDirection.INBOUND:
        lanes.add(
            CONTACT_KEY,
            lead.full_name or "Contacto",
            ParticipantRole.CONTACT,
            TimelineEvent(
                at=_utc(message.created_at),
                kind=EventKind.MESSAGE_IN,
                label="Respuesta del contacto",
                detail=_clip(message.content),
                draft_id=message.draft_id,
            ),
        )
        return

    internal = message.direction == MessageDirection.INTERNAL
    key, name, role = _actor(message.author)
    lanes.add(
        key,
        name,
        role,
        TimelineEvent(
            at=_utc(message.created_at),
            kind=EventKind.NOTE if internal else EventKind.MESSAGE_OUT,
            label="Nota interna" if internal else "Mensaje enviado",
            detail=_clip(message.content),
            draft_id=message.draft_id,
        ),
    )


def _add_summary(lanes: "_Lanes", conversation: Conversation) -> None:
    summary = (conversation.summary or "").strip()
    if not summary:
        return
    lanes.add(
        MEMORY_AGENT,
        MEMORY_AGENT,
        ParticipantRole.AGENT,
        TimelineEvent(
            at=_utc(conversation.updated_at),
            kind=EventKind.SUMMARY,
            label="Memoria de la conversación",
            detail=_clip(summary),
        ),
    )


# --- helpers --------------------------------------------------------------
class _Lanes:
    """Accumulates events per participant key, one lane each."""

    def __init__(self) -> None:
        self._by_key: dict[str, TimelineParticipant] = {}

    def add(self, key: str, name: str, role: ParticipantRole, event: TimelineEvent) -> None:
        lane = self._by_key.get(key)
        if lane is None:
            lane = TimelineParticipant(key=key, name=name, role=role)
            self._by_key[key] = lane
        lane.events.append(event)

    def ordered(self) -> list[TimelineParticipant]:
        lanes = list(self._by_key.values())
        for lane in lanes:
            lane.events.sort(key=lambda e: e.at)
        # Participants appear in the order they joined, like a Genesys interaction.
        lanes.sort(key=lambda p: (p.first_at is None, p.first_at or _EPOCH, p.name))
        return lanes


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _utc(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; the lanes must be comparable."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _decision_time(draft: MessageDraft) -> datetime | None:
    """When the human closed the suggestion — approval, rejection or send."""
    if draft.approved_at is not None:
        return _utc(draft.approved_at)
    if draft.status == DraftStatus.REJECTED:
        return _utc(draft.updated_at)
    return None


def _actor(author: str) -> tuple[str, str, ParticipantRole]:
    """Map a message author to a lane. Agents name themselves ``…Agent``."""
    name = (author or "").strip()
    if not name or name.lower() in {"system", "sistema"}:
        return SYSTEM_KEY, SYSTEM_NAME, ParticipantRole.SYSTEM
    if name.endswith("Agent"):
        return name, name, ParticipantRole.AGENT
    if name.lower() in {"human", "user", "vendedor", "sales"}:
        return HUMAN_KEY, HUMAN_NAME, ParticipantRole.HUMAN
    return name, name, ParticipantRole.SYSTEM


def _headline(lead: Lead) -> str:
    return " · ".join(p for p in (lead.headline, lead.company) if p)


def _join(*parts: str) -> str:
    return " ".join(p.strip() for p in parts if p and p.strip())


def _clip(text: str) -> str:
    body = (text or "").strip()
    return body if len(body) <= _DETAIL_CHARS else f"{body[:_DETAIL_CHARS].rstrip()}…"
