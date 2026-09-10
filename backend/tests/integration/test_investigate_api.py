"""Integration test: the one-click /investigate endpoint runs the scraping
agents and persists the result + evidence fields."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def test_investigate_endpoint_runs_and_persists(_live_app, client):
    app, _c = _live_app
    company = TargetCompany(
        workspace_id=app.state.container.default_workspace_id,
        domain="investiga-demo.com",
        name="Investiga Demo",
        industry="Banca",
        employee_count=600,
        tech_category="competitor",
        technologies=["Five9"],
    )
    app.state.container.target_companies_repo.add(company)

    r = client.post(f"/api/companies/{company.id}/investigate")
    assert r.status_code == 200, r.text
    body = r.json()
    # Signals detected (test env FakeLLM → fallback infers from competitor tech).
    assert body["signals_checked_at"] is not None
    assert len(body["buy_signals"]) >= 1
    # Evidence fields are present and JSON-serializable (web_intel off in tests).
    assert "research_evidence" in body and isinstance(body["research_evidence"], list)
    assert "evidence_collected_at" in body

    # Persisted across reads.
    again = client.get(f"/api/companies/{company.id}").json()
    assert again["signals_checked_at"] is not None
    assert again["signal_score"] == body["signal_score"]
    assert again["research_evidence"] == body["research_evidence"]


def test_investigate_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-inv", domain="ajena-inv.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    assert client.post(f"/api/companies/{foreign.id}/investigate").status_code == 404
