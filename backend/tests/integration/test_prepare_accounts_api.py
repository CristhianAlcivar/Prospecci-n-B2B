"""Integration tests for weekly account preparation + band-up novelties."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def test_prepare_generates_briefs_and_snapshots_band(_live_app, client):
    app, _c = _live_app
    repo = app.state.container.default_workspace_id
    ws = repo
    company = TargetCompany(
        workspace_id=ws,
        domain="prepare-demo.com",
        name="Prepare Demo",
        industry="Banca",
        employee_count=400,
        tech_category="competitor",
    )
    app.state.container.target_companies_repo.add(company)

    r = client.post("/api/companies/prepare")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["briefs_generated"] >= 1
    assert body["considered"] >= 1

    # The account now has a brief and a band snapshot.
    detail = client.get(f"/api/companies/{company.id}").json()
    assert detail["pain_hypothesis"] is not None  # brief filled
    assert detail["last_band"] in ("A+", "A", "B", "C")


def test_band_upgrade_is_flagged_in_digest(_live_app, client):
    app, _c = _live_app
    ws = app.state.container.default_workspace_id
    repo = app.state.container.target_companies_repo
    # Seed an account whose stored band is artificially low (C) but whose real
    # band scores higher → preparing/digest should detect the upgrade.
    company = TargetCompany(
        workspace_id=ws,
        domain="upgrade-demo.com",
        name="Upgrade Demo",
        industry="Seguros",
        employee_count=1500,
        tech_category="competitor",
        fit_score=90,
        last_band="C",  # stale snapshot
    )
    repo.add(company)

    digest = client.get("/api/companies/digest").json()
    item = next(it for it in digest["items"] if it["company"]["name"] == "Upgrade Demo")
    assert item["company"]["account_band"] == "A+"
    assert item["band_up"] is True  # A+ > C

    # After preparing, the snapshot catches up → no longer flagged as new upgrade.
    client.post("/api/companies/prepare")
    digest2 = client.get("/api/companies/digest").json()
    item2 = next(it for it in digest2["items"] if it["company"]["name"] == "Upgrade Demo")
    assert item2["band_up"] is False
