"""POST /ec-companies/chat de la iteración 1: producto, patch, context, estado,
paginación, puntuación por fila y las consultas del documento de requisitos
(con el LLM de prueba, es decir, el modo sin LLM)."""
from __future__ import annotations

from app.application import progress
from app.domain.entities.ec_company import EcCompany
from app.infrastructure.scoring.runner import score_catalog

CHAT = "/api/ec-companies/chat"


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


def _say(client, message, conv=None, **extra):
    r = client.post(CHAT, json={"message": message, "conversation_id": conv, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _filters(body) -> dict:
    return {f["field"]: (f["value"], f["origin"]) for f in body["state"]["filters"]}


# --- forma del contrato --------------------------------------------------------------
def test_product_query_returns_state_scores_and_insight_in_the_contract_shape(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?")

    st = b["state"]
    assert set(st) == {
        "objective", "product", "use_case", "countries", "filters", "order_by",
        "result_set_id", "selected", "excluded",
    }
    assert (st["product"], st["countries"], st["order_by"]) == ("agentes_ia", ["EC"], "priority")
    assert set(st["filters"][0]) == {"field", "label", "value", "origin", "removable"}
    f = _filters(b)
    assert f["product"] == ("agentes_ia", "user") and f["exclude_defunct"] == (True, "default")

    task = b["tasks"][0]
    assert (task["offset"], task["limit"], task["has_more"]) == (0, 20, False)
    ins = task["insight"]
    assert ins["by_country"] == [["EC", 3]]
    assert isinstance(ins["high_affinity"], int) and ins["high_affinity"] >= 1
    assert "with_people" in ins and ins["with_people"] is None  # null, no 0

    # Cada fila trae país, moneda, mejor producto y la puntuación del producto activo.
    names = [r["name"] for r in b["results"]]
    assert names[0] == "BANCO ANDINO SA"  # ordenado por prioridad del producto
    row = b["results"][0]
    assert (row["country"], row["currency"]) == ("EC", "USD")
    assert row["best_product"]["product_key"]
    assert row["product_score"]["product_key"] == "agentes_ia"
    assert b["applied_filter"]["product"] == "agentes_ia"
    assert "afinidad" in b["answer"].lower()


def test_rows_without_an_active_product_have_best_product_only(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b = _say(client, "llamadas")
    row = b["results"][0]
    assert row["best_product"] is not None and row["product_score"] is None


def test_scoring_progress_step_is_emitted_with_product_and_model_version(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    with progress.track("pid-test", owner="u"):
        _say_via_use_case(app.state.container, "¿A qué empresas de Ecuador puedo vender agentes de IA?")
        steps = progress.steps_for("pid-test", "u")
    agents = [s["agent"] for s in steps]
    assert "puntuacion" in agents and agents.index("catalogo") < agents.index("puntuacion")
    text = " ".join(str(s) for s in steps if s["agent"] == "puntuacion")
    assert "Evalúa la afinidad por producto" in text
    assert "Agentes de IA" in text and "scoring-" in text


def _say_via_use_case(container, message):
    return container.conversational_search_uc.execute(workspace_id="ws-test", message=message)


# --- las consultas del documento de requisitos ---------------------------------------
def test_requirement_queries_work_or_answer_not_available(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)

    # 1. Producto + país: funciona.
    b1 = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?")
    conv = b1["conversation_id"]
    assert b1["total"] == 3

    # 2. Cooperativas de Perú: fuente no disponible, no "sin resultados".
    b2 = _say(client, "Busca cooperativas de Perú con potencial para automatizar cobranzas.", conv)
    assert b2["total"] == 0
    assert b2["applied_filter"]["coverage_note"] == "Aún no hay catálogo de empresas de Perú cargado."
    assert b2["state"]["use_case"] == "cobranzas" and b2["state"]["countries"] == ["PE"]
    assert "Perú" in b2["answer"]

    # 3. Retail en Quito y Lima: una tarea por país; Lima sin datos.
    b3 = _say(client, "Encuentra empresas de retail en Quito y Lima.", conv)
    assert [t["applied_filter"]["countries"] for t in b3["tasks"]] == [["EC"], ["PE"]]
    assert b3["tasks"][1]["applied_filter"]["coverage_note"]

    # 4. Sectores con más oportunidad para Genesys: análisis con el producto.
    b4 = _say(client, "¿Qué sectores tienen mayor oportunidad comercial para Genesys?", conv)
    assert b4["state"]["product"] == "genesys_cloud_cx"
    assert b4["tasks"][0]["insight"]["high_affinity"] >= 1
    assert b4["intent_type"] == "analisis_mercado"

    # 5. Empresas similares: NO disponible, con una acción real.
    b5 = _say(client, "Busca empresas similares a ETAFASHION.", conv)
    assert b5["tasks"] == [] and b5["results"] == []
    assert "no hay un modelo de similitud" in b5["answer"]
    assert "Busca la empresa ETAFASHION" in b5["suggestions"]
    assert not any("parecidas" in s for s in b5["suggestions"])

    # 6. A cuáles llamar primero: responde con lo ya mostrado, con prioridad y teléfono.
    b6 = _say(client, "¿A cuáles debería llamar primero?", conv)
    assert b6["tasks"] == [] and b6["intent_type"] == "priorizacion"
    assert b6["answer"].startswith("Empieza por: 1) BANCO ANDINO SA")
    assert "+59322000000" in b6["answer"]

    # 7. De esas, con teléfono y correo: aplica teléfono y avisa que no hay correo.
    b7 = _say(client, "De esas empresas, muestra únicamente las que tengan teléfono y correo corporativo.", conv)
    assert b7["intent_type"] == "refinamiento"
    assert _filters(b7)["has_phone"] == (True, "user")
    assert all(r["phone"] for r in b7["results"]) and b7["total"] == 2
    assert any("correo" in n for n in b7["tasks"][0]["notes"])
    assert "correo" in b7["answer"]

    # 8. Responsables: NO disponible, sin inventar personas.
    b8 = _say(client, "Identifica responsables de tecnología y operaciones.", conv)
    assert b8["tasks"] == [] and "Todavía no identifico responsables" in b8["answer"]
    assert "Solo las que tengan teléfono" in b8["suggestions"]

    # 9. Ecuador vs Perú: dice que no se puede comparar y no sugiere comparar.
    b9 = _say(client, "Compara las oportunidades comerciales de Ecuador y Perú.", conv)
    assert [t["applied_filter"]["countries"] for t in b9["tasks"]] == [["EC"], ["PE"]]
    assert "no puedo comparar" in b9["answer"]
    assert not any("Compara" in s for s in b9["suggestions"])  # Perú no tiene datos

    # 10. Qué productos ofrecer: de la lista mostrada, con la de mayor afinidad.
    b10 = _say(client, "¿Qué productos de SETEINFO podría ofrecer a estas empresas?", conv)
    assert b10["intent_type"] == "recomendacion" and b10["tasks"] == []
    assert "mayor afinidad" in b10["answer"] and "no probabilidad de cierre" in b10["answer"]


def test_suggestions_are_product_aware_and_not_repeated(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b1 = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?")
    s1 = b1["suggestions"]
    assert "Solo las que tengan teléfono" in s1
    assert any(s.startswith("De esas, solo las de afinidad alta") for s in s1)
    assert "¿A cuáles llamo primero y por qué?" in s1
    assert len(s1) == len(set(s1)) <= 4
    # Ecuador vs Perú solo se ofrece si ambos tienen datos: hoy no.
    assert not any("Compara" in s for s in s1)
    b2 = _say(client, "Solo las que tengan teléfono", b1["conversation_id"])
    assert not set(b2["suggestions"]) & set(s1)  # nada de lo ofrecido antes se repite


def test_explain_score_is_deterministic_and_complete(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b1 = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?")
    q = next(s for s in b1["suggestions"] if s.startswith("Explica por qué"))
    assert q == "Explica por qué BANCO ANDINO SA tiene afinidad alta"
    b = _say(client, q, b1["conversation_id"])
    exp = b["tasks"][0]["score_explanation"]
    assert exp["product_key"] == "agentes_ia" and exp["affinity"] >= 65
    assert exp["factors"] and exp["available"] and "disclaimer" in exp and exp["model_version"]
    assert b["intent_type"] == "explicar_puntuacion"
    for needle in ("BANCO ANDINO SA", "Por qué:", "Datos que faltan", "no es probabilidad de cierre"):
        assert needle in b["answer"], needle
    # "la primera" también resuelve la referencia.
    b2 = _say(client, "¿Por qué la primera tiene afinidad alta?", b1["conversation_id"])
    assert b2["tasks"][0]["score_explanation"]["product_key"] == "agentes_ia"
    # Una empresa que no existe no inventa una puntuación.
    b3 = _say(client, "Explica por qué EMPRESA FANTASMA tiene afinidad alta")
    assert b3["tasks"][0]["score_explanation"] is None and "No encontré" in b3["answer"]


# --- patch y context ---------------------------------------------------------------
def test_patch_requery_without_planner_and_thread_content(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b1 = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?")
    conv = b1["conversation_id"]
    r = client.post(CHAT, json={
        "message": "", "conversation_id": conv,
        "patch": {"set": {"province": "Pichincha"}, "select": ["1790012345001"], "offset": 0},
    })
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["total"] == 1 and b["results"][0]["ruc"] == "1790012345001"
    f = _filters(b)
    assert f["province"] == ("PICHINCHA", "user") and f["product"] == ("agentes_ia", "inherited")
    assert b["state"]["selected"] == ["1790012345001"]
    assert b["state"]["result_set_id"] != b1["state"]["result_set_id"]

    # Quitar el filtro vuelve al conjunto anterior, y el turno queda legible en el hilo.
    r = client.post(CHAT, json={"conversation_id": conv, "patch": {"remove": ["province"]}})
    assert r.status_code == 200, r.text
    b3 = r.json()
    assert b3["total"] == 3
    assert b3["state"]["result_set_id"] == b1["state"]["result_set_id"]  # mismos filtros
    assert b3["state"]["selected"] == ["1790012345001"]  # la selección sobrevive

    thread = client.get(f"/api/ec-companies/chat/conversations/{conv}").json()
    users = [m["content"] for m in thread["messages"] if m["role"] == "user"]
    assert users[1].startswith("Cambiar filtro: provincia")
    assert users[2] == "Quitar filtro: provincia"
    assert thread["messages"][-1]["payload"]["state"]["selected"] == ["1790012345001"]


def test_patch_pagination(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b1 = _say(client, "¿A qué empresas de Ecuador puedo vender agentes de IA?", limit=2)
    assert b1["tasks"][0]["has_more"] is True and len(b1["results"]) == 2
    r = client.post(CHAT, json={"conversation_id": b1["conversation_id"], "limit": 2, "patch": {"offset": 2}})
    b2 = r.json()
    assert (b2["tasks"][0]["offset"], b2["tasks"][0]["has_more"], len(b2["results"])) == (2, False, 1)
    assert b2["total"] == 3


def test_unknown_patch_field_is_422(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    for patch in (
        {"set": {"drop_table": "x"}},
        {"remove": ["password"]},
        {"set": {"order_by": "x; drop table"}},
        {"set": {"province": "Atlantis"}},
        {"select": ["abc"]},
        {"bogus": 1},
    ):
        r = client.post(CHAT, json={"message": "", "patch": patch})
        assert r.status_code == 422, (patch, r.text)
    # message + patch es ambiguo; ni uno ni otro, también.
    assert client.post(CHAT, json={"message": "hola", "patch": {"offset": 1}}).status_code == 422
    assert client.post(CHAT, json={"message": ""}).status_code == 422
    # Un patch sobre una conversación ajena es 404, no 403.
    assert client.post(CHAT, json={"conversation_id": "no-existe", "patch": {"offset": 1}}).status_code == 404


def test_context_is_a_user_filter_unless_the_message_contradicts_it(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b = _say(client, "llamadas", context={"countries": ["EC"], "product": "agentes_ia"})
    f = _filters(b)
    assert f["country"] == ("EC", "user") and f["product"] == ("agentes_ia", "user")
    assert b["applied_filter"]["product"] == "agentes_ia"
    assert b["results"][0]["product_score"]["product_key"] == "agentes_ia"
    # El mensaje manda cuando dice otra cosa.
    b = _say(client, "¿a qué empresas de Perú puedo vender Genesys?",
             context={"countries": ["EC"], "product": "agentes_ia"})
    assert b["state"]["countries"] == ["PE"] and b["state"]["product"] == "genesys_cloud_cx"
    # Un context inválido es 422.
    for ctx in ({"countries": ["US"]}, {"product": "inventado"}, {"otra": 1}):
        r = client.post(CHAT, json={"message": "bancos", "context": ctx})
        assert r.status_code == 422, (ctx, r.text)


def test_old_clients_without_the_new_fields_still_work(_live_app, client):
    app, _ = _live_app
    _seed(app.state.container)
    b = _say(client, "llamadas")
    assert b["total"] == 1 and b["results"][0]["name"] == "CONTACT CENTER GUAYAS SA"
    assert b["state"]["filters"]  # aditivo: el estado siempre viaja
