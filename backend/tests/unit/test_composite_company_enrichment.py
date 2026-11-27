"""CompositeCompanyEnrichment: Apollo + public web + AI estimate, combined."""
from app.application.agents.people_scrape_agent import ScrapedPerson
from app.application.dto.external import (
    EmployeeDirectory,
    EmployeeRecord,
    OrganizationProfile,
)
from app.application.ports.company_enrichment import CompanyEnrichmentPort
from app.infrastructure.external.composite_company_enrichment import (
    CompositeCompanyEnrichment,
)


class _Apollo(CompanyEnrichmentPort):
    def __init__(self, *, org=None, employees=(), error=None):
        self._org, self._emps, self._err = org, list(employees), error

    def enrich_organization(self, *, domain, name):
        return self._org

    def list_employees(self, *, domain, name, limit=100):
        return EmployeeDirectory(
            employees=self._emps, total=len(self._emps), provider="apollo", error=self._err
        )

    def match_person(self, **kw):
        return None


class _Fallback:
    def __init__(self, estimate=None):
        self._estimate = estimate
        self.mock_used = False

    def estimate_organization(self, *, domain, name):
        return self._estimate

    def enrich_organization(self, *, domain, name):
        self.mock_used = True
        return OrganizationProfile(name=name, source="mock")

    def list_employees(self, *, domain, name, limit=100):
        self.mock_used = True
        return EmployeeDirectory(
            employees=[EmployeeRecord(name="Fake Person", source="mock")],
            total=1,
            provider="mock",
        )

    def match_person(self, **kw):
        return None


class _People:
    def __init__(self, found):
        self._found = found

    def extract(self, company, *, limit=15):
        return self._found


def test_roster_combines_apollo_and_web():
    comp = CompositeCompanyEnrichment(
        primary=_Apollo(employees=[EmployeeRecord(name="Ana Torres", source="apollo")]),
        fallback=_Fallback(),
        people_agent=_People([ScrapedPerson("Luis Vera", "Gerente", "https://x.ec/equipo")]),
    )
    d = comp.list_employees(domain="x.ec", name="X")
    assert d.provider == "apollo+web"
    assert d.error is None
    assert [(e.name, e.source) for e in d.employees] == [
        ("Ana Torres", "apollo"),
        ("Luis Vera", "web"),
    ]
    assert d.employees[1].raw["source_url"] == "https://x.ec/equipo"


def test_apollo_error_still_returns_web_people():
    comp = CompositeCompanyEnrichment(
        primary=_Apollo(error="quota"),
        fallback=_Fallback(),
        people_agent=_People([ScrapedPerson("Luis Vera")]),
    )
    d = comp.list_employees(domain="x.ec", name="X")
    assert d.provider == "web" and d.error is None and len(d.employees) == 1


def test_all_real_sources_empty_reports_error_without_mock():
    fb = _Fallback()
    comp = CompositeCompanyEnrichment(
        primary=_Apollo(error="quota"), fallback=fb, people_agent=_People([])
    )
    d = comp.list_employees(domain="x.ec", name="X")
    assert d.employees == [] and d.error == "quota"
    assert not fb.mock_used


def test_no_apollo_prefers_web_over_mock():
    fb = _Fallback()
    comp = CompositeCompanyEnrichment(
        primary=None, fallback=fb, people_agent=_People([ScrapedPerson("Luis Vera")])
    )
    d = comp.list_employees(domain="x.ec", name="X")
    assert d.provider == "web" and not fb.mock_used


def test_org_falls_back_to_ai_estimate_not_mock_when_apollo_misses():
    est = OrganizationProfile(name="X", source="ai_estimate")
    fb = _Fallback(estimate=est)
    comp = CompositeCompanyEnrichment(primary=_Apollo(org=None), fallback=fb)
    assert comp.enrich_organization(domain="x.ec", name="X") is est
    assert not fb.mock_used


def test_org_uses_apollo_when_it_knows_the_company():
    apollo_org = OrganizationProfile(name="X", source="apollo")
    comp = CompositeCompanyEnrichment(
        primary=_Apollo(org=apollo_org), fallback=_Fallback(estimate=None)
    )
    assert comp.enrich_organization(domain="x.ec", name="X") is apollo_org
