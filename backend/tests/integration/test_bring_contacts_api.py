"""Integration tests: the Contactos tab shows roster decision-makers, and the
one-click 'bring contacts' reveals their emails."""
from __future__ import annotations

from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import TargetCompany


def _company(container) -> TargetCompany:
    company = TargetCompany(
        workspace_id=container.default_workspace_id,
        domain="contacts-demo.com",
        name="Contacts Demo",
    )
    container.target_companies_repo.add(company)
    return company


def test_contacts_come_from_roster_decision_makers(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    company = _company(container)
    container.company_people_repo.replace_for_company(
        company.id,
        [
            CompanyPerson(
                workspace_id=container.default_workspace_id,
                company_id=company.id,
                name="Ana CEO",
                title="CEO",
                seniority="c_suite",
                source="apollo",
            ),
            CompanyPerson(
                workspace_id=container.default_workspace_id,
                company_id=company.id,
                name="Beto Pasante",
                title="Pasante",
                source="apollo",
            ),
        ],
    )

    # key_contacts is empty, but the Contactos tab must NOT be empty: it shows
    # the decision-maker(s) from the roster.
    contacts = client.get(f"/api/companies/{company.id}/contacts").json()
    names = [c["name"] for c in contacts]
    assert "Ana CEO" in names  # decision-maker surfaced
    assert "Beto Pasante" not in names  # non-decision-maker filtered out
    assert contacts[0]["person_id"] is not None


def test_bring_contacts_reveals_emails(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    company = _company(container)
    container.company_people_repo.replace_for_company(
        company.id,
        [
            CompanyPerson(
                workspace_id=container.default_workspace_id,
                company_id=company.id,
                name="Carla Directora",
                title="Directora de Operaciones",
                seniority="director",
                source="apollo",
            )
        ],
    )

    r = client.post(f"/api/companies/{company.id}/contacts/bring")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["decision_makers"] >= 1
    # Test env uses the fallback provider: it must NOT invent an email, and
    # a demo answer is never counted as a revealed contact.
    assert body["enriched"] == 0

    contacts = client.get(f"/api/companies/{company.id}/contacts").json()
    carla = next(c for c in contacts if c["name"] == "Carla Directora")
    assert not carla["email"]


def test_contacts_expose_the_company_switchboard_for_direct_line_less_rows(
    _live_app, client
):
    """The registry rep has no direct line and no email — but SuperCías files
    the company phone, and hiding it left the contact unreachable ("NO ME TRAE
    numeros"). It travels as company_phone, never as the person's phone."""
    app, _c = _live_app
    container = app.state.container
    company = _company(container)
    container.company_people_repo.replace_for_company(
        company.id,
        [
            CompanyPerson(
                workspace_id=container.default_workspace_id,
                company_id=company.id,
                name="Hurtado Mejia Ana Gabriela",
                title="Gerente General",
                source="supercias",
                details={"company_phone": "+59342598100", "ruc": "099x"},
            )
        ],
    )

    contacts = client.get(f"/api/companies/{company.id}/contacts").json()

    rep = next(c for c in contacts if c["name"] == "Hurtado Mejia Ana Gabriela")
    assert rep["phone"] is None  # the switchboard is NOT her direct line
    assert rep["company_phone"] == "+59342598100"


def test_contacts_tab_keeps_revealed_emails_alongside_the_registry_rep(_live_app, client):
    """Regression: the SuperCías representative is virtually always a
    decision-maker, and under `dms or roster` that one email-less registry row
    collapsed the tab and hid the emails already revealed (and paid for) on
    non-titled roster rows."""
    app, _c = _live_app
    container = app.state.container
    company = _company(container)
    ws = container.default_workspace_id
    container.company_people_repo.replace_for_company(
        company.id,
        [
            CompanyPerson(
                workspace_id=ws,
                company_id=company.id,
                name="Rodriguez Lizalde Jose Luis",
                title="Presidente",
                source="supercias",
            ),
            CompanyPerson(
                workspace_id=ws,
                company_id=company.id,
                name="Kathiuska Villacis",
                title="Coordinadora Digital",  # not a decision-maker
                email="villacisk@contacts-demo.com",
                source="apollo",
            ),
            CompanyPerson(
                workspace_id=ws,
                company_id=company.id,
                name="Beto Pasante",
                title="Pasante",  # no title match AND no channel: stays out
                source="apollo",
            ),
        ],
    )

    contacts = client.get(f"/api/companies/{company.id}/contacts").json()

    names = [c["name"] for c in contacts]
    assert "Rodriguez Lizalde Jose Luis" in names  # the decision-maker
    assert "Kathiuska Villacis" in names  # the revealed email stays visible
    assert "Beto Pasante" not in names
    assert contacts[0]["email"]  # ...and emails still sort first


def test_bring_contacts_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-bc", domain="ajena-bc.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    assert client.post(f"/api/companies/{foreign.id}/contacts/bring").status_code == 404
