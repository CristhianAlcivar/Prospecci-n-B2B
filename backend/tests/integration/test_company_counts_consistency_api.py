"""The listing, the ficha and the priorities digest must tell the same story
about an account: the same people/decision-maker counts (from the
``company_people`` roster, not only the legacy key contacts) and the same
A+/A/B/C band and score (real buy signals included)."""
from __future__ import annotations

import pytest

from app.domain.clock import utcnow
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import KeyContact, TargetCompany


def _seed_roster_company(container, ws: str, name: str) -> TargetCompany:
    company = container.target_companies_repo.add(
        TargetCompany(
            workspace_id=ws,
            domain=f"{name.lower().replace(' ', '-')}.ec",
            name=name,
            industry="Banca",
            employee_count=1200,
            tech_category="none",
            key_contacts=[
                # Already on the roster (same person, other casing): no double count.
                KeyContact(name="ana gerente", title="Gerente General"),
                # Legacy-only decision-maker: still listed by the Contactos tab.
                KeyContact(name="Luis Legado", title="Head of CX"),
            ],
        )
    )
    mk = lambda **kw: CompanyPerson(workspace_id=ws, company_id=company.id, source="apollo", **kw)  # noqa: E731
    container.company_people_repo.add_people(
        company.id,
        [
            mk(name="Ana Gerente", title="Gerente General"),
            mk(name="Beto Director", title="Director de Operaciones"),
            mk(name="Carla Analista", title="Analista", email="carla@x.ec"),
            mk(name="Dario Asistente", title="Asistente"),
        ],
    )
    return company


@pytest.fixture()
def no_per_company_roster(_live_app, monkeypatch):
    """List views must load every roster in ONE batched query: the
    per-company lookup is made to blow up while they run."""
    app, _c = _live_app
    people = app.state.container.company_people_repo

    def _boom(company_id):  # pragma: no cover - only hit on regression
        raise AssertionError("N+1: list_by_company called from a list view")

    monkeypatch.setattr(people, "list_by_company", _boom)
    monkeypatch.setattr(people, "count_by_company", _boom)


def test_listing_and_digest_count_roster_people_like_the_ficha(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    ws = container.default_workspace_id
    company = _seed_roster_company(container, ws, "Conteos Roster")

    detail = client.get(f"/api/companies/{company.id}").json()
    contacts = client.get(f"/api/companies/{company.id}/contacts").json()
    people = client.get(f"/api/companies/{company.id}/people").json()

    # Roster: 4 people. Contactos tab: 2 DMs + Carla (has email) + Luis (legacy).
    assert people["total"] == 4
    assert len(contacts) == 4
    assert detail["people_count"] == 4
    assert detail["contact_count"] == len(contacts)
    # Ana + Beto on the roster, Luis legacy-only (Ana's key contact is the same person).
    assert detail["decision_maker_count"] == 3

    listed = client.get("/api/companies", params={"search": "Conteos Roster"}).json()
    row = next(c for c in listed if c["id"] == company.id)
    assert row["people_count"] == 4
    assert row["contact_count"] == len(contacts)
    assert row["decision_maker_count"] == 3

    digest = client.get("/api/companies/digest", params={"limit": 100}).json()
    item = next(it for it in digest["items"] if it["company"]["id"] == company.id)
    assert item["decision_makers"] == 3
    assert item["company"]["people_count"] == 4
    assert item["company"]["contact_count"] == len(contacts)


def test_list_views_load_rosters_in_one_query(_live_app, client, no_per_company_roster):
    app, _c = _live_app
    container = app.state.container
    _seed_roster_company(container, container.default_workspace_id, "Conteos Lote")

    assert client.get("/api/companies").status_code == 200
    assert client.get("/api/companies/digest", params={"limit": 100}).status_code == 200


def test_band_and_score_are_identical_on_every_screen(_live_app, client):
    """Real buy signals were checked and found NOTHING (0 points): every
    screen must use them instead of the optimistic technographic proxy — the
    digest used to ignore them and show A+ where the listing showed A."""
    app, _c = _live_app
    container = app.state.container
    ws = container.default_workspace_id
    company = container.target_companies_repo.add(
        TargetCompany(
            workspace_id=ws,
            domain="banda-unica.ec",
            name="Banda Unica",
            industry="Banca",
            employee_count=1500,
            tech_category="competitor",
            fit_score=90,  # proxy would add 18 + 6 = 24 signal points
            signal_score=0,
            signals_checked_at=utcnow(),
        )
    )
    # ICP 40 + tamaño 20 + señales reales 0 + tecnología 10.
    expected = (70, "A")

    detail = client.get(f"/api/companies/{company.id}").json()
    listed = client.get("/api/companies", params={"search": "Banda Unica"}).json()
    row = next(c for c in listed if c["id"] == company.id)
    digest = client.get("/api/companies/digest", params={"limit": 100}).json()
    item = next(it for it in digest["items"] if it["company"]["id"] == company.id)

    for view in (detail, row, item["company"]):
        assert (view["account_score"], view["account_band"]) == expected
        assert view["account_breakdown"]["senales"] == 0
