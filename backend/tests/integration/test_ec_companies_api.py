"""Integration tests for the Ecuador company catalogue API (SuperCías)."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter


def _seed(container) -> None:
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(
                ruc="1790012345001",
                name="SOFTWARE ANDINO SA",
                province="PICHINCHA",
                ciiu_code="J6201",
                ciiu_section="J",
                activity="PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA.",
                fiscal_year=2023,
                revenue=1_200_000.5,
                net_profit=210_000.0,
                employees=45,
            ),
            EcCompany(
                ruc="0990098765001",
                name="CONTACT CENTER GUAYAS SA",
                province="GUAYAS",
                ciiu_code="N8220",
                ciiu_section="N",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                fiscal_year=2023,
                revenue=8_000_000.0,
                employees=520,
            ),
            EcCompany(
                ruc="1390011111001",
                name="SIN BALANCES SA",
                province="MANABI",
            ),
        ]
    )


def test_list_filters_by_revenue_and_orders(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    r = client.get("/api/ec-companies", params={"min_revenue": 1_000_000, "order_by": "revenue"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 2  # the two with revenue >= 1M
    # Ordered by revenue desc: Guayas (8M) before Andino (1.2M).
    assert [c["ruc"] for c in body["items"]] == ["0990098765001", "1790012345001"]
    assert body["items"][0]["employees"] == 520


def test_list_search_by_activity_text(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    r = client.get("/api/ec-companies", params={"q": "llamadas"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "CONTACT CENTER GUAYAS SA"


def test_list_filters_by_province_and_employees(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    r = client.get(
        "/api/ec-companies", params={"province": "guayas", "min_employees": 100}
    )
    assert r.json()["total"] == 1

    none = client.get("/api/ec-companies", params={"province": "pichincha", "min_employees": 100})
    assert none.json()["total"] == 0


def test_get_by_ruc_and_404(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    ok = client.get("/api/ec-companies/1790012345001")
    assert ok.status_code == 200
    assert ok.json()["activity"] == "PROGRAMACIÓN INFORMÁTICA, CONSULTORÍA."

    assert client.get("/api/ec-companies/0000000000000").status_code == 404


def test_get_by_ruc_returns_detail_page_fields(_live_app, client):
    """The detail page renders the full SuperCías directory row, so the API
    must expose canton, address, subscribed capital, incorporation date, last
    balance year and the file's update timestamp end-to-end — and keep them
    None for rows ingested before the directory join."""
    app, _c = _live_app
    container = app.state.container
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(
                ruc="1795555555001",
                name="DETALLE COMPLETO SA",
                province="PICHINCHA",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                revenue=2_000_000.0,
                employees=80,
                phone="+59322222222",
                legal_status="ACTIVA",
                city="QUITO",
                canton="QUITO",
                address="AV. AMAZONAS N26-146 Y LA NIÑA",
                subscribed_capital=15_000.0,
                incorporation_date=date(1998, 4, 20),
                last_balance_year=2023,
                directory_updated_at=datetime(2026, 6, 30, 12, 0, 0),
                genesys_score=90,
            ),
            # Pre-directory row: every detail field must serialise as None
            # (not be dropped, not blow up) so old rows keep working.
            EcCompany(ruc="1796666666001", name="SIN DETALLE SA"),
        ]
    )

    r = client.get("/api/ec-companies/1795555555001")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["canton"] == "QUITO"
    assert body["address"] == "AV. AMAZONAS N26-146 Y LA NIÑA"
    assert body["subscribed_capital"] == 15_000.0
    assert body["incorporation_date"] == "1998-04-20"
    assert body["last_balance_year"] == 2023
    # Accept naive or offset-suffixed ISO output: the wire format only needs
    # the timestamp itself, the offset depends on the DB round-trip.
    assert body["directory_updated_at"].startswith("2026-06-30T12:00:00")

    bare = client.get("/api/ec-companies/1796666666001").json()
    for field in (
        "canton",
        "address",
        "subscribed_capital",
        "incorporation_date",
        "last_balance_year",
        "directory_updated_at",
    ):
        assert field in bare and bare[field] is None


def test_stats_and_auth_required(_live_app, client, anon_client):
    app, _c = _live_app
    _seed(app.state.container)

    stats = client.get("/api/ec-companies/stats").json()
    assert stats["total"] >= 3
    assert stats["with_financials"] >= 2

    # No token → 401 (router enforces auth even though the catalogue is shared).
    assert anon_client.get("/api/ec-companies").status_code == 401


def _seed_directory(container) -> None:
    """Seed rows carrying the SuperCías *directory* fields (phone / SITUACIÓN
    LEGAL / city) plus explicit precomputed genesys scores, so the directory
    query params and the score column can be asserted end-to-end."""
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(
                ruc="1791111111001",
                name="CALLCENTER ACTIVO SA",
                province="PICHINCHA",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                revenue=500_000.0,
                employees=60,
                phone="+59320000001",
                legal_status="ACTIVA",
                city="QUITO",
                genesys_score=95,
            ),
            EcCompany(
                ruc="0992222222001",
                name="DISTRIBUIDORA COSTA SA",
                province="GUAYAS",
                activity="VENTA AL POR MAYOR DE ALIMENTOS.",
                revenue=9_000_000.0,
                employees=300,
                phone=None,
                legal_status="ACTIVA",
                city="GUAYAQUIL",
                genesys_score=10,
            ),
            EcCompany(
                ruc="1793333333001",
                name="LIQUIDADA SA",
                province="PICHINCHA",
                revenue=4_000_000.0,
                phone="+59320000003",
                legal_status="DISOLUC. LIQUIDAC. OFICIO INSC. EN RM",
                city="QUITO",
                genesys_score=50,
            ),
            # Pre-directory row: no phone/status/city and no precomputed
            # score — the serializer must fall back to the live computation.
            EcCompany(
                ruc="1794444444001",
                name="SIN DIRECTORIO SA",
                province="MANABI",
                activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                revenue=100_000.0,
                employees=20,
                genesys_score=None,
            ),
        ]
    )


def test_list_directory_query_params_filter(_live_app, client):
    app, _c = _live_app
    _seed_directory(app.state.container)

    # SITUACIÓN LEGAL: exact case-insensitive match.
    r = client.get("/api/ec-companies", params={"legal_status": "activa"})
    assert r.status_code == 200, r.text
    assert {c["ruc"] for c in r.json()["items"]} == {"1791111111001", "0992222222001"}

    # has_phone=true keeps only rows with a non-empty phone.
    r = client.get("/api/ec-companies", params={"has_phone": "true"})
    assert {c["ruc"] for c in r.json()["items"]} == {"1791111111001", "1793333333001"}

    # city: partial, case-insensitive.
    r = client.get("/api/ec-companies", params={"city": "quito"})
    assert {c["ruc"] for c in r.json()["items"]} == {"1791111111001", "1793333333001"}

    # Params combine (AND): active companies in Quito.
    r = client.get(
        "/api/ec-companies", params={"city": "quito", "legal_status": "ACTIVA"}
    )
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "CALLCENTER ACTIVO SA"


def test_list_orders_by_precomputed_genesys_score(_live_app, client):
    app, _c = _live_app
    _seed_directory(app.state.container)

    r = client.get("/api/ec-companies", params={"order_by": "genesys_score"})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    # DB orders by the precomputed column desc, NULLs last: 95, 50, 10, None.
    assert [c["ruc"] for c in items] == [
        "1791111111001",
        "1793333333001",
        "0992222222001",
        "1794444444001",
    ]
    # The serialized score is the SAME precomputed column (not a live
    # recomputation): the wholesale giant keeps its low stored score even
    # though its size would live-score differently.
    assert items[0]["genesys_score"] == 95
    assert items[1]["genesys_score"] == 50
    assert items[2]["genesys_score"] == 10
    # Row without a precomputed score falls back to the live computation.
    from app.domain.services.genesys_fit import score_genesys_fit

    live = score_genesys_fit(
        activity="ACTIVIDADES DE CENTROS DE LLAMADAS.", employees=20, revenue=100_000.0
    )
    assert items[3]["genesys_score"] == live.score


def test_list_exclude_defunct_query_param(_live_app, client):
    app, _c = _live_app
    _seed_directory(app.state.container)

    # Default (no param): dead companies still listed — backwards compatible.
    r = client.get("/api/ec-companies")
    assert r.json()["total"] == 4

    if "exclude_defunct" not in EcCompanyFilter.__dataclass_fields__:
        pytest.skip(
            "EcCompanyFilter.exclude_defunct not landed yet (parallel change);"
            " router accepts the param but cannot forward it"
        )

    # exclude_defunct=true hides the dissolved/liquidated row but KEEPS rows
    # whose SITUACIÓN LEGAL is unknown (None ≠ defunct).
    r = client.get("/api/ec-companies", params={"exclude_defunct": "true"})
    assert r.status_code == 200, r.text
    rucs = {c["ruc"] for c in r.json()["items"]}
    assert "1793333333001" not in rucs
    assert rucs == {"1791111111001", "0992222222001", "1794444444001"}


def test_chat_response_populates_filter_chips(_live_app, client):
    """The applied_filter in the chat response must carry the directory-era
    fields (legal_status / has_phone / city / exclude_defunct) — otherwise the
    front's "solo activas" / "en Quito" / "con teléfono" chips never render."""
    app, _c = _live_app
    container = app.state.container
    _seed_directory(container)

    class _ScriptedLLM:
        """Returns a fixed filter JSON so the test controls exactly which
        fields the chat applies (independent of prompt/fallback tweaks)."""

        name = "scripted"

        def complete(self, prompt: str, **kwargs) -> str:
            return (
                '{"kind": "sector", "q": "llamadas", "city": "Quito",'
                ' "legal_status": "ACTIVA", "has_phone": true,'
                ' "order_by": "revenue",'
                ' "intent": "call centers activos en Quito con teléfono"}'
            )

    from app.application.agents.search_orchestrator import SearchOrchestrator
    from app.application.use_cases.conversational_search import (
        ConversationalCompanySearch,
    )

    original = container.conversational_search_uc
    # The scripted reply is a LEGACY single-object filter (no "tasks" array):
    # the planner must tolerate it and treat it as the one task of the plan.
    container.conversational_search_uc = ConversationalCompanySearch(
        SearchOrchestrator(_ScriptedLLM(), container.ec_companies_repo),
        container.search_conversations_repo,
    )
    try:
        r = client.post(
            "/api/ec-companies/chat",
            json={"message": "call centers activos en Quito con teléfono"},
        )
    finally:
        container.conversational_search_uc = original

    assert r.status_code == 200, r.text
    body = r.json()
    chips = body["applied_filter"]
    assert chips["legal_status"] == "ACTIVA"
    assert chips["has_phone"] is True
    assert chips["city"] == "Quito"
    # Present and boolean regardless of whether the parallel EcCompanyFilter
    # change has landed (its value semantics belong to that change).
    assert chips["exclude_defunct"] in (True, False)
    # And the filter really ran: only the active Quito call center with a
    # phone matches ("SIN DIRECTORIO SA" also matches q but has no phone).
    assert body["total"] == 1
    assert body["results"][0]["name"] == "CALLCENTER ACTIVO SA"
    # The turn was stored in a thread: user (seq 1) + assistant (seq 2).
    assert body["conversation_id"]
    assert body["seq"] == 2
    assert len(body["tasks"]) == 1
    assert body["tasks"][0]["applied_filter"]["city"] == "Quito"


