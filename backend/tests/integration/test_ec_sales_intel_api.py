"""Integration tests: ficha de venta by RUC (POST /api/ec-companies/{ruc}/sales-intel)
and the chat's "investigar" turn on top of it."""
from __future__ import annotations

from app.domain.entities.ec_company import EcCompany

_RUC = "1790077777001"

# The exact SalesIntelOut contract the frontend builds against.
_CONTRACT = {
    "status", "message", "suggested_domain", "commercial_name", "ruc",
    "company_id", "name", "domain", "account_band", "summary", "fit_score",
    "fit_reason", "suggested_approach", "pain_hypothesis", "value_hypothesis",
    "discovery_questions", "technologies", "tech_verdict", "findings", "gaps",
    "web_evidence", "buy_signals", "signals_summary", "contacts", "evidence",
    "researched_at",
}


def _seed(container) -> None:
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [
            EcCompany(
                ruc=_RUC,
                name="RETAIL ANDINO SA",
                province="PICHINCHA",
                activity="VENTA AL POR MENOR EN COMERCIOS NO ESPECIALIZADOS.",
                fiscal_year=2025,
                revenue=9_000_000.0,
                employees=320,
                legal_rep_name="PEREZ LOPEZ ANA MARIA",
                legal_rep_title="GERENTE GENERAL",
            )
        ]
    )


