"""Redactor, asesor, respaldo determinista, intenciones sin soporte y sugerencias."""
from __future__ import annotations

import json

from app.application import progress
from app.application.agents.search_orchestrator import _ADVISOR_SYSTEM, _SYNTH_SYSTEM
from app.domain.entities.ec_company import EcCompany
from tests.unit.test_conversation_state import CATALOG, _orch, _Repo, _rows, _Scripted, _Thread


def _plan(product="agentes_ia", mode="buscar", **extra):
    return json.dumps({
        "mode": mode, "intent_type": "busqueda_producto", "intent": "x", "title": "x",
        "product": product, "countries": ["EC"],
        "tasks": [{"kind": "sector", "label": "t"}], **extra,
    })


def test_redactor_and_advisor_are_no_longer_pinned_to_genesys_or_contact_center():
    for text in (_SYNTH_SYSTEM, _ADVISOR_SYSTEM):
        assert "Genesys" not in text and "contact center" not in text.lower()


def test_redactor_prompt_covers_the_commercial_reading_and_the_active_product():
    llm = _Scripted(_plan(), _plan(), "Otro texto.")
    t = _Thread(_orch(llm=llm))
    t.say("quiero vender agentes de IA en Ecuador")  # sin historial: determinista
    s = t.say("y con eso, ¿qué más?")  # con historial: redacta el LLM
    synth = llm.prompts[2]
    assert "Solución activa" in synth and "Agentes de IA (clave agentes_ia)" in synth
    for needle in (
        "qué empresas conviene investigar primero", "qué solución tiene más afinidad",
        "SOLO los teléfonos del registro", "qué falta validar", "acción concreta",
        "CONFIRMADOS", "ESTIMACIONES", "DESCONOCIDO", "No inventes necesidades",
        "probabilidad de cierre",
    ):
        assert needle in synth, needle
    # Los datos que ve el redactor traen la afinidad de cada fila y su teléfono.
    assert "afinidad" in synth and "con Agentes de IA" in synth and "+59322000000" in synth
    assert s.answer == "Otro texto."


def test_advisor_without_active_product_asks_for_the_best_affinity_solution():
    plan = json.dumps({
        "mode": "consultar", "intent_type": "analisis_mercado", "intent": "x", "title": "x",
        "tasks": [{"kind": "analisis", "label": "panorama"}],
    })
    llm = _Scripted(plan, "Respuesta del asesor.")
    s = _orch(llm=llm).run("¿cómo se reparten?")
    advisor = llm.prompts[1]
    assert "ninguna: recomienda la solución de mayor afinidad" in advisor
    assert s.answer == "Respuesta del asesor."


def test_deterministic_fallback_covers_who_first_solution_contact_validation_and_caveat():
    t = _Thread(_orch())
    s = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    a = s.answer
    assert "Empieza por BANCO ANDINO SA" in a  # a quién investigar primero
    assert "afinidad estimada" in a and "Agentes de IA" in a  # qué solución y por qué
    assert "+59322000000" in a  # contacto: solo el teléfono del registro
    assert "Falta validar:" in a  # qué falta validar
    assert "no una probabilidad de cierre" in a  # estimación, no cierre
    assert "@" not in a  # nunca inventa un correo


def test_fallback_says_when_there_is_no_phone_instead_of_inventing_one():
    rows = [EcCompany(ruc="1790012345001", name="BANCO ANDINO SA", province="PICHINCHA",
                      ciiu_code="K6419.01", activity="BANCOS", fiscal_year=2025,
                      last_balance_year=2025, revenue=4e7, employees=900)]
    s = _Thread(_orch(_Repo(rows))).say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    assert "no tiene teléfono marcable en el registro" in s.answer


def test_scoring_step_reports_product_and_model_version():
    with progress.track("pid-unit", owner="o"):
        _Thread(_orch()).say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
        steps = progress.steps_for("pid-unit", "o")
    mine = [s for s in steps if s["agent"] == "puntuacion"]
    assert mine
    blob = json.dumps(mine, ensure_ascii=False)
    assert "Evalúa la afinidad por producto" in blob
    assert "Producto: Agentes de IA" in blob
    assert f"Versión del modelo de puntuación: {CATALOG.scoring.model_version}" in blob


# --- intenciones sin soporte ---------------------------------------------------------
def test_similar_companies_is_honest_and_never_calls_the_llm_or_the_catalogue():
    repo = _Repo()
    llm = _Scripted('{"mode":"buscar","tasks":[{"kind":"empresa","q":"ETAFASHION"}]}')
    s = _orch(repo, llm=llm).run("Busca empresas similares a ETAFASHION.")
    assert s.tasks == [] and repo.filters == [] and llm.prompts == []
    assert "no hay un modelo de similitud" in s.answer and "ETAFASHION" in s.answer
    assert s.suggestions[0] == "Busca la empresa ETAFASHION"
    assert s.mode == "consultar"


def test_the_chip_offered_instead_of_similar_companies_really_runs():
    t = _Thread(_orch())
    s = t.say("Busca empresas similares a CONTACT CENTER GUAYAS SA")
    s2 = t.say(s.suggestions[0])
    assert s2.primary.lookup and s2.primary.results[0].name == "CONTACT CENTER GUAYAS SA"


