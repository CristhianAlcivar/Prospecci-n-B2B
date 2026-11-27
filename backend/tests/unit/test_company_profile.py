"""Unit tests for the Apollo-style company profile enrichment."""
from __future__ import annotations

import pytest

from app.application.dto.external import (
    EmployeeDirectory,
    EmployeeRecord,
    OrganizationProfile,
)
from app.application.errors import NotFoundError
from app.application.ports.company_enrichment import CompanyEnrichmentPort
from app.application.use_cases.company_profile import EnrichCompanyProfile
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import KeyContact, TargetCompany
from app.domain.repositories.company_person_repository import CompanyPersonRepository
from app.infrastructure.external.fallback_company_enrichment import (
    FallbackCompanyEnrichment,
)
from app.infrastructure.llm.fake import FakeLLM


class _MemCompanies:
    def __init__(self, *companies: TargetCompany) -> None:
        self._items = {c.id: c for c in companies}
        self.updated: list[str] = []

    def get(self, company_id: str) -> TargetCompany | None:
        return self._items.get(company_id)

    def update(self, company: TargetCompany) -> TargetCompany:
        self._items[company.id] = company
        self.updated.append(company.id)
        return company


class _MemPeople(CompanyPersonRepository):
    def __init__(self) -> None:
        self.by_company: dict[str, list[CompanyPerson]] = {}

    def list_by_company(self, company_id: str) -> list[CompanyPerson]:
        return list(self.by_company.get(company_id, []))

    def count_by_company(self, company_id: str) -> int:
        return len(self.by_company.get(company_id, []))

    def replace_for_company(
        self, company_id: str, people: list[CompanyPerson]
    ) -> int:
        self.by_company[company_id] = list(people)
        return len(people)

    def add_people(self, company_id: str, people: list[CompanyPerson]) -> int:
        self.by_company.setdefault(company_id, []).extend(people)
        return len(people)

    def get(self, person_id: str) -> CompanyPerson | None:
        for people in self.by_company.values():
            for p in people:
                if p.id == person_id:
                    return p
        return None

    def update(self, person: CompanyPerson) -> CompanyPerson:
        return person


class _StubEnrichment(CompanyEnrichmentPort):
    def __init__(self, *, fail_employees: bool = False) -> None:
        self.fail_employees = fail_employees

    def match_person(self, *, name, linkedin_url=None, company=None, person_id=None):
        return None

    def enrich_organization(self, *, domain: str, name: str) -> OrganizationProfile:
        return OrganizationProfile(
            name=name,
            domain=domain,
            industry="BPO",
            employee_count=350,
            annual_revenue="US$ 25M",
            founded_year=2008,
            location="Quito, Ecuador",
            total_funding="US$ 5M",
            source="apollo",
            confidence=0.9,
        )

    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        if self.fail_employees:
            return EmployeeDirectory(provider="apollo", error="quota exceeded")
        return EmployeeDirectory(
            employees=[
                EmployeeRecord(name="Ana Torres", title="CX Manager", source="apollo"),
                # Same name as a key contact -> the pipeline row must win.
                EmployeeRecord(name="Luis Vega", title="dup", source="apollo"),
            ],
            total=2,
            provider="apollo",
        )


def _company() -> TargetCompany:
    return TargetCompany(
        workspace_id="ws1",
        domain="acme.com",
        name="Acme",
        key_contacts=[KeyContact(name="Luis Vega", title="COO", email="luis@acme.com")],
    )


def test_enrich_updates_profile_and_roster():
    company = _company()
    companies, people = _MemCompanies(company), _MemPeople()
    uc = EnrichCompanyProfile(companies, people, _StubEnrichment())

    out = uc.execute("ws1", company.id)

    assert out.profile_updated is True
    assert out.error is None
    assert out.company.annual_revenue == "US$ 25M"
    assert out.company.employee_count == 350
    assert out.company.founded_year == 2008
    assert out.company.enrichment_source == "apollo"
    assert out.company.enriched_at is not None
    assert out.company.firmographics["total_funding"] == "US$ 5M"
    assert company.id in companies.updated

    roster = people.list_by_company(company.id)
    assert out.people_count == len(roster) == 2  # dedup by name
    # Key contacts lead the roster and beat provider rows with the same name.
    assert roster[0].name == "Luis Vega"
    assert roster[0].source == "pipeline"
    assert roster[0].title == "COO"
    assert roster[1].name == "Ana Torres"