def test_chat_search_returns_focused_results(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    # Test env runs the FakeLLM → keyword fallback: the message becomes the
    # free-text query, which matches the seeded company's activity text.
    r = client.post("/api/ec-companies/chat", json={"message": "llamadas"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1
    assert body["results"][0]["name"] == "CONTACT CENTER GUAYAS SA"
    assert body["applied_filter"]["q"] == "llamadas"
    assert "answer" in body and body["answer"]


def test_chat_thread_persists_history_and_sequence(_live_app, client):
    """Every chat turn lives in a persistent conversation: consecutive seq
    numbers, replayable via the conversations endpoints, workspace-scoped."""
    app, _c = _live_app
    _seed(app.state.container)

    # Turn 1 opens the thread: user=seq 1, assistant=seq 2.
    r1 = client.post("/api/ec-companies/chat", json={"message": "llamadas"})
    assert r1.status_code == 200, r1.text
    conv_id = r1.json()["conversation_id"]
    assert conv_id
    assert r1.json()["seq"] == 2

    # Turn 2 continues the SAME thread: seq 3 (user) + 4 (assistant).
    r2 = client.post(
        "/api/ec-companies/chat",
        json={"message": "informática", "conversation_id": conv_id},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["conversation_id"] == conv_id
    assert r2.json()["seq"] == 4

    # The thread lists for the workspace…
    listing = client.get("/api/ec-companies/chat/conversations")
    assert listing.status_code == 200, listing.text
    row = next(
        (c for c in listing.json()["items"] if c["id"] == conv_id), None
    )
    assert row is not None and row["message_count"] == 4

    # …and replays in exact sequence, with roles and stored payloads.
    detail = client.get(f"/api/ec-companies/chat/conversations/{conv_id}")
    assert detail.status_code == 200, detail.text
    msgs = detail.json()["messages"]
    assert [m["seq"] for m in msgs] == [1, 2, 3, 4]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[0]["content"] == "llamadas"
    assert msgs[1]["payload"]["tasks"][0]["total"] == 1
    assert msgs[1]["payload"]["tasks"][0]["results"][0]["ruc"] == "0990098765001"

    # Unknown/foreign thread → 404, both to read and to continue.
    assert (
        client.get("/api/ec-companies/chat/conversations/ajena").status_code == 404
    )
    r3 = client.post(
        "/api/ec-companies/chat",
        json={"message": "hola", "conversation_id": "ajena"},
    )
    assert r3.status_code == 404
