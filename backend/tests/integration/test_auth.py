"""Authentication and per-company (multi-tenant) isolation tests."""
from __future__ import annotations

from app.domain.clock import utcnow
from app.domain.value_objects.enums import KnowledgeType
from app.domain.value_objects.identifiers import new_id
from app.infrastructure.database.models import LeadModel, UserModel, WorkspaceModel


def test_login_returns_token_and_admin_user(anon_client, admin_credentials):
    email, password = admin_credentials
    r = anon_client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == email
    assert body["user"]["role"] == "admin"


def test_login_wrong_password_is_401(anon_client, admin_credentials):
    email, _ = admin_credentials
    r = anon_client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert r.status_code == 401


def test_login_unknown_email_is_401(anon_client):
    r = anon_client.post(
        "/api/auth/login", json={"email": "ghost@nope.local", "password": "whatever"}
    )
    assert r.status_code == 401


def test_protected_endpoints_require_a_token(anon_client):
    assert anon_client.get("/api/leads").status_code == 401
    assert anon_client.get("/api/dashboard/stats").status_code == 401
    assert anon_client.get("/api/sales-profiles").status_code == 401


def test_me_returns_current_user(client, admin_credentials):
    email, _ = admin_credentials
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["email"] == email


def test_admin_can_create_user_who_can_then_login(client, anon_client):
    payload = {
        "email": "vendedor@test.local",
        "full_name": "Vendedor Uno",
        "password": "vendedor-pass-1",
        "role": "sales",
    }
    created = client.post("/api/auth/users", json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "sales"

    login = anon_client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200


def test_non_admin_cannot_create_users(client, anon_client):
    client.post(
        "/api/auth/users",
        json={
            "email": "sales-only@test.local",
            "full_name": "Solo Ventas",
            "password": "sales-pass-1",
            "role": "sales",
        },
    )
    token = anon_client.post(
        "/api/auth/login",
        json={"email": "sales-only@test.local", "password": "sales-pass-1"},
    ).json()["access_token"]

    r = anon_client.post(
        "/api/auth/users",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "email": "blocked@test.local",
            "full_name": "Bloqueado",
            "password": "blocked-pass-1",
            "role": "sales",
        },
    )
    assert r.status_code == 403


