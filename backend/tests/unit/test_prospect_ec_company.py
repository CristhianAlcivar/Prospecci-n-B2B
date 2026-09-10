"""ProspectEcCompany: promoting a registry company must also leave a CONTACT.

Why this file exists: with 477 rows on the roster, 475 came from Apollo and 0
from any Ecuadorian source, even though SuperCías files a REPRESENTANTE for
218k of the 339k companies ingested. The provider covers a slice of local SMEs
and the public-page scraper depends on search engines that block this network,
so the registry row is often the only person on file — it just was never
written.

Runs against the REAL SQL repository (throwaway in-memory DB) and the REAL
EnrichCompanyProfile, with only the provider stubbed: the question is what
survives the full-roster replace that pass performs, which no fake would show.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine

from app.application.dto.external import EmployeeDirectory, EmployeeRecord
from app.application.ports.company_enrichment import CompanyEnrichmentPort
from app.application.use_cases.company_profile import EnrichCompanyProfile
from app.application.use_cases.prospect_ec_company import ProspectEcCompany
from app.domain.entities.ec_company import EcCompany
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.repositories.company_person_repo import (
    SqlCompanyPersonRepository,
)

WS = "ws1"
RUC = "1790012345001"


@pytest.fixture()
def people() -> SqlCompanyPersonRepository:
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    return SqlCompanyPersonRepository(create_session_factory(engine))


class _MemEc:
    def __init__(self, ec: EcCompany) -> None:
        self._ec = ec

    def get_by_ruc(self, ruc: str) -> EcCompany | None:
        return self._ec if ruc == self._ec.ruc else None


class _MemTargets:
    """Only what the two use cases touch of the company repository."""

    def __init__(self) -> None:
        self.items: dict[str, TargetCompany] = {}

    def get(self, company_id: str) -> TargetCompany | None:
        return self.items.get(company_id)

    def find_by_domain(self, workspace_id: str, domain: str) -> TargetCompany | None:
        return next(
            (
                c
                for c in self.items.values()
                if c.workspace_id == workspace_id and c.domain == domain
            ),
            None,
        )

    def add(self, company: TargetCompany) -> TargetCompany:
        self.items[company.id] = company
        return company

    def update(self, company: TargetCompany) -> TargetCompany:
        self.items[company.id] = company
        return company


class _RosterProvider(CompanyEnrichmentPort):
    """Provider answering the bulk roster search with a fixed list.
    Firmographics are out of scope here, so the org lookup stays empty."""

    def __init__(self, *employees: EmployeeRecord) -> None:
        self._employees = list(employees)

    def enrich_organization(self, *, domain: str, name: str):
        return None

    def list_employees(self, *, domain: str, name: str, limit: int = 100):
        return EmployeeDirectory(
            employees=list(self._employees),
            total=len(self._employees),
            provider="apollo",
        )

    def match_person(self, *, name, linkedin_url=None, company=None, person_id=None):
        return None


def _ec(**kw) -> EcCompany:
    base = dict(
        ruc=RUC,
        name="PLUS SERVICES S.A. CORPSERVIPLUS",
        province="PICHINCHA",
        phone="+59323325295",
        legal_rep_name="DIAZ TORRES SANTIAGO JAVIER",
        legal_rep_title="GERENTE GENERAL",
        legal_rep_is_company=False,
    )
    return EcCompany(**{**base, **kw})


class _Finder:
    def find_domain(self, name: str, hint: str = "") -> str | None:
        return "plusservices.ec"


def _uc(people_repo, ec: EcCompany, *employees: EmployeeRecord, targets=None):
    targets = targets if targets is not None else _MemTargets()
    return (
        ProspectEcCompany(
            _MemEc(ec),
            targets,
            EnrichCompanyProfile(targets, people_repo, _RosterProvider(*employees)),
            domain_finder=_Finder(),
            people=people_repo,
        ),
        targets,
    )


def _run(people_repo, ec: EcCompany, *employees: EmployeeRecord):
    uc, targets = _uc(people_repo, ec, *employees)
    outcome = uc.execute(WS, ec.ruc)
    company = next(iter(targets.items.values()))
    return outcome, people_repo.list_by_company(company.id)


def _apollo(name: str, **kw) -> EmployeeRecord:
    return EmployeeRecord(name=name, source="apollo", **kw)


# --- the registry contact lands on the roster -----------------------------
def test_the_legal_representative_becomes_a_contact(people):
    _outcome, roster = _run(people, _ec())

    rep = next(p for p in roster if p.source == "supercias")
    # Case is fixed (nobody emails in ALL CAPS) but the order is as filed:
    # guessing which tokens are the given names is how you address someone by
    # their mother's surname.
    assert rep.name == "Diaz Torres Santiago Javier"
    assert rep.title == "Gerente General"
    assert rep.details["registry_name"] == "DIAZ TORRES SANTIAGO JAVIER"
    assert rep.details["ruc"] == RUC
    # The switchboard is NOT this person's direct line, so it stays out of the
    # field the UI reads as "su teléfono".
    assert rep.phone is None
    assert rep.details["company_phone"] == "+59323325295"
    assert rep.email is None  # no open Ecuadorian dataset carries one


def test_registry_whitespace_is_normalised(people):
    """The filings are full of double spaces ("ZHU  XUESHENG") and they show up
    verbatim in the roster cell."""
    _outcome, roster = _run(people, _ec(legal_rep_name="ZHU  XUESHENG"))

    assert roster[0].name == "Zhu Xuesheng"
    assert roster[0].details["registry_name"] == "ZHU  XUESHENG"  # filing intact


def test_the_registry_contact_is_reported_to_the_user(people):
    """A company Apollo does not cover used to answer "no devolvió empleados"
    while a perfectly good decision-maker sat in the registry."""
    outcome, roster = _run(people, _ec())  # no Apollo roster at all

    assert len(roster) == 1
    assert "Representante legal" in outcome.message
    assert "Diaz Torres Santiago Javier" in outcome.message


def test_it_survives_the_provider_roster_replace(people):
    """Seeded after the enrichment on purpose — and even a later refresh may
    not sweep it, since ownership is read from `discovered_by`."""
    _outcome, roster = _run(people, _ec(), _apollo("Ana Vega"))

    rep = next(p for p in roster if p.source == "supercias")
    assert rep.discovered_by == "supercias"
    assert {p.name for p in roster} == {"Ana Vega", "Diaz Torres Santiago Javier"}


# --- what must NOT be written ---------------------------------------------
def test_a_representative_that_is_a_company_is_not_a_person(people):
    """~0.8% of REPRESENTANTE values are firms (holdings administering another
    company). Calling one "Estimado Sr." is the tell that we invented a human."""
    _outcome, roster = _run(
        people,
        _ec(legal_rep_name="ADMINISTRADORA XYZ S.A.", legal_rep_is_company=True),
    )

    assert roster == []


def test_a_company_without_a_filed_representative_adds_nobody(people):
    _outcome, roster = _run(people, _ec(legal_rep_name=None, legal_rep_title=None))

    assert roster == []


def test_the_same_human_from_apollo_is_not_duplicated(people):
    """Apollo writes "Santiago Diaz", the registry files "DIAZ TORRES SANTIAGO
    JAVIER" — one person, and the roster must show one row."""
    _outcome, roster = _run(people, _ec(), _apollo("Santiago Diaz"))

    assert [p.name for p in roster] == ["Santiago Diaz"]
    assert not [p for p in roster if p.source == "supercias"]


