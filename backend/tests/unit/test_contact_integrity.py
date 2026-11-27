"""Contact integrity: no pass over a company may delete, duplicate or
mislabel a person another pass found.

Three independent channels write the same roster — the qualification pipeline
(``pipeline``), InvestigateCompany scraping public pages (``web``) and the
provider enrichment (``apollo`` / ``mock`` filler) — and Fase 1 adds the
SuperCías registry (``supercias``). These tests pin the rules that keep them
from overwriting each other, and the rule that a badge describes the data the
row actually holds.

They run against the REAL SQL repository (throwaway in-memory DB): the bugs
are about what the DELETE/INSERT leaves behind and about how SQL ranks the
sources, neither of which an in-memory fake would show.
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine

from app.application.dto.external import EmployeeDirectory, EmployeeRecord
from app.application.ports.company_enrichment import CompanyEnrichmentPort
from app.application.use_cases.bring_contacts import BringCompanyContacts
from app.application.use_cases.company_profile import (
    CompanyEnrichOutcome,
    EnrichCompanyProfile,
)
from app.application.use_cases.enrich_person import EnrichPerson
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import KeyContact, TargetCompany
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.repositories.company_person_repo import (
    SqlCompanyPersonRepository,
)

WS = "ws1"


@pytest.fixture()
def people() -> SqlCompanyPersonRepository:
    """The real repository over an empty in-memory DB. Built by hand rather
    than via create_db_engine so the FK pragma stays off: these tests store
    rosters for companies that only exist in the stub company repo."""
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    return SqlCompanyPersonRepository(create_session_factory(engine))


class _MemCompanies:
    """Only what the use cases touch of the company repository."""

    def __init__(self, *companies: TargetCompany) -> None:
        self._items = {c.id: c for c in companies}

    def get(self, company_id: str) -> TargetCompany | None:
        return self._items.get(company_id)

    def update(self, company: TargetCompany) -> TargetCompany:
        self._items[company.id] = company
        return company


class _RosterProvider(CompanyEnrichmentPort):
    """Provider that answers the bulk roster search with a fixed list.
    Firmographics are out of scope here, so the org lookup stays empty."""

    def __init__(self, *employees: EmployeeRecord) -> None:
        self._employees = list(employees)

    def enrich_organization(self, *, domain: str, name: str):
        return None

    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        return EmployeeDirectory(
            employees=list(self._employees),
            total=len(self._employees),
            provider="apollo",
        )

    def match_person(self, *, name, linkedin_url=None, company=None, person_id=None):
        return None


class _MatchProvider(CompanyEnrichmentPort):
    """Per-person match stub that records HOW it was asked (precise id vs the
    weak name fallback), which is what BUG 2 is really about."""

    def __init__(self, record: EmployeeRecord | None) -> None:
        self._record = record
        self.calls: list[dict] = []

    def enrich_organization(self, *, domain: str, name: str):
        return None

    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        return EmployeeDirectory(provider="apollo")

    def match_person(self, *, name, linkedin_url=None, company=None, person_id=None):
        self.calls.append({"name": name, "person_id": person_id})
        return self._record


def _company(**kwargs) -> TargetCompany:
    return TargetCompany(workspace_id=WS, domain="acme.com", name="Acme", **kwargs)


def _person(company_id: str, name: str, **kwargs) -> CompanyPerson:
    return CompanyPerson(workspace_id=WS, company_id=company_id, name=name, **kwargs)


# --- the roster refresh must not destroy other channels' findings ---------
def test_apollo_refresh_keeps_people_scraped_from_the_web(people):
    """The live bug: *investigar → enriquecer* deleted everything
    InvestigateCompany had just scraped, source_url and all."""
    company = _company()
    scraped = _person(
        company.id,
        "Rosa Oficial",
        title="Gerente General",
        source="web",
        details={"source_url": "https://acme.com/nosotros"},
    )
    people.add_people(company.id, [scraped])
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(name="Ana Torres", title="CX Manager", source="apollo")
        ),
    )

    uc.execute(WS, company.id)

    roster = {p.name: p for p in people.list_by_company(company.id)}
    assert "Ana Torres" in roster  # the provider's row was stored
    survivor = roster.get("Rosa Oficial")
    assert survivor is not None, "the refresh deleted the scraped person"
    assert survivor.id == scraped.id  # the same row, not a re-created lookalike
    assert survivor.source == "web"
    assert survivor.details["source_url"] == "https://acme.com/nosotros"


def test_apollo_refresh_drops_the_rows_it_owns_and_no_longer_sees(people):
    """The other half of the rule: rows this pass regenerates must not linger
    once the provider stops returning them, and mock filler is always ours."""
    company = _company()
    people.add_people(
        company.id,
        [
            _person(company.id, "Zoe Vieja", source="apollo"),  # left the company
            _person(company.id, "Mario Ficticio", source="mock"),  # demo filler
        ],
    )
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(EmployeeRecord(name="Ana Torres", source="apollo")),
    )

    uc.execute(WS, company.id)

    assert {p.name for p in people.list_by_company(company.id)} == {"Ana Torres"}


def test_refresh_does_not_duplicate_a_person_another_channel_found(people):
    """Keeping foreign rows must not cost us a second row for the same human
    when the provider also returns them."""
    company = _company()
    scraped = _person(
        company.id,
        "Ana Torres",
        source="web",
        details={"source_url": "https://acme.com/equipo"},
    )
    people.add_people(company.id, [scraped])
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(name="Ana Torres", title="CX Manager", source="apollo")
        ),
    )

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Ana Torres"]  # exactly one row
    assert roster[0].id == scraped.id  # the evidenced row is the one kept
    assert roster[0].details["source_url"] == "https://acme.com/equipo"


def test_refresh_still_stores_pipeline_contacts_on_an_untouched_roster(people):
    """Guard: scoping the delete must not stop the refresh from doing its job
    on a company whose roster only holds rows it owns."""
    company = _company(
        key_contacts=[KeyContact(name="Luis Vega", title="COO", email="luis@acme.com")]
    )
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(EmployeeRecord(name="Ana Torres", source="apollo")),
    )

    out = uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert out.people_count == len(roster) == 2
    assert roster[0].name == "Luis Vega"  # pipeline rows lead
    assert roster[0].source == "pipeline"
    assert roster[0].email == "luis@acme.com"


def test_enriching_a_scraped_person_does_not_hand_them_to_the_next_refresh(people):
    """The two Fase-0 fixes used to cancel each other out: EnrichPerson
    relabels a web row ``apollo`` (the badge must describe the data), and the
    refresh then read that same label as "this row is mine" and deleted it —
    the exact bug the previous fix claimed to close, one click later.

    Literal repro: investigar → [('Rosa Oficial','web')]; traer contactos →
    source=apollo; enriquecer → Rosa gone.
    """
    company = _company()
    scraped = _person(
        company.id,
        "Rosa Oficial",
        title="Gerente General",
        source="web",
        details={"source_url": "https://acme.com/nosotros"},
    )
    people.add_people(company.id, [scraped])

    # "Traer contactos" / "Consolidar info": the match reveals her email and
    # (rightly) relabels the row, because the data on it is Apollo's now.
    EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Rosa Oficial", email="rosa@acme.com", source="apollo"
            )
        ),
    ).execute(WS, company.id, scraped.id)
    assert people.get(scraped.id).source == "apollo"  # the relabel happened

    # ...and now any later roster refresh must still not touch her.
    EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(EmployeeRecord(name="Otro Empleado", source="apollo")),
    ).execute(WS, company.id)

    roster = {p.name: p for p in people.list_by_company(company.id)}
    assert "Otro Empleado" in roster  # the refresh did run
    survivor = roster.get("Rosa Oficial")
    assert survivor is not None, "the relabel made the refresh delete the web row"
    assert survivor.id == scraped.id
    assert survivor.email == "rosa@acme.com"  # the enrichment survived too
    assert survivor.details["source_url"] == "https://acme.com/nosotros"


def test_refresh_merges_a_pipeline_contact_into_the_scraped_row_of_the_same_person(
    people,
):
    """Deduping by name let whichever row was built first win the name whole,
    so a pre-existing web row shadowed the pipeline's key_contact and took the
    email the pipeline ALREADY had down with it.

    Literal repro: key_contacts=[KeyContact('Rosa Oficial','CEO',
    'rosa@acme.com')] + a homonymous web row → roster: source=web, email=None,
    title=None. Same person ⇒ merge, never drop.
    """
    company = _company(
        key_contacts=[
            KeyContact(name="Rosa Oficial", title="CEO", email="rosa@acme.com")
        ]
    )
    scraped = _person(
        company.id,
        "Rosa Oficial",
        source="web",
        details={"source_url": "https://acme.com/nosotros"},
    )
    people.add_people(company.id, [scraped])
    uc = EnrichCompanyProfile(_MemCompanies(company), people, _RosterProvider())

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Rosa Oficial"]  # still exactly one row
    merged = roster[0]
    assert merged.id == scraped.id  # the evidenced row is the one kept...
    assert merged.details["source_url"] == "https://acme.com/nosotros"
    assert merged.email == "rosa@acme.com"  # ...and the pipeline's data is on it
    assert merged.title == "CEO"
    assert merged.source == "pipeline"  # the badge names who supplied the data


def test_refresh_never_merges_invented_values_into_a_real_row(people):
    """The merge must not become a laundry for the mock provider: the demo
    fallback invents an email for every name it is given, and blank-filling a
    scraped row from it would put a made-up address on a row the UI badges
    ``web`` — exactly the lie the badge exists to prevent."""
    company = _company()
    scraped = _person(
        company.id,
        "Rosa Oficial",
        title="Gerente General",
        source="web",
        details={"source_url": "https://acme.com/nosotros"},
    )
    people.add_people(company.id, [scraped])
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(
                name="Rosa Oficial", email="inventado@acme.com", source="mock"
            )
        ),
    )

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Rosa Oficial"]  # deduped, not doubled
    assert roster[0].email is None, "an invented email was laundered onto a web row"
    assert roster[0].source == "web"


def test_refresh_backfills_a_pipeline_contact_from_the_provider_row(people):
    """The other direction of the same rule: the pipeline leads, but a blank
    it left must be filled by the provider rather than thrown away."""
    company = _company(key_contacts=[KeyContact(name="Ana Torres", title="CEO")])
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(
                name="Ana Torres",
                title="CX Manager",
                email="ana@acme.com",
                source="apollo",
                raw={"id": "apollo-5"},
            )
        ),
    )

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Ana Torres"]
    assert roster[0].title == "CEO"  # the better source still leads
    assert roster[0].email == "ana@acme.com"  # but its blank got backfilled
    assert roster[0].details["apollo_id"] == "apollo-5"
    assert roster[0].source == "pipeline"


def test_refresh_keeps_a_web_row_the_old_code_already_relabelled_apollo(people):
    """Rows stored before ``discovered_by`` existed were relabelled ``apollo``
    in place by the shipped code, so their label no longer names the channel
    that found them. ``source_url`` is proof the scraper did (nothing else
    writes it) and must keep those rows out of the sweep."""
    company = _company()
    legacy = _person(
        company.id,
        "Rosa Oficial",
        source="apollo",  # relabelled by the old EnrichPerson
        details={"source_url": "https://acme.com/nosotros"},
    )
    people.add_people(company.id, [legacy])
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(EmployeeRecord(name="Otro Empleado", source="apollo")),
    )

    uc.execute(WS, company.id)

    names = {p.name for p in people.list_by_company(company.id)}
    assert names == {"Rosa Oficial", "Otro Empleado"}


# --- the ranking must not tie official data with invented data -----------
def test_official_registry_outranks_scraping_and_invented_rows(people):
    """Names are alphabetically the inverse of the wanted order, so the old
    "everything that isn't pipeline/apollo ranks the same" tie shows up as the
    mock row leading the roster."""
    company_id = "c-rank"
    people.add_people(
        company_id,
        [
            _person(company_id, "Ana Ficticia", source="mock"),
            _person(company_id, "Bruno Scrapeado", source="web"),
            _person(company_id, "Diana Proveedor", source="apollo"),
            _person(company_id, "Zulema Registro", source="supercias"),
            _person(company_id, "Carlos Decisor", source="pipeline"),
        ],
    )

    assert [p.name for p in people.list_by_company(company_id)] == [
        "Carlos Decisor",  # pipeline: the decision-maker the AE is after
        "Zulema Registro",  # supercias: official registry
        "Diana Proveedor",  # apollo: paid provider
        "Bruno Scrapeado",  # web: real but noisy
        "Ana Ficticia",  # mock: invented, always last
    ]


def test_unknown_sources_still_outrank_invented_rows(people):
    """A label we cannot rank may be real; demo filler never is, so the two
    must not tie either."""
    company_id = "c-unknown"
    people.add_people(
        company_id,
        [
            _person(company_id, "Ana Ficticia", source="mock"),
            _person(company_id, "Zoe Futura", source="alguna-fuente-nueva"),
        ],
    )

    assert [p.name for p in people.list_by_company(company_id)] == [
        "Zoe Futura",
        "Ana Ficticia",
    ]


# --- the per-person match must not lose the keys that identify the row ----
def test_enrich_person_keeps_the_ids_the_next_match_needs(people):
    """BUG 2: rebuilding ``details`` dropped apollo_id, so the second match
    fell back to the name-only lookup — which can answer with a different
    person and attribute their data to a real contact."""
    company = _company()
    person = _person(
        company.id,
        "Ana Torres",
        source="web",
        details={"apollo_id": "apollo-123", "source_url": "https://acme.com/equipo"},
    )
    people.add_people(company.id, [person])
    provider = _MatchProvider(
        EmployeeRecord(
            name="Ana Torres",
            title="CX Manager",
            email="ana@acme.com",
            source="apollo",
            raw={"id": "apollo-123"},
        )
    )
    uc = EnrichPerson(_MemCompanies(company), people, provider)

    uc.execute(WS, company.id, person.id)
    uc.execute(WS, company.id, person.id)  # e.g. the user re-consolidates info

    stored = people.get(person.id)
    assert stored.details["apollo_id"] == "apollo-123"
    assert stored.details["source_url"] == "https://acme.com/equipo"
    assert stored.details["enriched"] is True
    assert [c["person_id"] for c in provider.calls] == ["apollo-123", "apollo-123"]


def test_enrich_person_backfills_the_provider_id_on_a_scraped_row(people):
    """A row another channel found has no apollo_id until a match answers with
    one; storing it is what makes the next match precise."""
    company = _company()
    person = _person(
        company.id, "Ana Torres", source="web", details={"source_url": "https://x/1"}
    )
    people.add_people(company.id, [person])
    provider = _MatchProvider(
        EmployeeRecord(name="Ana Torres", source="apollo", raw={"id": "apollo-777"})
    )
    uc = EnrichPerson(_MemCompanies(company), people, provider)

    uc.execute(WS, company.id, person.id)
    uc.execute(WS, company.id, person.id)

    assert people.get(person.id).details["apollo_id"] == "apollo-777"
    assert provider.calls[0]["person_id"] is None  # nothing to key on yet
    assert provider.calls[1]["person_id"] == "apollo-777"  # now it is precise


# --- the censored last name unlocks on match ------------------------------
def test_enrich_person_adopts_the_full_name_the_match_unlocks(people):
    """Apollo's SEARCH censors last names on locked rows, so the roster fills
    with first names ("Alexandra") — confirmed in the user's own DB. The paid
    match answers with the full name; the row must adopt it."""
    company = _company()
    person = _person(company.id, "Alexandra", source="apollo")
    people.add_people(company.id, [person])
    provider = _MatchProvider(
        EmployeeRecord(
            name="Alexandra Villota Paredes",
            title="Chief of Operations",
            source="apollo",
            raw={"id": "apollo-31"},
        )
    )
    uc = EnrichPerson(_MemCompanies(company), people, provider)

    updated = uc.execute(WS, company.id, person.id)

    assert updated.name == "Alexandra Villota Paredes"
    assert people.get(person.id).name == "Alexandra Villota Paredes"


def test_enrich_person_never_renames_to_a_different_person(people):
    """The weak name-fallback match can resolve a homonym; a name that does
    not EXTEND the one on record must not overwrite it — that would staple
    someone else's identity onto a real contact. Accent differences are not
    a different person ("María" → "Maria Fernanda Salazar" is an unlock)."""
    company = _company()
    kevin = _person(company.id, "Kevin", source="apollo")
    maria = _person(company.id, "María", source="apollo")
    people.add_people(company.id, [kevin, maria])

    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(EmployeeRecord(name="John Smith", source="apollo")),
    )
    uc.execute(WS, company.id, kevin.id)
    assert people.get(kevin.id).name == "Kevin"  # homonym rejected

    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(EmployeeRecord(name="Maria Fernanda Salazar", source="apollo")),
    )
    uc.execute(WS, company.id, maria.id)
    assert people.get(maria.id).name == "Maria Fernanda Salazar"


def test_enrich_person_never_adopts_an_invented_name(people):
    """The demo fallback answers every match; even if it ever fabricated a
    fuller name, an invented identity must not overwrite a real row."""
    company = _company()
    person = _person(company.id, "Alexandra", source="apollo")
    people.add_people(company.id, [person])
    provider = _MatchProvider(
        EmployeeRecord(name="Alexandra Ficticia", source="mock")
    )
    uc = EnrichPerson(_MemCompanies(company), people, provider)

    uc.execute(WS, company.id, person.id)

    assert people.get(person.id).name == "Alexandra"


# --- the badge must describe the data the row holds ----------------------
def test_enrich_person_relabels_a_mock_row_filled_with_real_data(people):
    """BUG 3: a placeholder overlaid with a real provider match kept the
    "mock" badge, so the UI and the SQL ranking both lied about it."""
    company = _company()
    person = _person(company.id, "Ana Torres", source="mock")
    people.add_people(company.id, [person])
    provider = _MatchProvider(
        EmployeeRecord(
            name="Ana Torres",
            title="CX Manager",
            email="ana@acme.com",
            source="apollo",
            raw={"id": "apollo-9"},
        )
    )
    uc = EnrichPerson(_MemCompanies(company), people, provider)

    updated = uc.execute(WS, company.id, person.id)

    assert updated.email == "ana@acme.com"
    assert updated.source == "apollo"
    assert people.get(person.id).source == "apollo"


@pytest.mark.parametrize(
    ("row_source", "match_source"),
    [
        ("pipeline", "apollo"),  # a provider must not claim our own finding
        ("supercias", "apollo"),  # nor relabel the official registry
    ],
)
def test_enrich_person_never_downgrades_a_better_source(people, row_source, match_source):
    company = _company()
    person = _person(company.id, "Ana Torres", source=row_source)
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(name="Ana Torres", title="Gerente", source=match_source)
        ),
    )

    updated = uc.execute(WS, company.id, person.id)

    assert updated.title == "Gerente"  # the overlay still happened
    assert people.get(person.id).source == row_source  # the label did not


@pytest.mark.parametrize("row_source", ["web", "apollo", "pipeline"])
def test_enrich_person_ignores_mock_match_on_a_real_row(people, row_source):
    """Demo data (and inferred emails) must never overwrite a real row."""
    company = _company()
    person = _person(company.id, "Ana Torres", source=row_source)
    person.email = "ana@real.com"
    person.title = "Directora"
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Ana Torres", title="Gerente", email="ana.torres@inventado.com",
                email_status="guessed", source="mock",
            )
        ),
    )
    updated = uc.execute(WS, company.id, person.id)
    assert updated.email == "ana@real.com"
    assert updated.title == "Directora"
    assert people.get(person.id).source == row_source


def test_enrich_person_never_adopts_a_guessed_email_from_a_real_provider(people):
    company = _company()
    person = _person(company.id, "Ana Torres", source="apollo")
    person.email = None
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Ana Torres", title="Gerente", email="ana@x.com",
                email_status="guessed", source="apollo",
            )
        ),
    )
    updated = uc.execute(WS, company.id, person.id)
    assert not updated.email
    assert updated.title == "Gerente"


# --- bring_contacts' defensive detour --------------------------------------
class _SpyCompanyEnrich:
    def __init__(self) -> None:
        self.calls = 0

    def execute(self, workspace_id: str, company_id: str) -> None:
        self.calls += 1


def test_bring_contacts_does_not_refresh_a_roster_that_already_exists(people):
    """The detour is still required after the BUG 1 fix: the refresh keeps
    other channels' rows now, but it still regenerates its own from the bulk
    search, which hides the emails this use case pays a credit to reveal."""
    company = _company()
    person = _person(
        company.id,
        "Carla Directora",
        title="Directora de Operaciones",
        seniority="director",
        source="apollo",
    )
    people.add_people(company.id, [person])
    spy = _SpyCompanyEnrich()
    enrich_person = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Carla Directora", email="carla@acme.com", source="apollo"
            )
        ),
    )
    uc = BringCompanyContacts(_MemCompanies(company), people, spy, enrich_person)

    out = uc.execute(WS, company.id)

    assert spy.calls == 0
    assert out.enriched == 1
    assert people.get(person.id).email == "carla@acme.com"


def test_bring_contacts_still_fetches_when_only_other_channels_have_rows(people):
    """The mirror image, and the regression the SuperCías seeding caused: the
    fetch used to be gated on `not roster`, and the seeded representative made
    every registry-promoted roster non-empty — so the one thing the button
    promises (pull the provider roster) silently stopped happening for all of
    them. "Provider never asked" must be judged per-row, not as emptiness."""
    company = _company()
    people.add_people(
        company.id,
        [
            _person(
                company.id,
                "Diaz Torres Santiago Javier",
                title="Gerente General",
                source="supercias",
            )
        ],
    )
    spy = _SpyCompanyEnrich()
    uc = BringCompanyContacts(
        _MemCompanies(company),
        people,
        spy,
        EnrichPerson(_MemCompanies(company), people, _MatchProvider(None)),
    )

    uc.execute(WS, company.id)

    assert spy.calls == 1  # the provider roster was fetched


class _FakeSiteEmails:
    """Stands in for SiteEmailScraper: fixed answer, records the domain."""

    def __init__(self, *emails) -> None:
        self._emails = list(emails)
        self.calls: list[str] = []

    def extract(self, domain: str):
        self.calls.append(domain)
        return list(self._emails)


def test_bring_contacts_stores_site_published_emails_on_the_company(people):
    """Mailboxes the company publishes on its own web are the one email source
    left when Apollo has nothing — they land on the COMPANY (info@ is not a
    person) and the summary says so."""
    from app.application.agents.site_email_scraper import SiteEmail

    company = _company()
    people.add_people(
        company.id,
        [_person(company.id, "Diaz Torres Santiago", title="Gerente", source="supercias")],
    )
    scraper = _FakeSiteEmails(
        SiteEmail(email="info@acme.com", source_url="https://acme.com/contacto"),
        SiteEmail(email="ventas@acme.com", source_url="https://acme.com/contacto"),
    )
    uc = BringCompanyContacts(
        _MemCompanies(company),
        people,
        _SpyCompanyEnrich(),
        EnrichPerson(_MemCompanies(company), people, _MatchProvider(None)),
        site_emails=scraper,
    )

    out = uc.execute(WS, company.id)

    assert scraper.calls == ["acme.com"]
    assert company.firmographics["site_emails"] == [
        {"email": "info@acme.com", "source_url": "https://acme.com/contacto"},
        {"email": "ventas@acme.com", "source_url": "https://acme.com/contacto"},
    ]
    assert "publica 2 correo" in out.message
    # A later crawl that finds nothing (site down) keeps yesterday's finding.
    uc2 = BringCompanyContacts(
        _MemCompanies(company),
        people,
        _SpyCompanyEnrich(),
        EnrichPerson(_MemCompanies(company), people, _MatchProvider(None)),
        site_emails=_FakeSiteEmails(),
    )
    out2 = uc2.execute(WS, company.id)
    assert company.firmographics["site_emails"], "un sitio caído no borra lo hallado"
    assert "publica 2 correo" in out2.message


def test_bring_contacts_surfaces_a_failed_provider_fetch(people):
    """A fetch that errors (e.g. company without a confirmed domain) must say
    so: "1 contactos · 0 con correo" with no explanation reads as the button
    being broken."""
    company = _company()
    people.add_people(
        company.id,
        [_person(company.id, "Diaz Torres Santiago", title="Gerente", source="supercias")],
    )

    class _FailingEnrich:
        def execute(self, workspace_id: str, company_id: str) -> CompanyEnrichOutcome:
            return CompanyEnrichOutcome(
                company=company,
                people_count=0,
                provider="apollo",
                profile_updated=False,
                error="la empresa no tiene dominio web confirmado",
            )

    uc = BringCompanyContacts(
        _MemCompanies(company),
        people,
        _FailingEnrich(),
        EnrichPerson(_MemCompanies(company), people, _MatchProvider(None)),
    )

    out = uc.execute(WS, company.id)

    assert "dominio" in out.message


def test_bring_contacts_targets_beyond_an_email_less_decision_maker(people):
    """`(dms or roster)[:max]` let the registry representative — virtually
    always a decision-maker — hog the whole click on companies whose provider
    roster has no titled decision-makers: one name-only match fired and forty
    provider rows sat unrevealed. Decision-makers go first, the rest fill the
    remaining slots."""
    company = _company()
    rep = _person(
        company.id,
        "Rodriguez Lizalde Jose Luis",
        title="Presidente",
        source="supercias",
    )
    agent = _person(
        company.id,
        "Kathiuska Villacis",
        title="Coordinadora Digital",  # not a decision-maker
        source="apollo",
        details={"apollo_id": "ap1"},
    )
    people.add_people(company.id, [rep, agent])
    provider = _MatchProvider(None)
    spy = _SpyCompanyEnrich()
    uc = BringCompanyContacts(
        _MemCompanies(company),
        people,
        spy,
        EnrichPerson(_MemCompanies(company), people, provider),
    )

    out = uc.execute(WS, company.id)

    assert spy.calls == 0  # a provider row exists: no destructive refetch
    assert out.targeted == 2
    assert {c["name"] for c in provider.calls} == {
        "Rodriguez Lizalde Jose Luis",
        "Kathiuska Villacis",
    }
    # ...and the decision-maker still went first (the cap favors them).
    assert provider.calls[0]["name"] == "Rodriguez Lizalde Jose Luis"


# --- the censored surname derives from free signals ------------------------
def test_refresh_completes_a_censored_name_from_the_rows_own_signals(people):
    """Apollo's bulk search censors the surname but still ships the LinkedIn
    slug and often the email — the roster must land already completed."""
    company = _company()
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(
                name="Alfredo",
                title="Gerente Comercial",
                email="amontoya@promesa.com.ec",
                linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
                source="apollo",
            )
        ),
    )

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Alfredo Montoya"]


def test_refresh_derives_before_deduping_so_channels_collapse(people):
    """A pipeline contact with the full name and a censored provider row for
    the same human must end as ONE row: the derivation runs before the dedupe
    key is computed, so both sides say "Alfredo Montoya"."""
    company = _company(
        key_contacts=[
            KeyContact(name="Alfredo Montoya", title="CEO", email="amontoya@acme.com")
        ]
    )
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(
                name="Alfredo",
                title="Chief Executive Officer",
                linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
                source="apollo",
            )
        ),
    )

    uc.execute(WS, company.id)

    roster = people.list_by_company(company.id)
    assert [p.name for p in roster] == ["Alfredo Montoya"]  # one row, not two
    merged = roster[0]
    assert merged.email == "amontoya@acme.com"  # the pipeline's finding leads
    assert merged.title == "CEO"
    # ...and the provider's slug backfilled the blank the pipeline left.
    assert merged.linkedin_url == "https://linkedin.com/in/alfredo-montoya-9a8b"


def test_refresh_never_derives_a_surname_from_an_invented_mock_email(people):
    """The demo fallback invents an email for every name; deriving a surname
    from it would launder the invention into the person's identity."""
    company = _company()
    uc = EnrichCompanyProfile(
        _MemCompanies(company),
        people,
        _RosterProvider(
            EmployeeRecord(name="Alfredo", email="amontoya@acme.com", source="mock")
        ),
    )

    uc.execute(WS, company.id)

    assert [p.name for p in people.list_by_company(company.id)] == ["Alfredo"]