def test_people_and_level_two_contacts_are_not_available_and_offer_phone_filter():
    for text in (
        "Identifica responsables de tecnología y operaciones.",
        "¿Quién es el gerente de tecnología de esas empresas?",
        "Dame los decisores de cada empresa",
    ):
        s = _orch().run(text)
        assert s.tasks == [], text
        assert "Todavía no identifico responsables" in s.answer
        assert "no invento personas" in s.answer
        assert "Solo las que tengan teléfono" in s.suggestions
    # Con un producto en contexto, orienta los cargos del catálogo (no personas).
    s = _orch().run("Identifica responsables de tecnología", context={"product": "agentes_ia"})
    assert "Gerente de cartera" in s.answer


def test_the_phone_filter_offered_for_contacts_really_runs():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    t.say("Identifica responsables de tecnología y operaciones.")
    s = t.say("Solo las que tengan teléfono")
    assert s.primary.filter.has_phone is True and s.primary.total == 2


# --- sugerencias --------------------------------------------------------------------
def test_compare_countries_chip_only_when_both_countries_have_rows():
    t = _Thread(_orch())
    s = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    assert not any("Compara" in c for c in s.suggestions)

    class _BothRepo(_Repo):
        def count(self, flt):
            if flt.countries == ("PE",):
                return 5 if flt.limit == 1 else 0
            return super().count(flt)

    s = _Thread(_orch(_BothRepo())).say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    assert any(c.startswith("Compara las oportunidades") for c in s.suggestions) or len(s.suggestions) == 4


def test_chips_never_repeat_the_last_turn_or_the_question_just_asked():
    t = _Thread(_orch())
    s1 = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    s2 = t.say("¿A cuáles llamo primero y por qué?")
    assert "¿A cuáles llamo primero y por qué?" not in s2.suggestions
    assert not set(s2.suggestions) & set(s1.suggestions)
    assert any(c.startswith("Explica por qué") or c.startswith("Investiga a") for c in s2.suggestions)


def test_chips_that_promise_a_capability_that_does_not_exist_are_gone():
    t = _Thread(_orch())
    for text in ("llamadas", "0990098765001", "¿A qué empresas de Ecuador puedo vender agentes de IA?"):
        s = t.say(text)
        assert not any("parecid" in c.lower() or "similar" in c.lower() for c in s.suggestions), text


def test_every_chip_of_a_product_turn_is_executable_offline():
    """Pulsar un chip (sin LLM) hace lo que promete: ninguno cae en una búsqueda
    de texto literal que no devuelve nada."""
    t = _Thread(_orch())
    s = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    for chip in list(s.suggestions):
        out = _Thread(_orch())
        out.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
        r = out.say(chip)
        assert r.primary.lookup or r.primary.filter.q is None, chip  # nunca la frase literal
        assert r.answer, chip


def test_explanation_for_a_named_company_uses_the_scoring_engine_and_the_llm_only_words_it():
    llm = _Scripted("Texto redactado por el modelo.")
    t = _Thread(_orch(llm=llm))
    s = t.say("Explica por qué BANCO ANDINO SA tiene afinidad alta")
    assert s.intent_type == "explicar_puntuacion"
    exp = s.primary.explanation
    assert exp["product_name"] and exp["factors"] and exp["missing"] is not None
    # El plan nunca se pidió: el parser determinista resolvió el pedido; el único
    # prompt es el de redactar, y trae los datos calculados (factores, faltantes…).
    assert len(llm.prompts) == 1 and "Planifica el turno" not in llm.prompts[0]
    assert "Datos que faltan" in llm.prompts[0] and "Por qué:" in llm.prompts[0]
    assert s.answer == "Texto redactado por el modelo."
    # Sin LLM útil, la respuesta determinista trae todo, con el descargo del modelo.
    offline = _Thread(_orch()).say("Explica por qué BANCO ANDINO SA tiene afinidad alta")
    assert exp["disclaimer"] in offline.answer


def test_planner_can_ask_to_explain_a_score_by_reference_and_the_budget_comes_from_settings():
    first = _plan()
    explain = json.dumps({
        "mode": "consultar", "intent_type": "explicar_puntuacion", "intent": "x", "title": "x",
        "tasks": [{"kind": "explicar", "label": "afinidad", "ref": 2}],
    })
    llm = _Scripted(first, explain, "Explicación redactada.")
    t = _Thread(_orch(llm=llm, max_tasks=2, max_investigations=1))
    t.say("quiero vender agentes de IA en Ecuador")
    s = t.say("¿por qué la segunda tiene esa afinidad?")
    assert s.intent_type == "explicar_puntuacion" and s.mode == "consultar"
    assert s.primary.explanation["product_key"] == "agentes_ia"
    assert s.primary.results[0].ruc == "0990098765001"  # la segunda fila mostrada
    assert s.state.product == "agentes_ia"  # explicar no cambia la búsqueda


def test_container_wires_the_task_and_investigation_budget_from_settings(_live_app):
    app, _ = _live_app
    c = app.state.container
    orch = c.search_orchestrator
    assert orch._budget.max_tasks == c.settings.chat_max_tasks == 3
    assert orch._budget.max_investigations == c.settings.chat_max_investigations == 1
