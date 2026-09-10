"""Integration tests for the company-qualification pipeline API."""
from __future__ import annotations


def test_run_pipeline_without_apollo_completes_gracefully(client):
    r = client.post("/api/companies/pipeline/run")
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["workflow"] == "CompanyQualificationGraph"
    assert run["status"] == "completed"  # graceful, not failed
    assert len(run["nodes"]) == 6  # every stage tracked (incl. research_companies)
    stats = run["stats"]
    assert stats["companies"] == 0
    assert "APOLLO_API_KEY" in (stats["error"] or "")


def test_companies_list_is_empty_without_discovery(client):
    r = client.get("/api/companies")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_interest_filter_get_and_save(client):
    # Seeded on boot, so GET returns the default enabled filter.
    got = client.get("/api/companies/interest-filter")
    assert got.status_code == 200
    assert got.json()["enabled"] is True

    payload = {
        "name": "Mi filtro CX",
        "titles": ["Head of CX", "Contact Center Director"],
        "seniorities": ["director", "vp"],
        "industries": ["Banking"],
        "org_locations": ["Spain"],
        "employee_ranges": ["201,500"],
        "keywords": "genesys five9 contact center",
        "enabled": True,
    }
    saved = client.put("/api/companies/interest-filter", json=payload)
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["name"] == "Mi filtro CX"
    assert body["titles"] == payload["titles"]

    # Persisted: a fresh GET reflects the change (no duplicate row).
    again = client.get("/api/companies/interest-filter").json()
    assert again["keywords"] == "genesys five9 contact center"


def test_company_by_id_is_isolated_per_workspace(_live_app, client):
    from app.domain.entities.target_company import TargetCompany

    app, _c = _live_app
    container = app.state.container
    foreign = TargetCompany(
        workspace_id="ws-foreign-companies",
        domain="ajena.com",
        name="Empresa Ajena",
        tech_category="competitor",
        qualification_score=80,
        status="qualified",
    )
    container.target_companies_repo.add(foreign)

    # The admin (default workspace) must not reach it by id.
    assert client.get(f"/api/companies/{foreign.id}").status_code == 404
    # Nor see it in their own listing.
    assert foreign.id not in [c["id"] for c in client.get("/api/companies").json()]
