"""Integration test: deep per-person enrichment fills job history + socials."""
from __future__ import annotations

from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import TargetCompany


def test_enrich_person_fills_history(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    company = TargetCompany(
        workspace_id=container.default_workspace_id,
        domain="people-enrich.com",
        name="People Enrich SA",
    )
    container.target_companies_repo.add(company)
    person = CompanyPerson(
        workspace_id=container.default_workspace_id,
        company_id=company.id,
        name="María García",
        title="Analista",
        source="mock",  # demo rows may still be filled with demo data
    )
    container.company_people_repo.replace_for_company(company.id, [person])

    # Before: no job history.
    before = client.get(f"/api/companies/{company.id}/people").json()
    assert before["items"][0]["employment_history"] == []

    # Enrich that person (test env → deterministic demo profile).
    r = client.post(f"/api/companies/{company.id}/people/{person.id}/enrich")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["headline"]
    assert len(body["employment_history"]) >= 1
    assert body["employment_history"][0]["current"] is True

    # Persisted on the roster.
    after = client.get(f"/api/companies/{company.id}/people").json()
    enriched = next(p for p in after["items"] if p["id"] == person.id)
    assert len(enriched["employment_history"]) >= 1


def test_enrich_person_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-pe", domain="ajena-pe.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    person = CompanyPerson(
        workspace_id="ws-foreign-pe", company_id=foreign.id, name="X"
    )
    app.state.container.company_people_repo.replace_for_company(foreign.id, [person])
    assert (
        client.post(f"/api/companies/{foreign.id}/people/{person.id}/enrich").status_code
        == 404
    )