def test_a_namesake_is_not_treated_as_the_representative(people):
    """Sharing one token is not an identity."""
    _outcome, roster = _run(people, _ec(), _apollo("Santiago Rueda"))

    assert len(roster) == 2


def test_a_censored_apollo_first_name_does_not_suppress_the_registry_row(people):
    """Apollo's bulk search censors surnames ("Santiago"). We cannot know it is
    the same Santiago, and a visible duplicate beats dropping the only official
    contact on file."""
    _outcome, roster = _run(people, _ec(), _apollo("Santiago"))

    assert len(roster) == 2
    assert any(p.source == "supercias" for p in roster)


def test_running_it_twice_does_not_duplicate_the_registry_row(people):
    """Prospecting the same RUC again is a normal user action (re-check the
    domain, refresh the roster) and must be idempotent for this row."""
    uc, targets = _uc(people, _ec())
    uc.execute(WS, RUC)
    second = uc.execute(WS, RUC)

    company = next(iter(targets.items.values()))
    assert len(people.list_by_company(company.id)) == 1
    assert "Representante legal" not in second.message  # nothing new to report


def test_without_a_people_repository_the_use_case_still_works(people):
    """The repo is optional (older wiring, tests): its absence may not crash,
    and must not claim a representative it never wrote."""
    targets = _MemTargets()
    uc = ProspectEcCompany(
        _MemEc(_ec()),
        targets,
        EnrichCompanyProfile(targets, people, _RosterProvider()),
        domain_finder=_Finder(),
    )

    outcome = uc.execute(WS, RUC)

    assert outcome.domain == "plusservices.ec"
    assert "Representante legal" not in outcome.message