def test_enrich_person_derives_the_surname_when_the_match_does_not_extend(
    people,
):
    """A locked row's match can answer with the SAME censored name; the
    LinkedIn slug the match ships is then the free unlock."""
    company = _company()
    person = _person(company.id, "Alfredo", source="apollo")
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Alfredo",  # still censored — no extension to adopt
                linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
                email="amontoya@promesa.com.ec",
                source="apollo",
            )
        ),
    )

    updated = uc.execute(WS, company.id, person.id)

    assert updated.name == "Alfredo Montoya"
    assert people.get(person.id).name == "Alfredo Montoya"


def test_enrich_person_prefers_the_matchs_own_full_name_over_derivation(people):
    """When the paid match DOES unlock the real name, that answer wins even if
    the free signals would have spelled the surname differently."""
    company = _company()
    person = _person(company.id, "Alfredo", source="apollo")
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(
            EmployeeRecord(
                name="Alfredo Montoya Vera",
                linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
                source="apollo",
            )
        ),
    )

    uc.execute(WS, company.id, person.id)

    assert people.get(person.id).name == "Alfredo Montoya Vera"


def test_enrich_person_never_derives_on_a_mock_row(people):
    """A row whose only data origin is mock has an INVENTED email; completing
    its name from that email would whitewash the invention."""
    company = _company()
    person = _person(
        company.id, "Alfredo", email="amontoya@acme.com", source="mock"
    )
    people.add_people(company.id, [person])
    uc = EnrichPerson(
        _MemCompanies(company),
        people,
        _MatchProvider(EmployeeRecord(name="Alfredo", source="mock")),
    )

    uc.execute(WS, company.id, person.id)

    assert people.get(person.id).name == "Alfredo"