def test_companies_are_isolated(_live_app, client, anon_client):
    app, _c = _live_app
    container = app.state.container

    # Create a SECOND company (workspace) with its own admin + one lead,
    # directly via the ORM (the API intentionally can't create companies yet).
    ws2_id = new_id()
    hashed = container.password_hasher.hash("other-company-123")
    # Commit the workspace first so the FK from users/leads resolves.
    with container.session_factory() as s:
        s.add(WorkspaceModel(id=ws2_id, name="OtraEmpresa", created_at=utcnow()))
        s.commit()
    with container.session_factory() as s:
        s.add(
            UserModel(
                id=new_id(),
                workspace_id=ws2_id,
                email="dueno@otraempresa.local",
                full_name="Dueno Otra",
                role="admin",
                password_hash=hashed,
                is_active=True,
                created_at=utcnow(),
            )
        )
        s.add(
            LeadModel(
                id=new_id(),
                workspace_id=ws2_id,
                full_name="Lead Ajeno",
                dedup_key="lead-ajeno-isolation",
                status="new",
                pipeline_stage="discovery",
                tags=[],
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        s.commit()

    token2 = anon_client.post(
        "/api/auth/login",
        json={"email": "dueno@otraempresa.local", "password": "other-company-123"},
    ).json()["access_token"]

    # The second company sees ONLY its own lead.
    other = anon_client.get(
        "/api/leads", headers={"Authorization": f"Bearer {token2}"}
    ).json()
    assert [lead["full_name"] for lead in other] == ["Lead Ajeno"]

    # The admin's company never sees the other company's lead.
    admin_leads = client.get("/api/leads").json()
    assert "Lead Ajeno" not in [lead["full_name"] for lead in admin_leads]


def test_knowledge_search_is_isolated_per_workspace(_live_app, client):
    """RAG search and the knowledge listing must never expose another
    company's documents (the vector store filters by workspace_id)."""
    app, _c = _live_app
    container = app.state.container

    foreign_ws = new_id()
    secret = (
        "Plan secreto de la competencia: descuento del 73% en condensadores de flujo "
        "marca Fluxomatic para cuentas estrategicas."
    )
    container.upload_knowledge_uc.execute(
        workspace_id=foreign_ws,
        title="Confidencial Ajeno",
        content=secret,
        doc_type=KnowledgeType.PLAYBOOK,
    )

    # The admin (default workspace) queries with the foreign content itself —
    # the chunk must NOT come back even though it's the closest vector overall.
    r = client.post("/api/knowledge/search", json={"query": secret, "top_k": 5})
    assert r.status_code == 200
    blob = " ".join(h["content"] for h in r.json()["hits"])
    assert "Fluxomatic" not in blob

    # Nor may it surface in the admin's own knowledge listing.
    titles = [d["title"] for d in client.get("/api/knowledge").json()]
    assert "Confidencial Ajeno" not in titles


def test_admin_lists_company_users(client, admin_credentials):
    email, _ = admin_credentials
    r = client.get("/api/auth/users")
    assert r.status_code == 200
    assert email in [u["email"] for u in r.json()]


def test_non_admin_cannot_list_users(client, anon_client):
    client.post(
        "/api/auth/users",
        json={
            "email": "lister-test@test.local",
            "full_name": "Lister",
            "password": "lister-pass-1",
            "role": "sales",
        },
    )
    token = anon_client.post(
        "/api/auth/login",
        json={"email": "lister-test@test.local", "password": "lister-pass-1"},
    ).json()["access_token"]
    r = anon_client.get(
        "/api/auth/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 403


def test_admin_updates_user_name_and_role(client):
    created = client.post(
        "/api/auth/users",
        json={
            "email": "editme@test.local",
            "full_name": "Edit Me",
            "password": "editme-pass-1",
            "role": "sales",
        },
    ).json()
    r = client.patch(
        f"/api/auth/users/{created['id']}",
        json={"full_name": "Editado", "role": "admin"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["full_name"] == "Editado"
    assert body["role"] == "admin"


def test_admin_cannot_deactivate_self(client):
    me = client.get("/api/auth/me").json()
    r = client.patch(f"/api/auth/users/{me['id']}", json={"is_active": False})
    assert r.status_code == 422


def test_admin_cannot_demote_self(client):
    me = client.get("/api/auth/me").json()
    r = client.patch(f"/api/auth/users/{me['id']}", json={"role": "sales"})
    assert r.status_code == 422


def test_update_user_duplicate_email_is_409(client, admin_credentials):
    admin_email, _ = admin_credentials
    created = client.post(
        "/api/auth/users",
        json={
            "email": "dupe-target@test.local",
            "full_name": "Dupe",
            "password": "dupe-pass-12",
            "role": "sales",
        },
    ).json()
    r = client.patch(f"/api/auth/users/{created['id']}", json={"email": admin_email})
    assert r.status_code == 409


def test_admin_cannot_edit_user_from_other_company(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    ws_id = new_id()
    with container.session_factory() as s:
        s.add(WorkspaceModel(id=ws_id, name="Empresa Z", created_at=utcnow()))
        s.commit()
    other_uid = new_id()
    with container.session_factory() as s:
        s.add(
            UserModel(
                id=other_uid,
                workspace_id=ws_id,
                email="ajeno@empresaz.local",
                full_name="Ajeno",
                role="sales",
                password_hash=container.password_hasher.hash("ajeno-pass-1"),
                is_active=True,
                created_at=utcnow(),
            )
        )
        s.commit()
    r = client.patch(f"/api/auth/users/{other_uid}", json={"full_name": "Hack"})
    assert r.status_code == 404
