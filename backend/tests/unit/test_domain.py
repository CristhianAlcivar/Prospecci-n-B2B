"""Unit tests for pure domain logic (no DB, no I/O)."""
from __future__ import annotations

import pytest

from app.domain.entities.message_draft import MessageDraft
from app.domain.services.deduplication import dedup_key, merge_into
from app.domain.entities.lead import Lead
from app.domain.services.relevance import classify_relevance
from app.domain.services.scoring_policy import LeadScoringPolicy, ScoringSignals
from app.domain.services.sentiment import analyze_sentiment
from app.domain.value_objects.enums import (
    DraftChannel,
    DraftStatus,
    EngagementType,
    ScoreBand,
    Sentiment,
)
from app.domain.value_objects.email import Email
from app.domain.value_objects.linkedin_url import LinkedInUrl
from app.domain.value_objects.score import Score


# --- value objects ---------------------------------------------------
def test_linkedin_url_normalizes_and_extracts_identifier():
    url = LinkedInUrl("https://www.LinkedIn.com/in/John-Doe/?utm=1#x")
    assert url.normalized == "https://www.linkedin.com/in/john-doe"
    assert url.public_identifier == "john-doe"


def test_linkedin_url_rejects_non_linkedin():
    with pytest.raises(ValueError):
        LinkedInUrl("https://twitter.com/john")


def test_email_validation_and_domain():
    assert Email("a.b@acme.com").domain == "acme.com"
    with pytest.raises(ValueError):
        Email("not-an-email")


def test_score_band_thresholds():
    assert Score(80).band == ScoreBand.HOT
    assert Score(50).band == ScoreBand.WARM
    assert Score(10).band == ScoreBand.COLD
    assert Score.clamped(150).value == 100
    with pytest.raises(ValueError):
        Score(101)


# --- sentiment -------------------------------------------------------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("Excelente aporte, gracias", Sentiment.POSITIVE),
        ("Esto es terrible y muy caro", Sentiment.NEGATIVE),
        ("Publicación informativa del sector", Sentiment.NEUTRAL),
        ("", Sentiment.NEUTRAL),
        ("no es excelente", Sentiment.NEGATIVE),  # negation flips
    ],
)
def test_sentiment(text, expected):
    assert analyze_sentiment(text) == expected


# --- relevance -------------------------------------------------------
def test_relevance_matches_icp_keyword():
    res = classify_relevance("VP of Sales en NubeCRM", "ventas B2B", ["sales"])
    assert res.relevant is True
    assert "sales" in res.matched_terms


def test_relevance_no_match():
    res = classify_relevance("Receta de cocina italiana", "ventas B2B", ["sales"])
    assert res.relevant is False


# --- scoring ---------------------------------------------------------
def test_scoring_high_signals_is_hot():
    policy = LeadScoringPolicy()
    signals = ScoringSignals(
        relevant=True,
        sentiment=Sentiment.POSITIVE,
        seniority="Director",
        engagement_type=EngagementType.COMMENT,
        enrichment_completeness=1.0,
        has_email=True,
        topic_relevance=1.0,
    )
    score = policy.compute("lead-1", signals)
    assert score.band == ScoreBand.HOT
    assert 0 <= score.value <= 100
    assert "relevance" in score.breakdown


def test_scoring_weak_signals_is_cold():
    policy = LeadScoringPolicy()
    signals = ScoringSignals(relevant=False, sentiment=Sentiment.NEGATIVE)
    score = policy.compute("lead-2", signals)
    assert score.band == ScoreBand.COLD


# --- deduplication ---------------------------------------------------
def test_dedup_key_prefers_linkedin_url():
    key = dedup_key("https://www.linkedin.com/in/john-doe/", "John Doe")
    assert key == "li:https://www.linkedin.com/in/john-doe"


def test_dedup_key_falls_back_to_name_company():
    assert dedup_key(None, "John Doe", "Acme") == "nm:john-doe@acme"


def test_merge_into_fills_missing_fields():
    primary = Lead(workspace_id="w", full_name="John", dedup_key="k")
    other = Lead(workspace_id="w", full_name="John", dedup_key="k", company="Acme", headline="CEO")
    merge_into(primary, other)
    assert primary.company == "Acme"
    assert primary.headline == "CEO"


# --- draft human-in-the-loop invariants ------------------------------
def test_draft_cannot_be_sent_without_approval():
    draft = MessageDraft(lead_id="l", channel=DraftChannel.LINKEDIN, content="hola")
    with pytest.raises(ValueError):
        draft.mark_sent()  # not approved yet


def test_draft_approve_then_send():
    draft = MessageDraft(lead_id="l", channel=DraftChannel.WHATSAPP, content="hola")
    draft.approve()
    assert draft.status == DraftStatus.APPROVED
    draft.mark_sent()
    assert draft.status == DraftStatus.SENT
    assert draft.sent_at is not None
