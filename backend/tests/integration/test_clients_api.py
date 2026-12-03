"""Clientes actuales: API, auto-marca al ganar y exclusión de búsquedas."""
from __future__ import annotations

from app.domain.entities.ec_company import EcCompany


def _seed_registry(container) -> None:
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(ruc="1790010937001", name="BANCO CLIENTE UNO C.A.", province="PICHINCHA",
                      revenue=10_000_000.0, employees=900, activity="BANCA"),
            EcCompany(ruc="0990005737001", name="BANCO PROSPECTO DOS S.A.", province="GUAYAS",
                      revenue=9_000_000.0, employees=800, activity="BANCA"),
        ]
    )


def _client_names(client) -> set[str]:
    return {c["name"] for c in client.get("/api/clients").json()}


def test_add_by_ruc_fills_from_registry_and_excludes_from_catalogue(_live_app, client):
    app, _ = _live_app
    _seed_registry(app.state.container)

    r = client.post("/api/clients", json={"ruc": "1790010937001"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["client"]["name"] == "BANCO CLIENTE UNO C.A."
    assert body["client"]["ruc"] == "1790010937001"
    assert body["status"] in ("created", "marked")

    # Same company again: no duplicate.
    again = client.post("/api/clients", json={"name": "Banco Cliente Uno"}).json()
    assert again["status"] == "already"
    assert again["client"]["company_id"] == body["client"]["company_id"]

    # The catalogue table no longer lists it…
    rucs = [c["ruc"] for c in client.get("/api/ec-companies").json()["items"]]
    assert "1790010937001" not in rucs and "0990005737001" in rucs
    # …but searching it by name still finds it.
    found = client.get("/api/ec-companies", params={"q": "cliente uno"}).json()["items"]
    assert [c["ruc"] for c in found] == ["1790010937001"]

    # Un-marking brings it back (then it is a client again, for the next tests).
    cid = body["client"]["company_id"]
    client.delete(f"/api/companies/{cid}/client")
    rucs = [c["ruc"] for c in client.get("/api/ec-companies").json()["items"]]
    assert "1790010937001" in rucs
    client.put(f"/api/companies/{cid}/client")


def test_upload_csv(_live_app, client):
    csv_bytes = "Razón social;RUC;Sitio web\nEmpresa Csv Alfa;;alfa-csv.com\nEmpresa Csv Beta;;\n".encode()
    r = client.post(
        "/api/clients/import", files={"file": ("clientes.csv", csv_bytes, "text/csv")}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] + body["marked"] == 2, body
    assert {"Empresa Csv Alfa", "Empresa Csv Beta"} <= _client_names(client)


def test_import_text_and_bad_rows(client):
    r = client.post("/api/clients/import-text", json={"text": "Texto Gamma SA\nTexto Delta\n"})
    assert r.status_code == 200, r.text
    assert r.json()["created"] + r.json()["marked"] == 2
    assert {"Texto Gamma SA", "Texto Delta"} <= _client_names(client)
    r = client.post("/api/clients/import-text", json={"text": "   "})
    assert r.status_code == 422 or r.status_code == 400


def test_won_project_marks_account_as_client(client):
    company = client.post("/api/clients", json={"name": "Cuenta Proyecto Ganado"}).json()["client"]
    cid = company["company_id"]
    client.delete(f"/api/companies/{cid}/client")
    assert all(c["company_id"] != cid for c in client.get("/api/clients").json())

    p = client.post(f"/api/companies/{cid}/projects", json={"name": "Contact center", "amount": 5000})
    assert p.status_code == 201, p.text
    assert all(c["company_id"] != cid for c in client.get("/api/clients").json())
    r = client.patch(f"/api/sales/projects/{p.json()['id']}", json={"status": "ganado"})
    assert r.status_code == 200, r.text
    row = next(c for c in client.get("/api/clients").json() if c["company_id"] == cid)
    assert row["projects"] == 1 and row["won_amount"] == 5000


def test_clients_are_not_in_weekly_priorities(client):
    digest = client.get("/api/companies/digest", params={"period": "all"}).json()
    names = {it["company"]["name"] for it in digest["items"]}
    assert not names & _client_names(client)