# --- the backfill script over already-stored rows --------------------------
def test_backfill_completes_stored_names_and_is_idempotent():
    """Rows enriched before the derivation existed keep one-token names; the
    backfill completes them from stored signals, skips mock and signal-less
    rows, and a second run changes nothing (real repo, in-memory DB)."""
    from scripts.backfill_person_names import backfill_names

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    repo = SqlCompanyPersonRepository(session_factory)

    derivable = _person(
        "c1",
        "Alfredo",
        email="amontoya@promesa.com.ec",
        linkedin_url="https://linkedin.com/in/alfredo-montoya-9a8b",
        source="apollo",
    )
    contradictory = _person(
        "c1",
        "Ana",
        email="abaquerizo@promesa.com.ec",
        linkedin_url="https://linkedin.com/in/ana-torres-1a2b3c",
        source="apollo",
    )
    signal_less = _person("c1", "Kevin", source="apollo")
    mock_row = _person("c1", "Mario", email="mmock@acme.com", source="mock")
    complete = _person("c2", "Rosa Oficial", email="roficial@acme.com", source="web")
    repo.add_people("c1", [derivable, contradictory, signal_less, mock_row])
    repo.add_people("c2", [complete])

    counts = backfill_names(session_factory, repo)

    assert counts["revisadas"] == 3  # mock and the complete name never count
    assert counts["via_linkedin"] == 1
    assert counts["via_email"] == 0
    assert counts["sin_senal"] == 1
    assert counts["contradictorias"] == 1
    assert repo.get(derivable.id).name == "Alfredo Montoya"
    assert repo.get(contradictory.id).name == "Ana"  # refused, not guessed
    assert repo.get(mock_row.id).name == "Mario"
    assert repo.get(complete.id).name == "Rosa Oficial"

    # Second run: the completed row now has 2 tokens and drops out entirely.
    counts2 = backfill_names(session_factory, repo)
    assert counts2["revisadas"] == 2
    assert counts2["via_linkedin"] == counts2["via_email"] == 0
    assert repo.get(derivable.id).name == "Alfredo Montoya"
