"""Unit test for the integrated CompanyQualificationGraph.

Search + tech detector are faked (no Apollo/network); ImportLeads and the
repos run against in-memory fakes so the whole flow is exercised:
discover -> detect tech -> import contacts -> qualify -> consolidate.
"""
from __future__ import annotations

from app.application.dto.commands import RunCompanyPipelineCommand
from app.application.dto.external import (
    ProspectFilters,
    ProspectHit,
    ProspectSearchResult,
    TechDetection,
)
from app.application.use_cases.leads import ImportLeads
from app.domain.clock import utcnow
from app.domain.entities.agent_run import AgentRun
from app.domain.entities.target_company import TargetCompany
from app.domain.services.company_qualification import CompanyQualificationPolicy
from app.domain.value_objects.enums import AgentRunStatus
from app.infrastructure.graph.company_qualification_graph import CompanyQualificationGraph


class FakeSearch:
    def __init__(self, result: ProspectSearchResult) -> None:
        self._r = result

    def search(self, filters):
        return self._r


class FakeTech:
    def __init__(self, by_domain: dict[str, TechDetection]) -> None:
        self._m = by_domain

    def detect(self, domain: str) -> TechDetection:
        return self._m[domain]


class FakeLeadRepo:
    def __init__(self) -> None:
        self.added = []
        self._k: dict = {}

    def find_by_dedup_key(self, ws, key):
        return self._k.get((ws, key))

    def add(self, lead):
        self.added.append(lead)
        self._k[(lead.workspace_id, lead.dedup_key)] = lead
        return lead


class FakeCompanyRepo:
    def __init__(self) -> None:
        self.items: dict = {}

    def add(self, c):
        self.items[c.id] = c
        return c

    def get(self, cid):
        return self.items.get(cid)

    def find_by_domain(self, ws, domain):
        return next(
            (c for c in self.items.values() if c.workspace_id == ws and c.domain == domain), None
        )

    def list(self, flt):
        items = list(self.items.values())
        if flt.contacted is True:
            return [c for c in items if c.contacted_at is not None]
        if flt.contacted is False:
            return [c for c in items if c.contacted_at is None]
        return items

    def update(self, c):
        self.items[c.id] = c
        return c

    def stats(self, ws):
        return {}


class FakeRunRepo:
    def __init__(self) -> None:
        self.items: dict = {}

    def add(self, r):
        self.items[r.id] = r
        return r

    def get(self, rid):
        return self.items.get(rid)

    def list(self, ws, limit=50):
        return list(self.items.values())

    def update(self, r):
        self.items[r.id] = r
        return r


def _td(domain, techs, category):
    return TechDetection(
        domain=domain, detected_at=utcnow(), technologies=techs, category=category, verdict=category
    )


def _build(search_result, tech_map):
    company_repo = FakeCompanyRepo()
    lead_repo = FakeLeadRepo()
    graph = CompanyQualificationGraph(
        search=FakeSearch(search_result),
        tech_detector=FakeTech(tech_map),
        import_leads=ImportLeads(lead_repo),
        companies_repo=company_repo,
        runs_repo=FakeRunRepo(),
        policy=CompanyQualificationPolicy(),
    )
    return graph, company_repo, lead_repo


def _cmd(max_companies=50):
    return RunCompanyPipelineCommand(
        workspace_id="ws1",
        filters=ProspectFilters(),
        max_companies=max_companies,
        source_filter_name="test",
    )


def test_pipeline_discovers_detects_imports_qualifies_consolidates():
    hits = [
        ProspectHit(name="Ana CTO", title="CTO", company="Acme", company_domain="acme.com", seniority="c_suite"),
        ProspectHit(name="Beto Mgr", title="Contact Center Manager", company="Acme", company_domain="acme.com"),
        ProspectHit(name="Caro VP", title="VP CX", company="Globex", company_domain="globex.com", seniority="vp"),
        ProspectHit(name="No Domain", title="X", company=None, company_domain=None),  # skipped
    ]
    tech = {
        "acme.com": _td("acme.com", ["Five9"], "competitor"),
        "globex.com": _td("globex.com", ["Genesys"], "target"),
    }
    graph, company_repo, lead_repo = _build(
        ProspectSearchResult(hits=hits, total=4, provider="apollo"), tech
    )

    run = graph.run(_cmd())

    assert run.status == AgentRunStatus.COMPLETED
    assert run.stats["provider"] == "apollo"
    assert run.stats["companies"] == 2
    assert run.stats["contacts_saved"] == 3  # the domainless hit is skipped
    assert len(run.nodes) == 6  # every stage tracked (incl. research_companies)

    acme = company_repo.find_by_domain("ws1", "acme.com")
    globex = company_repo.find_by_domain("ws1", "globex.com")
    # competitor (Five9) -> qualified and outranks the Genesys company
    assert acme.tech_category == "competitor"
    assert acme.status == "qualified"
    assert globex.tech_category == "target"
    assert acme.qualification_score > globex.qualification_score
    # contacts saved as leads, tagged with the company domain
    assert len(lead_repo.added) == 3
    assert "acme.com" in lead_repo.added[0].tags or "globex.com" in lead_repo.added[0].tags


