"""API de descubrimiento: catálogo de productos, listado con puntuación por
producto y detalle con oportunidades (contrato de la iteración 1)."""
from __future__ import annotations

from app.domain.entities.ec_company import EcCompany
from app.infrastructure.scoring.runner import score_catalog

KEYS = [
    "genesys_cloud_cx", "agentes_ia", "socialhub", "smartnoc",
    "cx_video", "cloud_code", "consultoria_cx", "contact_center_bpo",
]


def _seed(container, *, score: bool = True) -> None:
    repo = container.ec_companies_repo
    repo.clear()
    repo.add_many(
        [
            EcCompany(ruc="0990098765001", name="CONTACT CENTER GUAYAS SA", province="GUAYAS",
                      ciiu_code="N8220.01", activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                      fiscal_year=2025, last_balance_year=2025, revenue=8_000_000.0,
                      employees=520, phone="+59342000000"),
            EcCompany(ruc="1790012345001", name="BANCO ANDINO SA", province="PICHINCHA",
                      ciiu_code="K6419.01", activity="OTRO TIPO DE INTERMEDIACION MONETARIA.",
                      fiscal_year=2025, last_balance_year=2025, revenue=40_000_000.0,
                      employees=900, phone="+59322000000"),
            EcCompany(ruc="1390011111001", name="SIN BALANCES SA", province="MANABI"),
        ]
    )
    if score:
        score_catalog(container.session_factory, container.product_catalog.get())


def test_products_catalogue_matches_contract(client):
    r = client.get("/api/products")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == "2026-11-27.1"
    assert [p["key"] for p in body["products"]] == KEYS
    ia = next(p for p in body["products"] if p["key"] == "agentes_ia")
    assert {"key", "name", "description", "use_cases", "departments", "titles"} <= set(ia)
    assert {"key", "name", "description"} == set(ia["use_cases"][0])
    assert "cobranzas" in {u["key"] for u in ia["use_cases"]}
    assert "Jefe de cobranzas" in ia["titles"]
    assert "AIVO" not in r.text.upper()


def test_list_envelope_and_new_row_fields(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    r = client.get("/api/ec-companies", params={"limit": 2, "offset": 1, "order_by": "name",
                                                "descending": False})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["total"], body["offset"], body["limit"]) == (3, 1, 2)
    assert len(body["items"]) == 2
    row = body["items"][0]
    assert (row["country"], row["currency"]) == ("EC", "USD")
    assert row["tax_status"] is None and row["website"] is None
    assert set(row["best_product"]) == {
        "product_key", "product_name", "affinity", "priority", "tier", "confidence"
    }
    assert row["product_score"] is None  # sin producto activo
    assert "genesys_score" in row  # compatibilidad


def test_list_with_active_product_priority_order_and_tier(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    r = client.get("/api/ec-companies",
                   params={"country": "EC", "product": "genesys_cloud_cx", "order_by": "priority"})
    body = r.json()
    prios = [i["product_score"]["priority"] for i in body["items"]]
    assert prios == sorted(prios, reverse=True)
    assert all(i["product_score"]["product_key"] == "genesys_cloud_cx" for i in body["items"])

    r = client.get("/api/ec-companies", params={"product": "genesys_cloud_cx", "min_tier": "alta"})
    items = r.json()["items"]
    assert items and all(i["product_score"]["tier"] == "alta" for i in items)
    assert r.json()["total"] == len(items)


def test_list_without_precomputed_scores_still_has_live_scores(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container, score=False)
    body = client.get("/api/ec-companies", params={"product": "agentes_ia"}).json()
    assert body["total"] == 3
    assert all(i["best_product"] and i["product_score"] for i in body["items"])


def test_has_phone_filter_and_offset(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    body = client.get("/api/ec-companies", params={"has_phone": True}).json()
    assert body["total"] == 2
    page2 = client.get("/api/ec-companies", params={"has_phone": True, "limit": 1, "offset": 1}).json()
    assert page2["total"] == 2 and len(page2["items"]) == 1 and page2["offset"] == 1


def test_peru_is_not_loaded_yet(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    body = client.get("/api/ec-companies", params={"country": "PE"}).json()
    assert body["total"] == 0 and body["items"] == []
    assert body["coverage_note"] == "Aún no hay catálogo de empresas de Perú cargado."
    both = client.get("/api/ec-companies", params={"country": "EC,PE"}).json()
    assert both["total"] == 3 and both["coverage_note"]
    ec = client.get("/api/ec-companies", params={"country": "EC"}).json()
    assert ec["coverage_note"] is None


def test_invalid_params_are_422(client):
    assert client.get("/api/ec-companies", params={"country": "XX"}).status_code == 422
    assert client.get("/api/ec-companies", params={"min_tier": "baja"}).status_code == 422
    assert client.get("/api/ec-companies", params={"product": "nope"}).status_code == 422


def test_detail_has_sorted_full_opportunities(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    r = client.get("/api/ec-companies/1790012345001", params={"country": "EC"})
    assert r.status_code == 200, r.text
    d = r.json()
    ops = d["opportunities"]
    assert sorted(o["product_key"] for o in ops) == sorted(KEYS)
    assert [o["priority"] for o in ops] == sorted((o["priority"] for o in ops), reverse=True)
    first = ops[0]
    assert {"economic_capacity", "contactability", "data_quality", "factors", "available",
            "missing", "needs_validation", "suggested_titles", "model_version",
            "disclaimer", "confidence", "tier"} <= set(first)
    assert first["model_version"] == "scoring-2026-11-27.1"
    assert d["best_product"]["product_key"] == first["product_key"]
    assert d["genesys_tier"]  # campos anteriores intactos


def test_detail_unknown_finances_are_null_not_zero(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    d = client.get("/api/ec-companies/1390011111001").json()  # country por defecto EC
    assert all(o["economic_capacity"] is None for o in d["opportunities"])
    assert d["revenue"] is None


def test_detail_country_scoping_and_404(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    assert client.get("/api/ec-companies/1790012345001", params={"country": "PE"}).status_code == 404
    assert client.get("/api/ec-companies/1790012345001", params={"country": "ZZ"}).status_code == 422
    assert client.get("/api/ec-companies/0000000000000").status_code == 404


def test_products_requires_auth(anon_client):
    assert anon_client.get("/api/products").status_code in (401, 403)
