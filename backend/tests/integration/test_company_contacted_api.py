"""Integration tests for "ya la contacté": an account the AE already reached
out to must drop out of the prospecting rotation (priorities, preparation) and
come back only when explicitly asked for."""
from __future__ import annotations

from app.domain.entities.target_company import TargetCompany


def _seed(app, name: str, domain: str) -> TargetCompany:
    ws = app.state.container.default_workspace_id
    company = TargetCompany(
        workspace_id=ws,
        domain=domain,
        name=name,
        industry="Banca",
        employee_count=900,
        tech_category="competitor",
        fit_score=85,
    )
    app.state.container.target_companies_repo.add(company)
    return company


def _instant(iso: str) -> str:
    """The same UTC instant serializes with or without the trailing ``Z``
    depending on whether it came straight from memory (tz-aware) or back from
    SQLite (naive), so compare the wall clock, not the string."""
    return iso.rstrip("Z")


def _digest_names(client, **params) -> list[str]:
    body = client.get("/api/companies/digest", params={"limit": 100, **params}).json()
    return [it["company"]["name"] for it in body["items"]]


def test_marked_company_leaves_the_weekly_priorities(_live_app, client):
    app, _c = _live_app
    company = _seed(app, "Contactada SA", "contactada-sa.com")

    assert "Contactada SA" in _digest_names(client)

    r = client.post(
        f"/api/companies/{company.id}/contacted",
        json={"channel": "llamada", "note": "Hablé con la gerente de CX"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["updated"] == 1
    assert body["skipped"] == 0
    assert body["companies"][0]["contacted_at"] is not None
    assert body["companies"][0]["contact_channel"] == "llamada"

    # Out of the priorities...
    assert "Contactada SA" not in _digest_names(client)
    # ...but counted and reachable on demand.
    digest = client.get("/api/companies/digest", params={"limit": 100}).json()
    assert digest["totals"]["contacted"] >= 1
    assert "Contactada SA" in _digest_names(client, include_contacted="true")


def test_marking_twice_is_idempotent_and_keeps_the_first_date(_live_app, client):
    app, _c = _live_app
    company = _seed(app, "Doble Marca SA", "doble-marca.com")

    first = client.post(f"/api/companies/{company.id}/contacted", json={}).json()
    again = client.post(
        f"/api/companies/{company.id}/contacted", json={"channel": "email"}
    ).json()

    assert again["updated"] == 0 and again["skipped"] == 1
    assert _instant(again["companies"][0]["contacted_at"]) == _instant(
        first["companies"][0]["contacted_at"]
    )
    assert again["companies"][0]["contact_channel"] == "email"  # detail refreshed


def test_contacted_at_read_back_from_the_db_keeps_its_zone(_live_app, client):
    """A naive ISO string is read by the browser as local time (5 h off in
    Ecuador), so dates read back from the DB must still say they are UTC."""
    app, _c = _live_app
    company = _seed(app, "Con Zona SA", "con-zona.com")
    client.post(f"/api/companies/{company.id}/contacted", json={})

    detail = client.get(f"/api/companies/{company.id}").json()
    listed = client.get("/api/companies", params={"contacted": "true", "limit": 500}).json()
    row = next(c for c in listed if c["id"] == company.id)

    for iso in (detail["contacted_at"], detail["discovered_at"], row["contacted_at"]):
        assert iso.endswith("Z") or iso.endswith("+00:00"), iso


def test_undo_puts_the_account_back_in_rotation(_live_app, client):
    app, _c = _live_app
    company = _seed(app, "Vuelta SA", "vuelta-sa.com")

    client.post(f"/api/companies/{company.id}/contacted", json={})
    assert "Vuelta SA" not in _digest_names(client)

    r = client.delete(f"/api/companies/{company.id}/contacted")
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 1
    assert r.json()["companies"][0]["contacted_at"] is None
    assert "Vuelta SA" in _digest_names(client)


def test_bulk_mark_and_bulk_undo(_live_app, client):
    app, _c = _live_app
    a = _seed(app, "Lote Uno SA", "lote-uno.com")
    b = _seed(app, "Lote Dos SA", "lote-dos.com")

    r = client.post(
        "/api/companies/contacted",
        json={"company_ids": [a.id, b.id, a.id], "channel": "email"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 2  # the repeated id is not counted twice

    names = _digest_names(client)
    assert "Lote Uno SA" not in names and "Lote Dos SA" not in names

    r = client.delete("/api/companies/contacted", params={"company_ids": [a.id, b.id]})
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 2
    names = _digest_names(client)
    assert "Lote Uno SA" in names and "Lote Dos SA" in names


def test_company_list_filters_by_contact_state(_live_app, client):
    app, _c = _live_app
    company = _seed(app, "Filtro SA", "filtro-sa.com")
    client.post(f"/api/companies/{company.id}/contacted", json={})

    pending = client.get("/api/companies", params={"contacted": "false", "limit": 500}).json()
    contacted = client.get("/api/companies", params={"contacted": "true", "limit": 500}).json()

    assert all(c["contacted_at"] is None for c in pending)
    assert company.id not in [c["id"] for c in pending]
    assert company.id in [c["id"] for c in contacted]


def test_preparation_skips_contacted_accounts(_live_app, client):
    app, _c = _live_app
    company = _seed(app, "Sin Preparar SA", "sin-preparar.com")
    client.post(f"/api/companies/{company.id}/contacted", json={})

    client.post("/api/companies/prepare")

    detail = client.get(f"/api/companies/{company.id}").json()
    assert detail["brief_generated_at"] is None  # no LLM credits spent on it
    assert detail["prepared_at"] is None


def test_unknown_company_is_404_and_bad_channel_is_422(_live_app, client):
    assert client.post("/api/companies/does-not-exist/contacted", json={}).status_code == 404
    app, _c = _live_app
    company = _seed(app, "Canal Malo SA", "canal-malo.com")
    r = client.post(
        f"/api/companies/{company.id}/contacted", json={"channel": "paloma-mensajera"}
    )
    assert r.status_code == 422


def test_mark_contacted_requires_auth(_live_app, anon_client):
    r = anon_client.post("/api/companies/whatever/contacted", json={})
    assert r.status_code == 401
