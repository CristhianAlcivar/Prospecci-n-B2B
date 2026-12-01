"""Forecast and goals API (year 2031 keeps it clear of the seeded data)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from app.domain.entities.sales_project import SalesProject
from app.domain.entities.target_company import TargetCompany
from app.domain.value_objects.identifiers import new_id


def _company(app) -> TargetCompany:
    c = TargetCompany(
        workspace_id=app.state.container.default_workspace_id,
        domain=f"{new_id()[:10]}.com",
        name="Forecast SA",
    )
    app.state.container.target_companies_repo.add(c)
    return c


def test_targets_and_forecast_roundtrip(_live_app, client):
    app, _ = _live_app
    owner = f"Vendedor {new_id()[:6]}"
    company = _company(app)

    r = client.put("/api/sales/targets", json={"owner": owner, "year": 2031, "month": 3, "amount": 50000})
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 50000
    # upsert replaces
    client.put("/api/sales/targets", json={"owner": owner, "year": 2031, "month": 3, "amount": 60000})
    targets = [t for t in client.get("/api/sales/targets?year=2031").json() if t["owner"] == owner]
    assert [t["amount"] for t in targets] == [60000]

    # an open project with a manual probability, created through the API
    r = client.post(
        f"/api/companies/{company.id}/projects",
        json={"name": "Renovación", "status": "propuesta", "amount": 30000,
              "expected_close_date": "2031-03-20", "owner": owner, "probability": 60},
    )
    assert r.status_code == 201, r.text
    assert (r.json()["probability"], r.json()["win_probability"]) == (60, 60)
    # a won one, closed in March 2031
    app.state.container.sales_projects_repo.add(
        SalesProject(
            workspace_id=company.workspace_id, company_id=company.id, name="Licencias",
            status="ganado", amount=20000, owner=owner,
            closed_at=datetime(2031, 3, 5, 15, tzinfo=timezone.utc),
        )
    )

    body = client.get("/api/sales/forecast?period=2031-Q1").json()
    assert body["period"]["key"] == "2031-Q1" and body["period"]["previous"] == "2030-Q4"
    line = next(o for o in body["owners"] if o["owner"] == owner)
    assert line["target"] == 60000
    assert line["won"] == 20000
    assert line["weighted"] == 18000
    assert line["forecast"] == 38000
    assert round(line["attainment"], 4) == round(20000 / 60000, 4)
    assert any(d["name"] == "Renovación" and d["company_name"] == "Forecast SA" for d in body["deals"])
    assert body["default_probabilities"]["negociacion"] == 70

    # amount 0 removes the goal
    r = client.put("/api/sales/targets", json={"owner": owner, "year": 2031, "month": 3, "amount": 0})
    assert r.status_code == 200 and r.json() is None
    assert not [t for t in client.get("/api/sales/targets?year=2031").json() if t["owner"] == owner]


def test_forecast_validation(client):
    assert client.get("/api/sales/forecast?period=2031-13").status_code == 422
    assert client.get("/api/sales/forecast").status_code == 200  # current month
    r = client.put("/api/sales/targets", json={"owner": "X", "year": 2031, "month": 3, "amount": -5})
    assert r.status_code == 422


def test_project_probability_validation(_live_app, client):
    app, _ = _live_app
    company = _company(app)
    r = client.post(f"/api/companies/{company.id}/projects", json={"name": "P", "probability": 150})
    assert r.status_code == 422
    pid = client.post(f"/api/companies/{company.id}/projects", json={"name": "P", "status": "negociacion"}).json()["id"]
    assert client.patch(f"/api/sales/projects/{pid}", json={"probability": 25}).json()["win_probability"] == 25
    assert client.patch(f"/api/sales/projects/{pid}", json={"probability": None}).json()["win_probability"] == 70


def test_non_admin_cannot_set_targets(client, anon_client):
    email = f"vend-{new_id()[:6]}@test.local"
    r0 = client.post("/api/auth/users", json={"email": email, "full_name": "Vendedora", "password": "pass-12345678", "role": "sales"})
    assert r0.status_code == 201, r0.text
    token = anon_client.post("/api/auth/login", json={"email": email, "password": "pass-12345678"}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    r = anon_client.put("/api/sales/targets", json={"owner": "X", "year": 2031, "month": 1, "amount": 1}, headers=h)
    assert r.status_code == 403
    assert anon_client.get("/api/sales/forecast?period=2031", headers=h).status_code == 200
