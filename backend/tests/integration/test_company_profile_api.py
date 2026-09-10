"""Integration tests for the Apollo-style company detail endpoints
(people / contacts / enrich)."""
from __future__ import annotations

from app.domain.entities.target_company import KeyContact, TargetCompany


def _add_company(container, **kwargs) -> TargetCompany:
    company = TargetCompany(
        workspace_id=container.default_workspace_id,
        domain=kwargs.pop("domain", "ficha-demo.com"),
        name=kwargs.pop("name", "Ficha Demo"),
        **kwargs,
    )
    container.target_companies_repo.add(company)
    return company


def test_enrich_then_people_and_contacts(_live_app, client):
    app, _c = _live_app
    company = _add_company(
        app.state.container,
        domain="enrich-me.com",
        name="Enrich Me",
        key_contacts=[KeyContact(name="Carla Ruiz", title="Directora de CX")],
    )

    # Without APOLLO_API_KEY (and FakeLLM) the fallback fills a demo profile.
    r = client.post(f"/api/companies/{company.id}/enrich")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["error"] is None
    assert body["provider"] == "mock"
    assert body["people_count"] > 0
    assert body["company"]["annual_revenue"]
    assert body["company"]["employee_count"]
    assert body["company"]["enrichment_source"] == "mock"
    assert body["company"]["people_count"] == body["people_count"]

    # People tab: roster persisted, key contact first (source=pipeline).
    people = client.get(f"/api/companies/{company.id}/people")
    assert people.status_code == 200
    roster = people.json()
    assert roster["total"] == body["people_count"]
    assert roster["items"][0]["name"] == "Carla Ruiz"
    assert roster["items"][0]["source"] == "pipeline"
    assert all(p["source"] in ("pipeline", "mock") for p in roster["items"])

    # Contacts tab: the key contact is listed.
    contacts = client.get(f"/api/companies/{company.id}/contacts")
    assert contacts.status_code == 200
    names = [c["name"] for c in contacts.json()]
    assert "Carla Ruiz" in names

    # Detail now reports the roster size.
    detail = client.get(f"/api/companies/{company.id}").json()
    assert detail["people_count"] == body["people_count"]


def test_company_profile_endpoints_are_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-profile",
        domain="ajena-ficha.com",
        name="Ajena Ficha",
    )
    app.state.container.target_companies_repo.add(foreign)

    assert client.get(f"/api/companies/{foreign.id}/people").status_code == 404
    assert client.get(f"/api/companies/{foreign.id}/contacts").status_code == 404
    assert client.post(f"/api/companies/{foreign.id}/enrich").status_code == 404
