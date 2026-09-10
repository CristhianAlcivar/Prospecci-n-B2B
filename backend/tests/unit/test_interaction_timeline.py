"""Unit tests for the per-participant interaction timeline (no DB, no I/O).

Cada carril debe salir de una marca de tiempo real: si un paso no corrió, el
participante no aparece. Y la espera entre "el agente sugiere" y "el humano
aprueba" tiene que quedar como un segmento medible.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.domain.entities.conversation import Conversation
from app.domain.entities.lead import Lead
from app.domain.entities.lead_enrichment import LeadEnrichment
from app.domain.entities.lead_score import LeadScore
from app.domain.entities.message_draft import MessageDraft
from app.domain.services.interaction_timeline import (
    CONTACT_KEY,
    HUMAN_KEY,
    INTAKE_KEY,
    EventKind,
    ParticipantRole,
    build_interaction_timeline,
)
from app.domain.value_objects.enums import (
    DraftChannel,
    DraftStatus,
    MessageDirection,
)

T0 = datetime(2026, 7, 20, 12, 0, tzinfo=timezone.utc)


def _lead(**kw) -> Lead:
    defaults = dict(
        workspace_id="ws-1",
        full_name="Ana Muñoz",
        dedup_key="ana-munoz",
        headline="Gerente de Servicio al Cliente",
        company="Banco Austro",
        source_engagement_id="eng-1",
        created_at=T0,
    )
    defaults.update(kw)
    return Lead(**defaults)


def _draft(**kw) -> MessageDraft:
    defaults = dict(
        lead_id="lead-1",
        channel=DraftChannel.LINKEDIN,
        content="Hola Ana, vi tu comentario sobre tiempos de espera…",
        workspace_id="ws-1",
        rationale="Comentó un post sobre CX",
        created_at=T0 + timedelta(hours=1),
        updated_at=T0 + timedelta(hours=1),
    )
    defaults.update(kw)
    return MessageDraft(**defaults)


def _lanes(timeline) -> dict[str, object]:
    return {p.key: p for p in timeline.participants}


def test_discovered_lead_opens_the_research_lane():
    t = build_interaction_timeline(_lead(relevant=True, relevance_reason="CX en banca"))

    lane = _lanes(t)["ResearchAgent"]
    assert lane.role is ParticipantRole.AGENT
    assert [e.kind for e in lane.events] == [EventKind.DISCOVERY]
    assert "relevante" in lane.events[0].detail
    assert t.started_at == T0


def test_imported_lead_lands_on_a_neutral_intake_lane():
    """ImportLeads lo usan la carga manual, el pipeline y la búsqueda: sin dato
    de quién importó, el carril no puede acreditar a nadie."""
    lead = _lead(source_engagement_id=None, source_post_id=None, tags=["pipeline", "acme.ec"])

    lanes = _lanes(build_interaction_timeline(lead))

    assert "ResearchAgent" not in lanes
    assert HUMAN_KEY not in lanes
    intake = lanes[INTAKE_KEY]
    assert intake.role is ParticipantRole.SYSTEM
    assert intake.events[0].kind is EventKind.IMPORT
    assert "pipeline, acme.ec" in intake.events[0].detail


def test_enrichment_and_score_open_one_lane_each_with_their_own_timestamps():
    lead = _lead()
    lead.attach_enrichment(
        LeadEnrichment(
            lead_id=lead.id,
            email="ana@bancoaustro.ec",
            company="Banco Austro",
            source="apollo",
            confidence=0.8,
            created_at=T0 + timedelta(minutes=5),
        )
    )
    lead.attach_score(
        LeadScore.from_value(lead.id, 82.0, rationale="Comentó un post de CX")
    )
    lead.score.created_at = T0 + timedelta(minutes=9)

    lanes = _lanes(build_interaction_timeline(lead))

    enrichment = lanes["enrichment:apollo"]
    assert enrichment.events[0].at == T0 + timedelta(minutes=5)
    assert "email" in enrichment.events[0].detail
    scoring = lanes["LeadScoringAgent"]
    assert scoring.events[0].at == T0 + timedelta(minutes=9)
    assert scoring.events[0].label.startswith("Score 82")


def test_pending_draft_is_an_instant_and_approval_closes_the_segment():
    lead = _lead()
    pending = _draft()
    decided = _draft(created_at=T0 + timedelta(hours=2), content="Segunda opción")
    decided.approve()
    decided.approved_at = T0 + timedelta(hours=5)

    lanes = _lanes(build_interaction_timeline(lead, [pending, decided]))

    agent = lanes["OutreachAgent"]
    assert [e.status for e in agent.events] == ["suggested", "approved"]
    assert agent.events[0].duration_seconds is None  # nadie decidió aún
    assert agent.events[1].duration_seconds == 3 * 3600  # esperó 3 h

    human = lanes[HUMAN_KEY]
    approvals = [e for e in human.events if e.kind is EventKind.APPROVAL]
    assert len(approvals) == 1
    assert approvals[0].at == T0 + timedelta(hours=5)


def test_rejection_lands_on_the_human_lane():
    draft = _draft()
    draft.reject()
    draft.updated_at = T0 + timedelta(hours=3)

    lanes = _lanes(build_interaction_timeline(_lead(), [draft]))

    kinds = [e.kind for e in lanes[HUMAN_KEY].events]
    assert EventKind.REJECTION in kinds
    # Sugerido en T0+1h, rechazado en T0+3h: el segmento mide la espera.
    assert lanes["OutreachAgent"].events[0].duration_seconds == 2 * 3600


def test_draft_is_not_duplicated_by_its_conversation_message():
    lead = _lead()
    draft = _draft()
    conversation = Conversation(lead_id=lead.id, workspace_id=lead.workspace_id)
    msg = conversation.add_message(
        MessageDirection.OUTBOUND, draft.content, author="OutreachAgent", draft_id=draft.id
    )
    msg.created_at = draft.created_at
    conversation.summary = "Sugerido primer contacto por LinkedIn."
    conversation.updated_at = T0 + timedelta(hours=1)

    lanes = _lanes(build_interaction_timeline(lead, [draft], conversation))

    assert [e.kind for e in lanes["OutreachAgent"].events] == [EventKind.DRAFT]
    assert lanes["ConversationMemoryAgent"].events[0].kind is EventKind.SUMMARY


def test_inbound_message_opens_the_contact_lane():
    lead = _lead()
    conversation = Conversation(lead_id=lead.id, workspace_id=lead.workspace_id)
    reply = conversation.add_message(
        MessageDirection.INBOUND, "Cuéntame más, ¿tienen caso en banca?", author="Ana Muñoz"
    )
    reply.created_at = T0 + timedelta(days=1)

    t = build_interaction_timeline(lead, [], conversation)
    lanes = _lanes(t)

    contact = lanes[CONTACT_KEY]
    assert contact.role is ParticipantRole.CONTACT
    assert contact.name == "Ana Muñoz"
    assert contact.events[0].kind is EventKind.MESSAGE_IN
    # El eje abarca desde el descubrimiento hasta la respuesta.
    assert t.duration_seconds == 86400
    assert t.event_count == 2


def test_lanes_are_ordered_by_when_the_participant_joined():
    lead = _lead()
    draft = _draft(created_at=T0 + timedelta(hours=4))
    conversation = Conversation(lead_id=lead.id, workspace_id=lead.workspace_id)
    reply = conversation.add_message(MessageDirection.INBOUND, "Sí, hablemos.")
    reply.created_at = T0 + timedelta(days=2)

    t = build_interaction_timeline(lead, [draft], conversation)

    assert [p.key for p in t.participants] == ["ResearchAgent", "OutreachAgent", CONTACT_KEY]


def test_naive_timestamps_from_sqlite_do_not_break_the_axis():
    lead = _lead(created_at=datetime(2026, 7, 20, 12, 0))  # naive, como lo devuelve SQLite
    draft = _draft(created_at=datetime(2026, 7, 20, 15, 0), updated_at=datetime(2026, 7, 20, 15, 0))

    t = build_interaction_timeline(lead, [draft])

    assert t.started_at == T0
    assert t.duration_seconds == 3 * 3600


def test_lead_without_activity_has_no_lanes_beyond_its_origin():
    t = build_interaction_timeline(_lead())

    assert [p.key for p in t.participants] == ["ResearchAgent"]
    assert t.event_count == 1
    assert t.duration_seconds == 0
