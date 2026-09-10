"""Integration test for the account outreach endpoint."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def test_generate_outreach_fills_three_formats(_live_app, client):
    app, _c = _live_app
    company = TargetCompany(
        workspace_id=app.state.container.default_workspace_id,
        domain="outreach-demo.com",
        name="Outreach Demo",
        industry="Logística",
        tech_category="competitor",
        technologies=["Five9"],
    )
    app.state.container.target_companies_repo.add(company)

    r = client.post(f"/api/companies/{company.id}/outreach")
    assert r.status_code == 200, r.text
    body = r.json()

    outreach = body["outreach"]
    assert outreach["email_subject"]
    assert outreach["email_body"]
    assert outreach["linkedin"]
    assert outreach["call_script"]
    assert body["outreach_generated_at"] is not None
    # The brief was auto-filled to ground the messages.
    assert body["pain_hypothesis"]

    # Persisted: a fresh GET still has the outreach.
    again = client.get(f"/api/companies/{company.id}").json()
    assert again["outreach"]["email_subject"] == outreach["email_subject"]


def test_outreach_is_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-outreach", domain="ajena-out.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    assert client.post(f"/api/companies/{foreign.id}/outreach").status_code == 404
