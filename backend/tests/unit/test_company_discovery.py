"""Unit tests for DiscoverCompanyEmployees (company domain -> employees -> leads).

The search provider is faked (no Apollo/network); ImportLeads runs for real
against a tiny in-memory lead repo so dedup/persist behaviour is exercised.
"""
from __future__ import annotations

import pytest

from app.application.dto.external import ProspectHit, ProspectSearchResult
from app.application.errors import ValidationError
from app.application.use_cases.leads import ImportLeads
from app.application.use_cases.prospect_search import DiscoverCompanyEmployees


class FakeSearch:
    def __init__(self, result: ProspectSearchResult) -> None:
        self._result = result
        self.last_filters = None

    def search(self, filters):
        self.last_filters = filters
        return self._result


class FakeLeadRepo:
    """Minimal duck-typed LeadRepository: only what ImportLeads needs."""

    def __init__(self) -> None:
        self.added = []
        self._by_key: dict = {}

    def find_by_dedup_key(self, workspace_id, dedup_key):
        return self._by_key.get((workspace_id, dedup_key))

    def add(self, lead):
        self.added.append(lead)
        self._by_key[(lead.workspace_id, lead.dedup_key)] = lead
        return lead


def _uc(result: ProspectSearchResult):
    search = FakeSearch(result)
    repo = FakeLeadRepo()
    return DiscoverCompanyEmployees(search, ImportLeads(repo)), search, repo


def test_discover_saves_company_employees():
    hits = [
        ProspectHit(name="Ana Pérez", title="CTO", company="Acme",
                    linkedin_url="https://www.linkedin.com/in/ana", email="ana@acme.com"),
        ProspectHit(name="Luis Gómez", title="VP Sales", company="Acme",
                    linkedin_url="https://www.linkedin.com/in/luis"),
    ]
    uc, search, repo = _uc(ProspectSearchResult(hits=hits, total=2, provider="apollo"))

    res = uc.execute(workspace_id="ws1", domain="Acme.com", titles=["CTO"], limit=10)

    assert res.provider == "apollo"
    assert (res.found, res.created, res.skipped) == (2, 2, 0)
    assert len(repo.added) == 2
    # domain normalized + filters forwarded to the provider
    assert search.last_filters.org_domains == ["acme.com"]
    assert search.last_filters.titles == ["CTO"]
    assert search.last_filters.per_page == 10
    # saved leads belong to the workspace and are tagged with the company domain
    assert all(lead.workspace_id == "ws1" for lead in repo.added)
    assert "acme.com" in repo.added[0].tags


def test_discover_dedups_repeated_people():
    hit = ProspectHit(name="Ana Pérez", title="CTO", company="Acme",
                      linkedin_url="https://www.linkedin.com/in/ana")
    uc, _search, _repo = _uc(ProspectSearchResult(hits=[hit, hit], total=2, provider="apollo"))
    res = uc.execute(workspace_id="ws1", domain="acme.com")
    assert (res.found, res.created, res.skipped) == (2, 1, 1)


def test_discover_propagates_provider_error_without_saving():
    uc, _search, repo = _uc(ProspectSearchResult(provider="none", error="Apollo deshabilitado"))
    res = uc.execute(workspace_id="ws1", domain="acme.com")
    assert res.error == "Apollo deshabilitado"
    assert (res.found, res.created) == (0, 0)
    assert repo.added == []


def test_discover_requires_a_domain():
    uc, _search, _repo = _uc(ProspectSearchResult())
    with pytest.raises(ValidationError):
        uc.execute(workspace_id="ws1", domain="   ")


def test_discover_skips_bare_company_placeholders():
    # A hit with no title/email/linkedin is a company, not a person — it must
    # not be saved as a fake lead named like the company.
    placeholder = ProspectHit(name="Seteinfo", company="Seteinfo", company_domain="seteinfo.com")
    uc, _search, repo = _uc(
        ProspectSearchResult(hits=[placeholder], total=1, provider="scraping")
    )
    res = uc.execute(workspace_id="ws1", domain="seteinfo.com")
    assert res.found == 1  # the provider did return something…
    assert res.created == 0  # …but nothing lead-worthy was saved
    assert repo.added == []


def test_discover_tags_leads_with_the_actual_provider():
    hit = ProspectHit(name="Acme", title="Contacto general (web)",
                      company="Acme", email="info@acme.com")
    uc, _search, repo = _uc(ProspectSearchResult(hits=[hit], total=1, provider="scraping"))
    uc.execute(workspace_id="ws1", domain="acme.com")
    assert repo.added[0].tags == ["scraping", "acme.com"]


def test_import_with_policy_scores_and_qualifies():
    from app.application.dto.external import LeadImport
    from app.domain.services.scoring_policy import LeadScoringPolicy
    from app.domain.value_objects.enums import LeadStatus

    repo = FakeLeadRepo()
    importer = ImportLeads(repo, LeadScoringPolicy())
    importer.execute(
        "ws1",
        [
            LeadImport(
                full_name="Ana Pérez",
                headline="Directora de Operaciones",
                company="Acme",
                email="ana@acme.com",
                relevant=True,
                relevance_note="Empresa con alto fit según investigación IA",
                topic_relevance=0.85,
            ),
            LeadImport(full_name="Sin Señales", company="Otra"),
        ],
    )
    ana, plain = repo.added
    # relevance applied -> qualified, with the research note as the reason
    assert ana.relevant is True
    assert ana.status == LeadStatus.QUALIFIED
    assert "investigación IA" in ana.relevance_reason
    # scored: relevance + seniority (from headline) + email + topic
    assert ana.score is not None and ana.score.value > 50
    # unknown relevance: not (dis)qualified, but still gets a baseline score
    assert plain.relevant is None
    assert plain.status == LeadStatus.NEW
    assert plain.score is not None and plain.score.value < ana.score.value
