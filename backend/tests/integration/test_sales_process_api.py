"""Integration tests for the commercial process API: stages (and their
automatic activity), coherence with "ya la contacté", follow-up activities and
tasks, projects, the board/summary amounts, the quick-note interpreter and
workspace isolation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.domain.entities.sales_project import SalesProject
from app.domain.entities.target_company import TargetCompany
from app.domain.value_objects.identifiers import new_id


def _seed(app, name: str, *, workspace_id: str | None = None, **kw) -> TargetCompany:
    company = TargetCompany(
        workspace_id=workspace_id or app.state.container.default_workspace_id,
        domain=f"{new_id()[:10]}.com",
        name=name,
        industry="Banca",
        fit_score=80,
        **kw,
    )
    app.state.container.target_companies_repo.add(company)
    return company


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _card(client, company_id: str) -> dict:
    board = client.get("/api/sales/board").json()
    return next(a for a in board["accounts"] if a["company_id"] == company_id)


def _sales(client, company_id: str) -> dict:
    r = client.get(f"/api/companies/{company_id}/sales")
    assert r.status_code == 200, r.text
    return r.json()


# --- stage ------------------------------------------------------------
def test_new_account_stage_is_derived_and_exposed(_live_app, client):
    app, _ = _live_app
    fresh = _seed(app, "Derivada SA")
    qualified = _seed(app, "Calificada SA", status="qualified")

    assert client.get(f"/api/companies/{fresh.id}").json()["sales_stage"] == "descubrimiento"
    body = client.get(f"/api/companies/{qualified.id}").json()
    assert body["sales_stage"] == "calificacion"
    assert body["stage_changed_at"] is None
    assert body["lost_reason"] == ""


def test_change_stage_records_activity_and_marks_contacted(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Etapa SA")

    r = client.put(
        f"/api/companies/{company.id}/stage",
        json={"stage": "reunion", "note": "Agendada con la gerente"},
    )
    assert r.status_code == 200, r.text
    card = r.json()
    assert card["sales_stage"] == "reunion"
    assert card["stage_changed_at"] is not None
    assert card["days_in_stage"] == 0
    assert card["contacted_at"] is not None  # reunion is beyond contacto

    view = _sales(client, company.id)
    changes = [a for a in view["activities"] if a["type"] == "cambio_etapa"]
    assert len(changes) == 1
    assert changes[0]["summary"] == "Descubrimiento → Reunión · Agendada con la gerente"
    assert changes[0]["created_by"]  # the authenticated user's name
    assert changes[0]["company_name"] == "Etapa SA"

    # Same stage again: nothing new.
    assert client.put(f"/api/companies/{company.id}/stage", json={"stage": "reunion"}).status_code == 200
    again = _sales(client, company.id)
    assert len([a for a in again["activities"] if a["type"] == "cambio_etapa"]) == 1

    # The existing company payload carries the stage too.
    assert client.get(f"/api/companies/{company.id}").json()["sales_stage"] == "reunion"


def test_lost_reason_is_kept_in_perdida_and_cleared_when_leaving(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Perdida SA")

    card = client.put(
        f"/api/companies/{company.id}/stage",
        json={"stage": "perdida", "lost_reason": "Precio"},
    ).json()
    assert card["sales_stage"] == "perdida" and card["lost_reason"] == "Precio"
    card = client.put(f"/api/companies/{company.id}/stage", json={"stage": "negociacion"}).json()
    assert card["lost_reason"] == ""


def test_invalid_stage_is_422(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Etapa Mala SA")
    r = client.put(f"/api/companies/{company.id}/stage", json={"stage": "cerrada"})
    assert r.status_code == 422


# --- coherence with "ya la contacté" -----------------------------------
def test_marking_contacted_moves_to_contacto_with_activity(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Marca Contacto SA", status="qualified")

    r = client.post(f"/api/companies/{company.id}/contacted", json={"channel": "llamada"})
    assert r.status_code == 200, r.text
    assert r.json()["companies"][0]["sales_stage"] == "contacto"

    view = _sales(client, company.id)
    assert view["account"]["sales_stage"] == "contacto"
    changes = [a for a in view["activities"] if a["type"] == "cambio_etapa"]
    assert [a["summary"] for a in changes] == ["Calificación → Contacto"]

    # Unmarking does NOT move the stage back.
    r = client.delete(f"/api/companies/{company.id}/contacted")
    assert r.status_code == 200
    assert r.json()["companies"][0]["contacted_at"] is None
    assert r.json()["companies"][0]["sales_stage"] == "contacto"
    assert _sales(client, company.id)["account"]["sales_stage"] == "contacto"


def test_bulk_mark_does_not_demote_advanced_accounts(_live_app, client):
    app, _ = _live_app
    fresh = _seed(app, "Masiva Uno SA")
    advanced = _seed(app, "Masiva Dos SA")
    client.put(f"/api/companies/{advanced.id}/stage", json={"stage": "propuesta"})
    client.delete(f"/api/companies/{advanced.id}/contacted")  # contact cleared, stage kept

    r = client.post(
        "/api/companies/contacted", json={"company_ids": [fresh.id, advanced.id]}
    )
    assert r.status_code == 200, r.text
    stages = {c["id"]: c["sales_stage"] for c in r.json()["companies"]}
    assert stages == {fresh.id: "contacto", advanced.id: "propuesta"}
    assert len(
        [a for a in _sales(client, advanced.id)["activities"] if a["type"] == "cambio_etapa"]
    ) == 1  # only the manual move to propuesta


# --- activities ---------------------------------------------------------
def test_activity_with_next_step_creates_a_task(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Actividad SA")
    due = datetime.now(timezone.utc) + timedelta(days=3)

    r = client.post(
        f"/api/companies/{company.id}/activities",
        json={
            "type": "llamada",
            "summary": "Hablé con la gerente de CX",
            "outcome": "positivo",
            "contact_name": "Ana Pérez",
            "next_step": {"title": "Enviar propuesta", "due_at": _iso(due)},
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["activity"]["type"] == "llamada"
    assert body["activity"]["company_name"] == "Actividad SA"
    assert body["activity"]["occurred_at"]
    task = body["task"]
    assert task["title"] == "Enviar propuesta"
    assert task["status"] == "pendiente" and task["overdue"] is False
    assert task["assigned_to"] and task["created_by"]

    # Logging an activity never moves the stage by itself.
    view = _sales(client, company.id)
    assert view["account"]["sales_stage"] == "descubrimiento"
    assert view["account"]["last_activity_summary"].startswith("Llamada: Hablé con")
    assert view["account"]["next_task"]["id"] == task["id"]
    assert view["account"]["pending_tasks"] == 1

    # Without next_step there is no task.
    r = client.post(
        f"/api/companies/{company.id}/activities", json={"type": "nota", "summary": "Ok"}
    )
    assert r.status_code == 201 and r.json()["task"] is None

    recent = client.get("/api/sales/activities", params={"limit": 50}).json()
    assert any(a["id"] == body["activity"]["id"] for a in recent)

    assert client.delete(f"/api/sales/activities/{body['activity']['id']}").status_code == 204
    assert all(a["id"] != body["activity"]["id"] for a in _sales(client, company.id)["activities"])


def test_activity_validation(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Validación SA")
    other = _seed(app, "Otra Cuenta SA")
    project = client.post(f"/api/companies/{other.id}/projects", json={"name": "Ajeno"}).json()
    url = f"/api/companies/{company.id}/activities"

    assert client.post(url, json={"type": "cambio_etapa", "summary": "x"}).status_code == 422
    assert client.post(url, json={"type": "fax", "summary": "x"}).status_code == 422
    assert client.post(url, json={"type": "nota", "summary": ""}).status_code == 422
    assert client.post(url, json={"type": "nota", "summary": "x" * 2001}).status_code == 422
    assert (
        client.post(url, json={"type": "nota", "summary": "x", "outcome": "genial"}).status_code
        == 422
    )
    # A project of ANOTHER account is a bad reference.
    assert (
        client.post(
            url, json={"type": "nota", "summary": "x", "project_id": project["id"]}
        ).status_code
        == 422
    )
    # Nothing was written by the rejected calls.
    assert _sales(client, company.id)["activities"] == []


# --- tasks ------------------------------------------------------------
def test_tasks_overdue_scope_patch_and_order(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Tareas SA")
    now = datetime.now(timezone.utc)
    url = f"/api/companies/{company.id}/tasks"

    late = client.post(url, json={"title": "Vencida", "due_at": _iso(now - timedelta(days=2))}).json()
    later = client.post(url, json={"title": "Luego", "due_at": _iso(now + timedelta(days=20))}).json()
    undated = client.post(url, json={"title": "Sin fecha"}).json()
    assert late["overdue"] is True and later["overdue"] is False

    listed = client.get("/api/sales/tasks", params={"company_id": company.id}).json()
    assert [t["title"] for t in listed] == ["Vencida", "Luego", "Sin fecha"]
    assert listed[0]["company_name"] == "Tareas SA"

    overdue = client.get(
        "/api/sales/tasks", params={"company_id": company.id, "scope": "overdue"}
    ).json()
    assert [t["id"] for t in overdue] == [late["id"]]
    week = client.get("/api/sales/tasks", params={"company_id": company.id, "scope": "week"}).json()
    assert week == []

    card = _card(client, company.id)
    assert card["overdue_tasks"] == 1 and card["pending_tasks"] == 3
    assert card["next_task"]["id"] == late["id"] and card["next_task"]["overdue"] is True
    # Overdue follow-ups sort first on the board.
    board = client.get("/api/sales/board").json()["accounts"]
    first_clean = next(i for i, a in enumerate(board) if a["overdue_tasks"] == 0)
    assert board.index(card) < first_clean

    # PATCH: explicit null clears the date; omitted fields are kept.
    r = client.patch(f"/api/sales/tasks/{later['id']}", json={"due_at": None})
    assert r.status_code == 200, r.text
    assert r.json()["due_at"] is None and r.json()["title"] == "Luego"
    r = client.patch(f"/api/sales/tasks/{later['id']}", json={"title": "Renombrada"})
    assert r.json()["due_at"] is None and r.json()["title"] == "Renombrada"

    done = client.patch(f"/api/sales/tasks/{late['id']}", json={"status": "hecha"}).json()
    assert done["status"] == "hecha" and done["done_at"] and done["overdue"] is False
    reopened = client.patch(f"/api/sales/tasks/{late['id']}", json={"status": "pendiente"}).json()
    assert reopened["done_at"] is None and reopened["overdue"] is True
    client.patch(f"/api/sales/tasks/{late['id']}", json={"status": "hecha"})

    hechas = client.get(
        "/api/sales/tasks", params={"company_id": company.id, "status": "hecha"}
    ).json()
    assert [t["id"] for t in hechas] == [late["id"]]
    # Account view: pending first by due date (undated last), then done.
    titles = [t["title"] for t in _sales(client, company.id)["tasks"]]
    # (both undated now: creation order breaks the tie)
    assert titles == ["Renombrada", "Sin fecha", "Vencida"]

    assert client.patch(f"/api/sales/tasks/{late['id']}", json={"status": "lista"}).status_code == 422
    assert client.get("/api/sales/tasks", params={"scope": "mes"}).status_code == 422
    assert client.delete(f"/api/sales/tasks/{undated['id']}").status_code == 204
    assert client.patch(f"/api/sales/tasks/{undated['id']}", json={"title": "x"}).status_code == 404


def test_task_due_today_counts_in_summary(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Hoy SA")
    before = client.get("/api/sales/summary").json()
    # One minute from now is "today" unless the test runs at 23:59 Ecuador time.
    soon = datetime.now(timezone.utc) + timedelta(minutes=1)
    client.post(f"/api/companies/{company.id}/tasks", json={"title": "Ya", "due_at": _iso(soon)})
    after = client.get("/api/sales/summary").json()
    assert after["tasks_pending"] == before["tasks_pending"] + 1
    assert after["tasks_week"] == before["tasks_week"] + 1
    assert after["tasks_today"] in (before["tasks_today"], before["tasks_today"] + 1)


# --- projects + amounts -------------------------------------------------
def test_projects_and_board_summary_amounts(_live_app, client):
    app, _ = _live_app
    before = client.get("/api/sales/summary").json()
    board_before = {s["key"]: s for s in client.get("/api/sales/board").json()["stages"]}
    company = _seed(app, "Proyectos SA")

    r = client.post(
        f"/api/companies/{company.id}/projects",
        json={
            "name": "Migración contact center a Genesys Cloud",
            "amount": 45000,
            "expected_close_date": "2026-12-15",
        },
    )
    assert r.status_code == 201, r.text
    open_p = r.json()
    assert open_p["status"] == "oportunidad" and open_p["currency"] == "USD"
    assert open_p["expected_close_date"] == "2026-12-15"
    assert open_p["owner"] and open_p["closed_at"] is None
    won = client.post(
        f"/api/companies/{company.id}/projects",
        json={"name": "Piloto IVR", "amount": 30000, "status": "ganado"},
    ).json()
    assert won["closed_at"] is not None
    running = client.post(
        f"/api/companies/{company.id}/projects",
        json={"name": "Soporte", "amount": 5000, "status": "en_ejecucion"},
    ).json()

    card = _card(client, company.id)
    assert card["open_projects"] == 1 and card["pipeline_amount"] == 45000.0
    stages = {s["key"]: s for s in client.get("/api/sales/board").json()["stages"]}
    assert [s for s in stages] == [
        "descubrimiento", "calificacion", "contacto", "reunion",
        "propuesta", "negociacion", "ganada", "perdida",
    ]
    assert stages["descubrimiento"]["pipeline_amount"] == (
        board_before["descubrimiento"]["pipeline_amount"] + 45000.0
    )

    after = client.get("/api/sales/summary").json()
    assert after["pipeline_amount"] == before["pipeline_amount"] + 45000.0
    assert after["won_amount"] == before["won_amount"] + 35000.0
    assert after["open_projects"] == before["open_projects"] + 1
    assert after["active_projects"] == before["active_projects"] + 1
    assert after["accounts_by_stage"]["descubrimiento"] == before["accounts_by_stage"]["descubrimiento"] + 1
    assert set(after["accounts_by_stage"]) == set(stages)

    # PATCH: closing stamps closed_at; reopening clears it.
    r = client.patch(f"/api/sales/projects/{open_p['id']}", json={"status": "perdido"})
    assert r.status_code == 200 and r.json()["closed_at"] is not None
    r = client.patch(f"/api/sales/projects/{open_p['id']}", json={"status": "propuesta", "amount": 50000})
    assert r.json()["closed_at"] is None and r.json()["amount"] == 50000.0
    r = client.patch(f"/api/sales/projects/{open_p['id']}", json={"expected_close_date": None})
    assert r.json()["expected_close_date"] is None and r.json()["name"].startswith("Migración")
    assert client.patch(f"/api/sales/projects/{open_p['id']}", json={"status": "cerrado"}).status_code == 422

    listed = client.get("/api/sales/projects", params={"company_id": company.id}).json()
    assert listed[0]["id"] == open_p["id"]  # most recently updated first
    assert {p["id"] for p in listed} == {open_p["id"], won["id"], running["id"]}
    found = client.get("/api/sales/projects", params={"search": "proyectos sa"}).json()
    assert {p["id"] for p in found} >= {open_p["id"], won["id"]}
    assert client.get("/api/sales/projects", params={"status": "ganado", "company_id": company.id}).json()[0]["id"] == won["id"]

    # Deleting a project keeps its activities/tasks, detached.
    act = client.post(
        f"/api/companies/{company.id}/activities",
        json={"type": "propuesta", "summary": "Enviada", "project_id": won["id"],
              "next_step": {"title": "Seguimiento"}},
    ).json()
    assert act["activity"]["project_id"] == won["id"] and act["task"]["project_id"] == won["id"]
    assert client.delete(f"/api/sales/projects/{won['id']}").status_code == 204
    view = _sales(client, company.id)
    assert {p["id"] for p in view["projects"]} == {open_p["id"], running["id"]}
    activity = next(a for a in view["activities"] if a["id"] == act["activity"]["id"])
    task = next(t for t in view["tasks"] if t["id"] == act["task"]["id"])
    assert activity["project_id"] is None and task["project_id"] is None


def test_project_validation(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Proyecto Malo SA")
    url = f"/api/companies/{company.id}/projects"
    assert client.post(url, json={"name": "X", "status": "cerrado"}).status_code == 422
    assert client.post(url, json={"name": "  "}).status_code == 422
    assert client.post(url, json={"name": "X", "amount": -1}).status_code == 422
    assert (
        client.post(url, json={"name": "X", "start_date": "2026-12-10", "end_date": "2026-12-01"}).status_code
        == 422
    )


# --- interpreter ------------------------------------------------------
def test_interpret_with_fake_llm_uses_the_heuristic(_live_app, client):
    app, _ = _live_app
    company = _seed(app, "Nota SA")
    client.put(f"/api/companies/{company.id}/stage", json={"stage": "contacto"})

    r = client.post(
        f"/api/companies/{company.id}/sales/interpret",
        json={"text": "Llamé a Ana, le interesó, quiere propuesta el viernes"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "heuristic"
    assert body["type"] == "llamada"
    assert body["outcome"] == "positivo"
    assert body["contact_name"] == "Ana"
    assert body["suggested_stage"] == "propuesta"
    assert body["next_step"]["title"] == "Enviar propuesta"
    assert body["next_step"]["due_at"]
    # A draft: nothing persisted.
    assert [a["type"] for a in _sales(client, company.id)["activities"]] == ["cambio_etapa"]
    assert client.post(
        f"/api/companies/{company.id}/sales/interpret", json={"text": ""}
    ).status_code == 422


# --- isolation --------------------------------------------------------
def test_other_workspace_resources_are_404(_live_app, client):
    app, _ = _live_app
    c = app.state.container
    foreign_ws = "ws-foreign-sales"
    foreign = _seed(app, "Ajena SA", workspace_id=foreign_ws)
    project = SalesProject(workspace_id=foreign_ws, company_id=foreign.id, name="Ajeno", amount=99999)
    c.sales_projects_repo.add(project)
    activity, _ = c.sales_activities_uc.log(foreign_ws, foreign.id, type="nota", summary="secreta")
    task = c.sales_tasks_uc.create(foreign_ws, foreign.id, title="secreta")

    base = f"/api/companies/{foreign.id}"
    assert client.get(f"{base}/sales").status_code == 404
    assert client.put(f"{base}/stage", json={"stage": "contacto"}).status_code == 404
    assert client.post(f"{base}/activities", json={"type": "nota", "summary": "x"}).status_code == 404
    assert client.post(f"{base}/tasks", json={"title": "x"}).status_code == 404
    assert client.post(f"{base}/projects", json={"name": "x"}).status_code == 404
    assert client.post(f"{base}/sales/interpret", json={"text": "hola"}).status_code == 404
    assert client.delete(f"/api/sales/activities/{activity.id}").status_code == 404
    assert client.patch(f"/api/sales/tasks/{task.id}", json={"title": "x"}).status_code == 404
    assert client.delete(f"/api/sales/tasks/{task.id}").status_code == 404
    assert client.patch(f"/api/sales/projects/{project.id}", json={"name": "x"}).status_code == 404
    assert client.delete(f"/api/sales/projects/{project.id}").status_code == 404
    assert client.get("/api/sales/tasks", params={"company_id": foreign.id}).status_code == 404

    # Nor do they leak through the workspace-wide lists.
    board = client.get("/api/sales/board").json()
    assert all(a["company_id"] != foreign.id for a in board["accounts"])
    assert all(a["id"] != activity.id for a in client.get("/api/sales/activities").json())
    assert all(p["id"] != project.id for p in client.get("/api/sales/projects").json())
    assert all(t["id"] != task.id for t in client.get("/api/sales/tasks").json())


def test_sales_endpoints_require_auth(anon_client):
    assert anon_client.get("/api/sales/board").status_code == 401
    assert anon_client.get("/api/sales/summary").status_code == 401
