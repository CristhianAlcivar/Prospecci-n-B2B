"""API del mapa de decisores: roles por producto, huecos, organigrama y aislamiento."""
from __future__ import annotations

from app.domain.clock import utcnow
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import TargetCompany


def _company_with_people(container, domain, people):
    company = TargetCompany(
        workspace_id=container.default_workspace_id, domain=domain, name=domain.upper()
    )
    # Fuera de la rotación (como "ya contactada"): estas cuentas de prueba no
    # deben ocupar puestos en el resumen semanal que verifican otras pruebas.
    company.contacted_at = utcnow()
    container.target_companies_repo.add(company)
    rows = [
        CompanyPerson(
            workspace_id=container.default_workspace_id,
            company_id=company.id,
            name=name,
            title=title,
            source="apollo",
            email=email,
        )
        for name, title, email in people
    ]
    container.company_people_repo.replace_for_company(company.id, rows)
    return company


def test_committee_for_default_and_explicit_product(_live_app, client):
    app, _c = _live_app
    company = _company_with_people(
        app.state.container,
        "comite-api.ec",
        [
            ("Ana Gerente", "Gerente General", None),
            ("Bruno Cartera", "Gerente de Cartera", "b@comite-api.ec"),
            ("Carla CX", "Gerente de Contact Center", None),
        ],
    )

    r = client.get(f"/api/companies/{company.id}/buying-committee")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["product_key"] == "genesys_cloud_cx"
    assert body["estimated"] is True
    roles = {m["name"]: m["role"] for m in body["members"]}
    assert roles["Ana Gerente"] == "economic_buyer"
    assert roles["Carla CX"] == "problem_owner"
    assert [g["role"] for g in body["gaps"]] == ["technical_buyer"]
    top = {m["person_id"]: m["name"] for m in body["members"]}
    assert [top[i] for i in body["org_top_ids"]] == ["Ana Gerente"]

    # Para agentes de IA (cobranzas) el dueño del problema cambia.
    r = client.get(f"/api/companies/{company.id}/buying-committee", params={"product": "agentes_ia"})
    body = r.json()
    owner_names = [m["name"] for m in body["members"] if m["role"] == "problem_owner"]
    assert "Bruno Cartera" in owner_names
    first = next(m for m in body["members"] if m["person_id"] == body["first_contact_id"])
    assert first["has_email"]  # entre dueños, el que tiene correo va primero


def test_unknown_product_is_rejected(_live_app, client):
    app, _c = _live_app
    company = _company_with_people(app.state.container, "comite-bad.ec", [])
    r = client.get(f"/api/companies/{company.id}/buying-committee", params={"product": "nope"})
    assert r.status_code in (400, 422)


def test_committee_is_workspace_isolated(_live_app, client):
    app, _c = _live_app
    foreign = TargetCompany(workspace_id="ws-foreign-bc", domain="ajena-bc.com", name="Ajena")
    app.state.container.target_companies_repo.add(foreign)
    assert client.get(f"/api/companies/{foreign.id}/buying-committee").status_code == 404


def test_outreach_goes_to_the_chosen_person_with_quality_report(_live_app, client):
    app, _c = _live_app
    company = _company_with_people(
        app.state.container,
        "comite-outreach.ec",
        [("Ana Gerente", "Gerente General", None), ("Diego León", "Gerente de Tecnología", None)],
    )
    people = client.get(f"/api/companies/{company.id}/people").json()["items"]
    diego = next(p for p in people if p["name"] == "Diego León")

    r = client.post(f"/api/companies/{company.id}/outreach", params={"person_id": diego["id"]})
    assert r.status_code == 200, r.text
    o = r.json()["outreach"]
    assert o["recipient"]["name"] == "Diego León"
    assert o["recipient"]["role"] == "technical_buyer"
    assert o["email_body"].startswith("Hola Diego")
    assert o["quality"]["verdict"] in ("aprobado", "revisar", "rechazado")
    assert [s["agent"] for s in o["trace"]][:2] == ["brief", "mapa de decisores"]

    bad = client.post(f"/api/companies/{company.id}/outreach", params={"person_id": "no-existe"})
    assert bad.status_code == 404


def test_outreach_role_follows_the_requested_product(_live_app, client):
    app, _c = _live_app
    company = _company_with_people(
        app.state.container, "comite-producto.ec", [("Paola Villacís", "Gerente de Cartera", None)]
    )
    pid = client.get(f"/api/companies/{company.id}/people").json()["items"][0]["id"]
    o = client.post(
        f"/api/companies/{company.id}/outreach", params={"person_id": pid, "product": "agentes_ia"}
    ).json()["outreach"]
    assert o["recipient"]["role"] == "problem_owner"
    assert o["recipient"]["product_key"] == "agentes_ia"
