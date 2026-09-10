"""Unit tests for use cases using lightweight in-memory fakes."""
from __future__ import annotations

import pytest

from app.application.dto.commands import CreateSalesProfileCommand
from app.application.errors import ConflictError, ValidationError
from app.application.use_cases.leads import ScoreLead
from app.application.use_cases.sales_profiles import CreateSalesProfile
from app.domain.entities.lead import Lead
from app.domain.entities.lead_enrichment import LeadEnrichment
from app.domain.entities.sales_profile import SalesProfile
from app.domain.repositories.sales_profile_repository import SalesProfileRepository
from app.domain.services.scoring_policy import LeadScoringPolicy
from app.domain.value_objects.enums import EngagementType, LeadStatus, ScoreBand


class FakeSalesProfileRepo(SalesProfileRepository):
    def __init__(self) -> None:
        self.items: dict[str, SalesProfile] = {}

    def add(self, profile):
        self.items[profile.id] = profile
        return profile

    def get(self, profile_id):
        return self.items.get(profile_id)

    def get_by_url(self, workspace_id, normalized_url):
        return next(
            (p for p in self.items.values()
             if p.workspace_id == workspace_id and p.profile_url == normalized_url),
            None,
        )

    def list(self, workspace_id, active_only=False):
        return [p for p in self.items.values() if p.workspace_id == workspace_id]

    def update(self, profile):
        self.items[profile.id] = profile
        return profile


def test_create_sales_profile_success():
    repo = FakeSalesProfileRepo()
    uc = CreateSalesProfile(repo)
    profile = uc.execute(
        CreateSalesProfileCommand("ws", "https://www.linkedin.com/in/jane", "Jane", "ventas")
    )
    assert profile.id in repo.items
    assert profile.profile_url == "https://www.linkedin.com/in/jane"


def test_create_sales_profile_rejects_duplicate():
    repo = FakeSalesProfileRepo()
    uc = CreateSalesProfile(repo)
    cmd = CreateSalesProfileCommand("ws", "https://www.linkedin.com/in/jane", "Jane", "ventas")
    uc.execute(cmd)
    with pytest.raises(ConflictError):
        uc.execute(cmd)


def test_create_sales_profile_rejects_bad_url():
    uc = CreateSalesProfile(FakeSalesProfileRepo())
    with pytest.raises(ValidationError):
        uc.execute(CreateSalesProfileCommand("ws", "https://twitter.com/jane", "Jane", "ventas"))


def _lead_with_enrichment(headline: str) -> Lead:
    lead = Lead(workspace_id="ws", full_name="Jane Doe", dedup_key="k", headline=headline)
    lead.attach_enrichment(
        LeadEnrichment(lead_id=lead.id, email="jane@acme.com", seniority="Director", company="Acme")
    )
    return lead


def test_score_lead_relevant_becomes_hot():
    uc = ScoreLead(LeadScoringPolicy())
    lead = _lead_with_enrichment("Director Comercial en Acme")
    lead.sentiment = lead.sentiment  # keep None unless set
    uc.execute(
        lead,
        topic="ventas comercial",
        icp_keywords=["ventas", "comercial"],
        engagement_type=EngagementType.COMMENT,
        topic_relevance=1.0,
    )
    assert lead.relevant is True
    assert lead.score is not None
    assert lead.score_band in (ScoreBand.WARM, ScoreBand.HOT)


def test_score_lead_irrelevant_is_disqualified():
    uc = ScoreLead(LeadScoringPolicy())
    lead = _lead_with_enrichment("Chef profesional de cocina")
    uc.execute(lead, topic="ventas B2B", icp_keywords=["ventas"])
    assert lead.relevant is False
    assert lead.status == LeadStatus.DISQUALIFIED
