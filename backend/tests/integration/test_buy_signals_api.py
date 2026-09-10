"""Integration test: buy-signal detection replaces the scoring proxy."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def test_signals_endpoint_sets_real_signal_score(_live_app, client):
    app, _c = _live_app
    company = TargetCompany(
        workspace_id=app.state.container.default_workspace_id,
        domain="signals-demo.com",
        name="Signals Demo",
        industry="Banca",
        employee_count=600,
        tech_category="competitor",
        technologies=["Five9"],
    )
    app.state.container.target_companies_repo.add(company)

    # Before: señales is the technographic proxy.
    before = client.get(f"/api/companies/{company.id}").json()
    assert before["signals_checked_at"] is None
    proxy_signals = before["account_breakdown"]["senales"]

    # Detect (test env FakeLLM → fallback infers from competitor tech).
    r = client.post(f"/api/companies/{company.id}/signals")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["signals_checked_at"] is not None
    assert body["signal_score"] is not None
    assert len(body["buy_signals"]) >= 1
    assert body["buy_signals"][0]["category"] == "transformacion"
    # The breakdown now reflects the real (detected) signal score.
    assert body["account_breakdown"]["senales"] == body["signal_score"]

    # Persisted across reads, and the band keeps using the real score.
    again = client.get(f"/api/companies/{company.id}").json()
    assert again["signal_score"] == body["signal_score"]
    assert again["account_breakdown"]["senales"] == body["signal_score"]


def test_signals_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(
        workspace_id="ws-foreign-signals", domain="ajena-sig.com", name="Ajena"
    )
    app.state.container.target_companies_repo.add(foreign)
    assert client.post(f"/api/companies/{foreign.id}/signals").status_code == 404