def test_enrich_hides_foreign_workspace_companies():
    company = _company()
    uc = EnrichCompanyProfile(_MemCompanies(company), _MemPeople(), _StubEnrichment())
    with pytest.raises(NotFoundError):
        uc.execute("other-ws", company.id)


def test_employee_failure_keeps_previous_roster():
    company = _company()
    people = _MemPeople()
    people.replace_for_company(
        company.id,
        [CompanyPerson(workspace_id="ws1", company_id=company.id, name="Previa")],
    )
    uc = EnrichCompanyProfile(
        _MemCompanies(company), people, _StubEnrichment(fail_employees=True)
    )

    out = uc.execute("ws1", company.id)

    assert out.error == "quota exceeded"
    assert out.profile_updated is True  # firmographics still applied
    assert [p.name for p in people.list_by_company(company.id)] == ["Previa"]


def test_fallback_provider_is_deterministic_and_labeled_mock():
    fb = FallbackCompanyEnrichment(FakeLLM(), web_intel=None)

    org1 = fb.enrich_organization(domain="acme.com", name="Acme")
    org2 = fb.enrich_organization(domain="acme.com", name="Acme")
    assert org1 is not None
    assert org1.source == "mock"  # FakeLLM can't produce the JSON estimate
    assert org1.annual_revenue == org2.annual_revenue
    assert org1.employee_count == org2.employee_count

    dir1 = fb.list_employees(domain="acme.com", name="Acme")
    dir2 = fb.list_employees(domain="acme.com", name="Acme")
    assert dir1.provider == "mock"
    assert len(dir1.employees) >= 8
    assert [e.name for e in dir1.employees] == [e.name for e in dir2.employees]
    assert all(e.email is None and e.phone is None for e in dir1.employees)
    m = fb.match_person(name="Ana Perez", company="Acme")
    assert m.email is None and m.phone is None and m.email_status != "guessed"


def test_refresh_unifies_the_same_person_written_differently():
    """The registry's representative and that same person scraped off the
    company site (and an abbreviated surname) must end up as one row each."""

    class _Web(_StubEnrichment):
        def list_employees(self, *, domain, name, limit=100):
            return EmployeeDirectory(
                employees=[
                    EmployeeRecord(name="Jose Luis Muñoz A.", source="web"),
                    EmployeeRecord(
                        name="José Luis Muñoz Alarcón", title="Gerente de TI", source="web"
                    ),
                ],
                total=2,
                provider="web",
            )

    company = TargetCompany(workspace_id="ws1", domain="banco.ec", name="Banco")
    companies, people = _MemCompanies(company), _MemPeople()
    registry = CompanyPerson(
        workspace_id="ws1",
        company_id=company.id,
        name="Ribadeneira Jaramillo Alejandro",
        title="Representante Legal",
        source="supercias",
        details={"registry_name": "RIBADENEIRA JARAMILLO ALEJANDRO"},
    )
    scraped = CompanyPerson(
        workspace_id="ws1",
        company_id=company.id,
        name="Alejandro Ribadeneira Jaramillo",
        title="Gerente General",
        linkedin_url="https://ec.linkedin.com/in/alejandro-ribadeneira",
        source="web",
    )
    people.add_people(company.id, [registry, scraped])

    EnrichCompanyProfile(companies, people, _Web()).execute("ws1", company.id)

    roster = people.list_by_company(company.id)
    assert sorted(p.name for p in roster) == [
        "Alejandro Ribadeneira Jaramillo",
        "José Luis Muñoz Alarcón",
    ]
    boss = next(p for p in roster if p.id == registry.id)
    # The registry's legal capacity gives way to the actual position.
    assert boss.title == "Gerente General"
    assert boss.details["registry_title"] == "Representante Legal"
    assert boss.linkedin_url == "https://ec.linkedin.com/in/alejandro-ribadeneira"
    assert boss.details["registry_name"] == "RIBADENEIRA JARAMILLO ALEJANDRO"
    assert next(p for p in roster if p.id != registry.id).title == "Gerente de TI"
