"""Integration tests for the account brief endpoint (score + hypothesis)."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def _add(container, **kw) -> TargetCompany:
    company = TargetCompany(
        workspace_id=container.default_workspace_id,
        domain=kw.pop("domain", "brief-demo.com"),
        name=kw.pop("name", "Brief Demo"),
        **kw,
    )
    container.target_companies_repo.add(company)
    return company


def test_company_out_exposes_account_band(_live_app, client):
    app, _c = _live_app
    company = _add(
        app.state.container,
        domain="band-demo.com",
        name="Band Demo",
        industry="Seguros",
        employee_count=800,
        tech_category="competitor",
        fit_score=85,
    )
    body = client.get(f"/api/companies/{company.id}").json()
    # Score is computed on read (no brief needed yet).
    assert body["account_band"] == "A+"
    assert body["account_score"] >= 85
    assert body["account_breakdown"]["perfil_icp"] == 40
    # Hypothesis not generated yet.
    assert body["pain_hypothesis"] is None
    assert body["brief_generated_at"] is None


def test_generate_brief_fills_hypothesis(_live_app, client):
    app, _c = _live_app
    company = _add(
        app.state.container,
        domain="hyp-demo.com",
        name="Hyp Demo",
        industry="Logística",
        employee_count=300,
        tech_category="competitor",
        technologies=["Five9"],
    )
    r = client.post(f"/api/companies/{company.id}/brief")
    assert r.status_code == 200, r.text
    body = r.json()
    # Test env uses FakeLLM → the consultative template fills a usable brief.
    assert body["pain_hypothesis"]
    assert body["value_hypothesis"]
    assert len(body["discovery_questions"]) == 3
    assert body["brief_generated_at"] is not None
    assert body["account_band"] in ("A+", "A", "B", "C")

    # Persisted: a fresh GET still has the hypothesis.
    again = client.get(f"/api/companies/{company.id}").json()
    assert again["pain_hypothesis"] == body["pain_hypothesis"]


def test_brief_is_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-brief", domain="ajena-brief.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    assert client.post(f"/api/companies/{foreign.id}/brief").status_code == 404
