"""Integration tests against the real FastAPI app (temp SQLite, seeded)."""
from __future__ import annotations


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["llm_provider"] == "fake"


def test_dashboard_stats_populated_by_seed(client):
    r = client.get("/api/dashboard/stats")
    assert r.status_code == 200
    stats = r.json()
    # The seed runs the workflow once, so there should be leads.
    assert stats["total_leads"] >= 1
    assert stats["monitored_profiles"] >= 2


def test_create_and_list_profile_with_conflict(client):
    payload = {
        "profile_url": "https://www.linkedin.com/in/integration-test-user",
        "name": "Integration User",
        "topic": "ventas con IA",
    }
    created = client.post("/api/sales-profiles", json=payload)
    assert created.status_code == 201

    listed = client.get("/api/sales-profiles")
    urls = [p["profile_url"] for p in listed.json()]
    assert "https://www.linkedin.com/in/integration-test-user" in urls

    duplicate = client.post("/api/sales-profiles", json=payload)
    assert duplicate.status_code == 409


def test_run_workflow_has_nine_nodes(client):
    r = client.post(
        "/api/workflows/prospecting/run",
        json={"posts_per_profile": 2, "engagers_per_post": 5},
    )
    assert r.status_code == 200
    run = r.json()
    assert run["status"] == "completed"
    assert len(run["nodes"]) == 9
    assert run["stats"]["leads"] >= 1


def test_leads_list_detail_and_update(client):
    leads = client.get("/api/leads").json()
    assert len(leads) >= 1
    lead_id = leads[0]["id"]

    detail = client.get(f"/api/leads/{lead_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == lead_id

    updated = client.patch(f"/api/leads/{lead_id}", json={"status": "contacted"})
    assert updated.status_code == 200
    assert updated.json()["status"] == "contacted"


def test_get_unknown_lead_returns_404(client):
    assert client.get("/api/leads/does-not-exist").status_code == 404


def test_by_id_access_is_isolated_per_workspace(_live_app, client):
    """A lead/draft/agent-run from another workspace must be invisible by id.

    The admin client belongs to the default workspace; here we plant
    resources in a *foreign* workspace straight through the repositories and
    assert every by-id endpoint answers 404 (never 200/403) so we don't leak
    cross-tenant ids.
    """
    from app.domain.entities.agent_run import AgentRun
    from app.domain.entities.lead import Lead
    from app.domain.entities.message_draft import MessageDraft
    from app.domain.value_objects.enums import DraftChannel

    app, _c = _live_app
    container = app.state.container
    foreign_ws = "ws-foreign-isolation"

    lead = Lead(workspace_id=foreign_ws, full_name="Foreign Lead", dedup_key="foreign-iso-1")
    container.leads_repo.add(lead)
    draft = MessageDraft(
        lead_id=lead.id, workspace_id=foreign_ws, channel=DraftChannel.LINKEDIN, content="hola"
    )
    container.drafts_repo.add(draft)
    run = AgentRun(workspace_id=foreign_ws)
    container.runs_repo.add(run)

    assert client.get(f"/api/leads/{lead.id}").status_code == 404
    assert client.patch(f"/api/leads/{lead.id}", json={"status": "contacted"}).status_code == 404
    assert (
        client.post(f"/api/leads/{lead.id}/draft-message", json={"channel": "linkedin"}).status_code
        == 404
    )
    assert client.post(f"/api/leads/{lead.id}/enrich").status_code == 404
    assert client.post(f"/api/drafts/{draft.id}/approve").status_code == 404
    assert client.post(f"/api/drafts/{draft.id}/reject").status_code == 404
    assert client.get(f"/api/agent-runs/{run.id}").status_code == 404

    # The foreign lead must also stay out of the admin's own listing.
    assert lead.id not in [row["id"] for row in client.get("/api/leads").json()]


def test_enrich_lead_attaches_provider_data(client):
    lead_id = client.get("/api/leads").json()[0]["id"]
    r = client.post(f"/api/leads/{lead_id}/enrich")
    assert r.status_code == 200
    enr = r.json()["enrichment"]
    assert enr is not None
    assert enr["source"] == "mock"  # the test env wires the mock provider
    assert enr["email"]  # provider fills a deterministic email


def test_generate_and_approve_draft(client):
    lead_id = client.get("/api/leads").json()[0]["id"]
    draft = client.post(f"/api/leads/{lead_id}/draft-message", json={"channel": "linkedin"})
    assert draft.status_code == 200
    draft_body = draft.json()
    assert draft_body["status"] == "suggested"
    assert len(draft_body["content"]) > 0

    approved = client.post(f"/api/drafts/{draft_body['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"


def test_knowledge_upload_and_search(client):
    upload = client.post(
        "/api/knowledge/upload",
        json={
            "title": "Objeciones de precio",
            "content": "Cuando el lead dice que es caro, reencuadra hacia el retorno de inversión "
            "y ofrece un piloto acotado para reducir el riesgo percibido.",
            "doc_type": "playbook",
        },
    )
    assert upload.status_code == 201

    search = client.post(
        "/api/knowledge/search", json={"query": "qué hago si dicen que es caro", "top_k": 3}
    )
    assert search.status_code == 200
    assert len(search.json()["hits"]) >= 1


def test_knowledge_detail_returns_the_full_text(client):
    """The list endpoint only ships a 240-char preview because it returns every
    document at once; opening one has to show the whole text."""
    body = "\n".join(f"Párrafo {i} del manual de descubrimiento consultivo." for i in range(40))
    created = client.post(
        "/api/knowledge/upload",
        json={"title": "Manual de discovery", "content": body, "doc_type": "playbook"},
    ).json()
    assert len(created["content_preview"]) < len(body)

    detail = client.get(f"/api/knowledge/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["content"] == body

    assert client.get("/api/knowledge/no-existe").status_code == 404


def test_knowledge_reindex_rebuilds_the_index_from_stored_documents(client):
    """Reindexing must be replayable: it re-embeds from the saved text, so
    searching still works right after the vector index was thrown away."""
    documents = client.get("/api/knowledge").json()
    assert documents, "the workspace should have seeded knowledge"

    reindex = client.post("/api/knowledge/reindex")
    assert reindex.status_code == 200
    body = reindex.json()
    assert body["documents"] == len(documents)
    assert body["chunks"] >= body["documents"]
    assert body["failed"] == 0

    search = client.post("/api/knowledge/search", json={"query": "playbook", "top_k": 3})
    assert search.status_code == 200
    assert len(search.json()["hits"]) >= 1


def test_whatsapp_disabled_by_default(client):
    status = client.get("/api/whatsapp/status").json()
    assert status["enabled"] is False
    # Pairing must be refused while the connector is off (opt-in policy).
    assert client.post("/api/whatsapp/pair").status_code == 409
