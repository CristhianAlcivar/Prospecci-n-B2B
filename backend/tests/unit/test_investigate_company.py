"""Unit tests for InvestigateCompany (one-click research + signals + evidence)
and the evidence-merge helper."""
from __future__ import annotations

import json

from app.application.agents.buy_signal_agent import BuySignalAgent
from app.application.agents.company_research_agent import CompanyResearchAgent
from app.application.evidence import merge_evidence
from app.application.errors import NotFoundError
from app.application.use_cases.investigate_company import InvestigateCompany
from app.domain.entities.target_company import TargetCompany

from .test_company_pipeline import FakeCompanyRepo
from .test_company_research import RESEARCH_JSON, FakeWebIntel, StubLLM

SIGNALS_JSON = json.dumps(
    {
        "senales": [
            {
                "categoria": "expansion",
                "descripcion": "Abre nuevas posiciones de contact center",
                "fuerza": "alta",
                "fuente": "https://prensa.com/acme",
            }
        ],
        "score_0_30": 12,
        "resumen": "Buen momento para abordar.",
    }
)


def _company(**kw) -> TargetCompany:
    return TargetCompany(
        workspace_id="ws1", domain="acme.com", name="Acme",
        tech_category="competitor", technologies=["Five9"], **kw,
    )


def _uc(repo, web) -> InvestigateCompany:
    return InvestigateCompany(
        repo,
        CompanyResearchAgent(StubLLM(RESEARCH_JSON), web_intel=web),
        BuySignalAgent(StubLLM(SIGNALS_JSON), web_intel=web),
    )


def test_investigate_persists_research_signals_and_evidence():
    repo = FakeCompanyRepo()
    company = _company()
    repo.add(company)
    web = FakeWebIntel()  # shared: research reads the site, signals reads the web

    result = _uc(repo, web).execute("ws1", company.id)

    # research persisted
    assert result.research_summary.startswith("BPO ecuatoriano")
    # 85 from the model, capped: the stub research cites no source-backed finding.
    assert result.fit_score == 40
    assert result.researched_at is not None
    # signals persisted
    assert len(result.buy_signals) == 1
    assert result.buy_signals[0]["category"] == "expansion"
    assert result.signal_score == 12
    assert result.signals_checked_at is not None
    # evidence consolidated from BOTH passes (site pages + web result)
    assert result.evidence_collected_at is not None
    urls = {e["url"] for e in result.research_evidence}
    assert {"https://acme.com", "https://acme.com/nosotros", "https://prensa.com/acme"} <= urls
    assert {e["source"] for e in result.research_evidence} == {"site", "web"}
    assert result.research_evidence[0]["source"] == "site"  # site first
    # every row is UI-ready
    for e in result.research_evidence:
        assert set(e) == {"url", "title", "source", "snippet"}
    # persisted in the repo, not just returned
    assert repo.get(company.id).research_evidence == result.research_evidence


def test_investigate_workspace_isolated():
    repo = FakeCompanyRepo()
    company = _company()
    repo.add(company)
    try:
        _uc(repo, FakeWebIntel()).execute("other-ws", company.id)
        assert False, "expected NotFoundError"
    except NotFoundError:
        pass


def test_merge_evidence_dedupes_by_url_and_puts_site_first():
    a = [{"url": "u1", "title": "A", "source": "web", "snippet": "s1"}]
    b = [
        {"url": "u1", "title": "A-dup", "source": "web", "snippet": "s1b"},
        {"url": "u2", "title": "B", "source": "site", "snippet": "s2"},
    ]
    merged = merge_evidence(a, b)
    assert len(merged) == 2  # u1 deduped
    assert merged[0]["url"] == "u2" and merged[0]["source"] == "site"  # site first
    first_u1 = next(e for e in merged if e["url"] == "u1")
    assert first_u1["title"] == "A"  # first non-empty title kept


def test_merge_evidence_respects_limit():
    rows = [{"url": f"u{i}", "title": None, "source": "web", "snippet": ""} for i in range(40)]
    assert len(merge_evidence(rows, limit=10)) == 10


def test_investigate_stores_sales_intel_without_losing_other_firmographics():
    repo = FakeCompanyRepo()
    company = _company(firmographics={"supercias": {"ruc": "1790000000001"}})
    repo.add(company)

    result = _uc(repo, FakeWebIntel()).execute("ws1", company.id)

    firmo = repo.get(company.id).firmographics
    assert firmo["supercias"] == {"ruc": "1790000000001"}
    assert set(firmo["sales_intel"]) == {
        "findings", "gaps", "queries", "web_evidence", "generated_at"
    }
    assert result.firmographics == firmo


class _CountingWeb:
    """Returns a dossier that already holds web evidence."""

    def __init__(self) -> None:
        self.calls = 0
        self.queries: list[list[str]] = []

    def collect(self, domain, *, search_queries=None, max_pages=5):
        from app.application.ports.web_intel import PageContent, SearchHit, WebIntel

        self.calls += 1
        self.queries.append(list(search_queries or []))
        return WebIntel(
            pages=[PageContent(url="https://acme.com", text="Equipo: Ana Ruiz, Gerente CX")],
            hits=[SearchHit(url="https://prensa.com/acme", snippet="Acme abre 200 puestos")],
            queries_run=list(search_queries or []),
        )


def test_investigate_reuses_the_research_dossier_for_signals_and_people():
    from app.application.agents.people_scrape_agent import PeopleScrapeAgent

    class _People:
        def __init__(self):
            self.added = []

        def list_by_company(self, company_id):
            return []

        def add_people(self, company_id, people):
            self.added += people

    repo = FakeCompanyRepo()
    company = _company()
    repo.add(company)
    web = _CountingWeb()
    people_repo = _People()
    people_llm = StubLLM(
        '{"personas":[{"nombre":"Ana Ruiz","cargo":"Gerente CX","fuente":"https://acme.com"}]}'
    )
    uc = InvestigateCompany(
        repo,
        CompanyResearchAgent(StubLLM(RESEARCH_JSON), web_intel=web),
        BuySignalAgent(StubLLM(SIGNALS_JSON), web_intel=web),
        people_agent=PeopleScrapeAgent(people_llm, web_intel=web),
        people=people_repo,
    )
    result = uc.execute("ws1", company.id)

    # One sales sweep for the whole investigation, plus ONE query of the
    # people agent: the sweep did not bring the management page.
    assert web.calls == 2
    assert web.queries[1] == [
        "site:acme.com alta dirección equipo gerencial gerente general directorio"
    ]
    assert result.signal_score == 12
    assert [p.name for p in people_repo.added] == ["Ana Ruiz"]
    assert "Acme abre 200 puestos" in people_llm.prompts[0]