def test_pipeline_reruns_upsert_by_domain_no_duplicates():
    hits = [ProspectHit(name="Ana", title="CTO", company="Acme", company_domain="acme.com")]
    tech = {"acme.com": _td("acme.com", ["Five9"], "competitor")}
    graph, company_repo, _ = _build(
        ProspectSearchResult(hits=hits, total=1, provider="apollo"), tech
    )
    graph.run(_cmd())
    graph.run(_cmd())  # second weekly run
    assert len(company_repo.items) == 1  # upserted, not duplicated


def test_pipeline_synthesizes_homepage_contact_when_no_people():
    # Web-scraping path: search returns a company with no person/email; the
    # homepage email/LinkedIn becomes a contact.
    hits = [ProspectHit(name="Acme", company="Acme", company_domain="acme.com")]
    tech = {
        "acme.com": TechDetection(
            domain="acme.com", detected_at=utcnow(), technologies=["Five9"],
            category="competitor", verdict="x",
            emails=["ventas@acme.com"], linkedin_url="https://www.linkedin.com/company/acme",
        )
    }
    graph, company_repo, lead_repo = _build(
        ProspectSearchResult(hits=hits, total=1, provider="scraping"), tech
    )
    run = graph.run(_cmd())

    acme = company_repo.find_by_domain("ws1", "acme.com")
    assert acme.contact_count == 1
    assert acme.key_contacts[0].email == "ventas@acme.com"
    assert acme.key_contacts[0].linkedin_url == "https://www.linkedin.com/company/acme"
    assert run.stats["contacts_saved"] == 1  # imported as a lead


def test_pipeline_ignores_already_contacted_companies():
    # Acme was already contacted by the AE: the weekly run must not re-scan,
    # re-research nor re-import it — only Globex is worked.
    hits = [
        ProspectHit(name="Ana", title="CTO", company="Acme", company_domain="acme.com"),
        ProspectHit(name="Caro", title="VP CX", company="Globex", company_domain="globex.com"),
    ]
    tech = {"globex.com": _td("globex.com", ["Genesys"], "target")}  # acme never scanned
    graph, company_repo, lead_repo = _build(
        ProspectSearchResult(hits=hits, total=2, provider="apollo"), tech
    )
    acme = TargetCompany(
        workspace_id="ws1", domain="acme.com", name="Acme", contacted_at=utcnow()
    )
    company_repo.add(acme)

    run = graph.run(_cmd())

    assert run.status == AgentRunStatus.COMPLETED
    assert run.stats["companies"] == 1  # only Globex
    assert [lead.company for lead in lead_repo.added] == ["Globex"]
    assert "ya contactadas" in run.nodes[0].message
    # The contacted account is untouched: no tech verdict written over it.
    assert company_repo.get(acme.id).tech_category == "unknown"


def test_consolidate_never_wipes_the_contacted_mark():
    # The pipeline rebuilds every company from scratch, so consolidate has to
    # carry the mark over from the stored row — otherwise an account that
    # slipped past the discovery skip would silently return to the rotation.
    graph, company_repo, _ = _build(ProspectSearchResult(provider="none"), {})
    stored = TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme")
    stored.mark_contacted(channel="email", note="hablé con la gerente")
    company_repo.add(stored)

    fresh = TargetCompany(workspace_id="ws1", domain="acme.com", name="Acme")
    run = AgentRun(workspace_id="ws1", workflow="CompanyQualificationGraph")
    graph._consolidate({"command": _cmd(), "run": run, "companies": [fresh]})

    saved = company_repo.find_by_domain("ws1", "acme.com")
    assert saved.contacted_at == stored.contacted_at
    assert saved.contact_channel == "email"
    assert saved.contact_note == "hablé con la gerente"


def test_pipeline_without_provider_completes_with_error_and_zero_companies():
    graph, company_repo, lead_repo = _build(
        ProspectSearchResult(provider="none", error="Define APOLLO_API_KEY"), {}
    )
    run = graph.run(_cmd())
    assert run.status == AgentRunStatus.COMPLETED  # graceful, not a crash
    assert run.stats["error"] == "Define APOLLO_API_KEY"
    assert run.stats["companies"] == 0
    assert company_repo.items == {}
    assert lead_repo.added == []