def test_sales_intel_with_domain_investigates_then_serves_the_cache(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)

    r = client.post(
        f"/api/ec-companies/{_RUC}/sales-intel", json={"domain": "retailandino.example"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == _CONTRACT
    assert body["status"] == "ok"
    assert body["ruc"] == _RUC
    assert body["domain"] == "retailandino.example"
    assert body["company_id"]
    assert body["account_band"] in {"A+", "A", "B", "C"}
    assert body["researched_at"]  # the investigation ran
    assert isinstance(body["findings"], list) and isinstance(body["gaps"], list)
    assert body["web_evidence"] in (True, False)
    # The registry's legal representative (a GERENTE GENERAL) is on the ficha.
    names = [c["name"] for c in body["contacts"]]
    assert "Perez Lopez Ana Maria" in names
    assert body["message"].startswith("Investigué a")

    # The account is the TargetCompany the UI opens at /companies/{id}.
    detail = client.get(f"/api/companies/{body['company_id']}")
    assert detail.status_code == 200
    assert detail.json()["firmographics"]["supercias"]["ruc"] == _RUC

    # Second call: same account (found by RUC, no domain needed) and served
    # from storage — no second investigation.
    again = client.post(f"/api/ec-companies/{_RUC}/sales-intel")
    assert again.status_code == 200, again.text
    cached = again.json()
    assert cached["company_id"] == body["company_id"]
    assert cached["researched_at"] == body["researched_at"]
    assert "guardada" in cached["message"]

    # refresh=true re-investigates the same account.
    fresh = client.post(f"/api/ec-companies/{_RUC}/sales-intel?refresh=true").json()
    assert fresh["company_id"] == body["company_id"]
    assert fresh["message"].startswith("Investigué a")


def test_sales_intel_reads_the_investigation_findings_tolerantly(_live_app, client):
    app, _c = _live_app
    container = app.state.container
    _seed(container)
    first = client.post(
        f"/api/ec-companies/{_RUC}/sales-intel", json={"domain": "retailandino.example"}
    ).json()
    company = container.target_companies_repo.get(first["company_id"])

    company.firmographics = {
        **company.firmographics,
        "sales_intel": {
            "findings": [
                {"topic": "plataforma", "finding": "Usa una central IP propia.",
                 "confidence": "media", "source": "https://retailandino.example"},
                {"topic": "canales"},  # malformed: no finding → skipped
                "basura",
            ],
            "gaps": ["No se encontró el volumen de llamadas", 3],
            "web_evidence": True,
        },
    }
    container.target_companies_repo.update(company)
    body = client.post(f"/api/ec-companies/{_RUC}/sales-intel").json()
    assert body["findings"] == [
        {"topic": "plataforma", "finding": "Usa una central IP propia.",
         "confidence": "media", "source": "https://retailandino.example"}
    ]
    assert body["gaps"] == ["No se encontró el volumen de llamadas"]
    assert body["web_evidence"] is True

    company.firmographics = {**company.firmographics, "sales_intel": "no es un dict"}
    container.target_companies_repo.update(company)
    body = client.post(f"/api/ec-companies/{_RUC}/sales-intel").json()
    assert (body["findings"], body["gaps"], body["web_evidence"]) == ([], [], False)


class _UnverifiedIdentity:
    """Offline stand-in for the website resolver: finds a candidate site but
    cannot confirm it is the Ecuadorian company's (no network in tests)."""

    def resolve(self, *, name, ruc="", province="", activity=""):
        from app.application.use_cases.resolve_ec_identity import EcIdentity

        return EcIdentity(
            commercial_name="Sin Sitio", domain="sinsitio.example", verified=False
        )


def test_sales_intel_without_confirmed_site_answers_needs_domain(
    _live_app, client, monkeypatch
):
    app, _c = _live_app
    container = app.state.container
    monkeypatch.setattr(
        container.prospect_ec_company_uc, "_identity", _UnverifiedIdentity()
    )
    container.ec_companies_repo.clear()
    container.ec_companies_repo.add_many(
        [EcCompany(ruc="0990088888001", name="SIN SITIO CONOCIDO SA", province="GUAYAS")]
    )

    r = client.post("/api/ec-companies/0990088888001/sales-intel")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == _CONTRACT
    assert body["status"] == "needs_domain"
    assert body["company_id"] is None
    assert body["researched_at"] is None
    assert "sitio" in body["message"]
    assert body["suggested_domain"] == "sinsitio.example"
    assert body["commercial_name"] == "Sin Sitio"


def test_sales_intel_unknown_ruc_and_bad_domain(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)
    assert client.post("/api/ec-companies/0000000000000/sales-intel").status_code == 404
    bad = client.post(f"/api/ec-companies/{_RUC}/sales-intel", json={"domain": "hola"})
    assert bad.status_code in (400, 422)


def test_sales_intel_requires_auth(anon_client):
    assert anon_client.post(f"/api/ec-companies/{_RUC}/sales-intel").status_code == 401


def test_chat_investigar_turn_carries_the_ficha_live_and_persisted(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)
    # Make sure the account exists (an explicit domain skips site discovery).
    client.post(
        f"/api/ec-companies/{_RUC}/sales-intel", json={"domain": "retailandino.example"}
    )

    # The chip wording runs the investigation deterministically (fake LLM).
    r = client.post(
        "/api/ec-companies/chat",
        json={"message": "Investiga a RETAIL ANDINO SA para venta"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "consultar"
    task = body["tasks"][0]
    assert task["kind"] == "investigar"
    assert task["sales_intel"]["status"] == "ok"
    assert set(task["sales_intel"]) == _CONTRACT
    assert task["results"][0]["ruc"] == _RUC
    assert "Prepárame la llamada con RETAIL ANDINO SA" in body["suggestions"]

    # Reopening the thread replays the ficha from the stored payload.
    conv = client.get(f"/api/ec-companies/chat/conversations/{body['conversation_id']}").json()
    stored = conv["messages"][-1]["payload"]["tasks"][0]
    assert stored["kind"] == "investigar"
    assert stored["sales_intel"]["company_id"] == task["sales_intel"]["company_id"]


def test_chat_search_tasks_report_their_kind(_live_app, client):
    app, _c = _live_app
    _seed(app.state.container)
    body = client.post("/api/ec-companies/chat", json={"message": "retail"}).json()
    assert body["tasks"][0]["kind"] in {"sector", "empresa", "analisis"}
    assert body["tasks"][0]["sales_intel"] is None
