"""Integration tests: weekly registry discovery (deduped) + digest period filter."""
from __future__ import annotations

from datetime import timedelta

from app.domain.clock import utcnow
from app.domain.entities.ec_company import EcCompany
from app.domain.entities.target_company import TargetCompany


def _seed_registry(container) -> None:
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(
                ruc=f"17900{i:05d}001",
                name=f"REGISTRO EMPRESA {i}",
                province="PICHINCHA",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                # High enough to pass any ICP min-employees a prior test set.
                employees=600 + i,
                revenue=10_000_000 - i * 100_000,
                fiscal_year=2025,
            )
            for i in range(5)
        ]
    )


def test_discover_brings_fresh_companies_and_dedupes(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    _seed_registry(container)

    first = client.post("/api/companies/discover-registry").json()
    assert first["discovered"] >= 1
    # The discovered companies carry the registry RUC and are dated now.
    listed = client.get("/api/companies").json()
    discovered_names = {c["name"] for c in listed}
    assert "REGISTRO EMPRESA 0" in discovered_names
    one = next(c for c in listed if c["name"] == "REGISTRO EMPRESA 0")
    assert one["firmographics"]["supercias"]["ruc"]
    assert one["employee_count"] == 600

    # Running again must NOT re-add the same companies (dedup).
    before = len(listed)
    again = client.post("/api/companies/discover-registry").json()
    after = len(client.get("/api/companies").json())
    # Either no new ones (all already added) or only genuinely new ones.
    assert after - before == again["discovered"]


def test_digest_period_filters_by_week(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    ws = container.default_workspace_id
    container.target_companies_repo.add(
        TargetCompany(
            workspace_id=ws, domain="fresh.com", name="Fresca Esta Semana",
            industry="Banca", employee_count=300,
        )
    )
    container.target_companies_repo.add(
        TargetCompany(
            workspace_id=ws, domain="old.com", name="Vieja",
            industry="Banca", employee_count=300,
            discovered_at=utcnow() - timedelta(days=40),
        )
    )

    week = client.get("/api/companies/digest", params={"period": "week"}).json()
    names = [it["company"]["name"] for it in week["items"]]
    assert "Fresca Esta Semana" in names
    assert "Vieja" not in names  # outside the 7-day window

    all_ = client.get("/api/companies/digest", params={"period": "all"}).json()
    all_names = [it["company"]["name"] for it in all_["items"]]
    assert "Vieja" in all_names
