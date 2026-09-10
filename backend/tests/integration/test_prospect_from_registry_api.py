"""Integration test: promote a SuperCías company into a prospect + employees."""
from __future__ import annotations

from app.domain.entities.ec_company import EcCompany


def _seed_ec(container) -> EcCompany:
    company = EcCompany(
        ruc="1790012345001",
        name="SOFTWARE ANDINO SA",
        province="PICHINCHA",
        activity="PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA.",
        fiscal_year=2025,
        revenue=1_200_000.0,
        net_profit=210_000.0,
        employees=45,
    )
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many([company])
    return company


def test_prospect_with_explicit_domain_creates_account_with_employees(_live_app, client):
    app, _c = _live_app
    _seed_ec(app.state.container)

    # Explicit domain skips the (network) auto-detection; ".example" never
    # resolves so the tech-detect step fast-fails. Test env uses the fallback
    # enrichment provider → a deterministic demo roster.
    r = client.post(
        "/api/companies/from-registry/1790012345001",
        json={"domain": "softwareandino.example"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["needs_domain"] is False
    assert body["domain"] == "softwareandino.example"
    assert body["employees_found"] > 0
    assert body["company"] is not None

    company = body["company"]
    # Registry data carried onto the prospect.
    assert company["name"] == "SOFTWARE ANDINO SA"
    assert company["employee_count"] > 0  # set from registry, may be refreshed by enrich
    assert company["industry"].startswith("PROGRAMACIÓN")
    # The official SuperCías figures are preserved even if enrich overwrites.
    assert company["firmographics"]["supercias"]["ruc"] == "1790012345001"
    assert company["firmographics"]["supercias"]["employees"] == 45

    # The roster is now reachable through the company detail endpoint.
    people = client.get(f"/api/companies/{company['id']}/people").json()
    assert people["total"] == body["employees_found"]


def test_prospect_unknown_ruc_is_404(_live_app, client):
    app, _c = _live_app
    _seed_ec(app.state.container)
    r = client.post("/api/companies/from-registry/0000000000000", json={"domain": "x.com"})
    assert r.status_code == 404
