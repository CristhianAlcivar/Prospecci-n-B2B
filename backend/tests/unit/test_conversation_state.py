"""Memoria estructurada, patch determinista y detección sin LLM del descubrimiento."""
from __future__ import annotations

import json

import pytest

from app.application.agents.search_orchestrator import (
    SearchOrchestrator,
    build_payload,
)
from app.application.discovery.conversation_state import (
    ConversationState,
    state_from_history,
)
from app.application.discovery.patch import apply_patch, describe_patch, parse_patch
from app.application.discovery.resolver import TurnContext
from app.application.discovery.scoring import CompanyScorer
from app.application.errors import ValidationError
from app.config.settings import get_settings
from app.domain.entities.ec_company import EcCompany
from app.domain.entities.search_conversation import SearchChatMessage
from app.domain.repositories.ec_company_repository import EcCompanyInsight
from app.domain.services.geography import detect_cities, detect_countries
from app.domain.services.product_detection import detect_product
from app.infrastructure.context.product_catalog import YamlProductCatalog
from app.infrastructure.llm.fake import FakeLLM

CATALOG = YamlProductCatalog(get_settings().products_config_path).get()


def _rows() -> list[EcCompany]:
    return [
        EcCompany(ruc="1790012345001", name="BANCO ANDINO SA", province="PICHINCHA", city="QUITO",
                  ciiu_code="K6419.01", activity="OTRO TIPO DE INTERMEDIACION MONETARIA.",
                  fiscal_year=2025, last_balance_year=2025, revenue=40_000_000.0, employees=900,
                  phone="+59322000000"),
        EcCompany(ruc="0990098765001", name="CONTACT CENTER GUAYAS SA", province="GUAYAS",
                  ciiu_code="N8220.01", activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
                  fiscal_year=2025, last_balance_year=2025, revenue=8_000_000.0, employees=520,
                  phone="+59342000000"),
        EcCompany(ruc="1390011111001", name="SIN BALANCES SA", province="MANABI"),
    ]


class _Repo:
    def __init__(self, rows=None) -> None:
        self.rows = rows if rows is not None else _rows()
        self.filters = []

    def _matching(self, flt):
        out = list(self.rows)
        if flt.province:
            out = [c for c in out if flt.province.lower() in (c.province or "").lower()]
        if flt.has_phone:
            out = [c for c in out if (c.phone or "").startswith("+")]
        if "PE" in flt.countries and "EC" not in flt.countries:
            return []
        return out

    def list(self, flt):
        self.filters.append(flt)
        return self._matching(flt)[flt.offset : flt.offset + flt.limit]

    def count(self, flt):
        return len(self._matching(flt))

    def scores_for(self, keys):
        return {}

    def insight(self, flt, *, top=6):
        rows = self._matching(flt)
        return EcCompanyInsight(
            total=len(rows), with_phone=sum(1 for c in rows if (c.phone or "").startswith("+")),
            by_country=[("EC", len(rows))] if rows else [], high_affinity=len(rows),
            by_province=[("PICHINCHA", 1)] if rows else [],
        )


def _orch(repo=None, llm=None, **kw) -> SearchOrchestrator:
    repo = repo or _Repo()
    return SearchOrchestrator(
        llm or FakeLLM(), repo, catalog=lambda: CATALOG,
        scorer=CompanyScorer(repo, lambda: CATALOG), **kw,
    )


class _Thread:
    """Un hilo en memoria: cada turno se guarda con su payload, como en producción."""

    def __init__(self, orch: SearchOrchestrator) -> None:
        self.orch = orch
        self.history: list[SearchChatMessage] = []

    def _store(self, user: str, search) -> None:
        n = len(self.history)
        self.history.append(SearchChatMessage("c", n + 1, "user", user))
        self.history.append(
            SearchChatMessage("c", n + 2, "assistant", search.answer, payload=build_payload(search))
        )

    def say(self, message: str, **kw):
        search = self.orch.run(message, self.history[-8:], **kw)
        self._store(message, search)
        return search

    def patch(self, patch: dict, **kw):
        search = self.orch.run_patch(patch, self.history[-8:], **kw)
        self._store(describe_patch(parse_patch(patch)), search)
        return search


def _filters(search) -> dict:
    return {f.field: (f.value, f.origin) for f in search.state.filters}


# --- detección determinista de producto y país -----------------------------------
@pytest.mark.parametrize(
    "text, product, use_case",
    [
        ("¿a qué empresas de Ecuador puedo vender agentes de IA?", "agentes_ia", None),
        ("cooperativas con potencial para automatizar cobranzas", "agentes_ia", "cobranzas"),
        ("quiero ofrecer Genesys Cloud a bancos", "genesys_cloud_cx", None),
        ("quién necesita SmartNOC", "smartnoc", None),
        ("empresas que quieran un chatbot", "agentes_ia", None),
        ("bancos en Quito", None, None),
        ("call centers grandes", None, None),  # un sector no es un producto
    ],
)
def test_product_detection_from_yaml_synonyms(text, product, use_case):
    found = detect_product(text, CATALOG)
    assert (found.product_key if found else None) == product
    assert (found.use_case if found else None) == use_case


def test_country_and_city_detection():
    assert detect_countries("empresas de Perú y Ecuador") == ["PE", "EC"] or set(
        detect_countries("empresas de Perú y Ecuador")
    ) == {"EC", "PE"}
    assert detect_countries("bancos peruanos") == ["PE"]
    assert detect_countries("bancos en Quito") == []  # una ciudad no es un país
    assert dict(detect_cities("retail en Quito y Lima")) == {"quito": "EC", "lima": "PE"}


def test_offline_mode_reads_product_and_country():
    t = _Thread(_orch())
    s = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    f = s.primary.filter
    assert (f.product_key, f.countries, f.order_by) == ("agentes_ia", ("EC",), "priority")
    assert s.intent_type == "busqueda_producto"
    assert f.q is None and f.sector is None  # no busca la frase como texto
    st = s.state
    assert (st.product, st.countries, st.order_by) == ("agentes_ia", ["EC"], "priority")
    assert st.objective == "Vender Agentes de IA"


def test_offline_use_case_and_min_tier_and_peru():
    t = _Thread(_orch())
    s = t.say("Busca cooperativas de Perú con potencial para automatizar cobranzas.")
    f = s.primary.filter
    assert f.countries == ("PE",) and f.product_key == "agentes_ia" and f.min_tier == "media"
    assert f.sector == "cooperativas" or f.q  # la cooperativa es el sector, no la cobranza
    assert s.state.use_case == "cobranzas"
    assert s.state.objective == "Vender Agentes de IA para cobranzas"
    assert s.primary.total == 0 and "Perú" in (s.primary.coverage or "")


def test_retail_in_quito_and_lima_becomes_one_task_per_country():
    s = _Thread(_orch()).say("Encuentra empresas de retail en Quito y Lima.")
    assert [(t.filter.countries, t.filter.city) for t in s.tasks] == [
        (("EC",), "Quito"), (("PE",), "Lima"),
    ]
    assert all(t.filter.sector == "retail" for t in s.tasks)


# --- estado: orígenes y herencia ---------------------------------------------------
def test_state_marks_origins_user_default_and_roundtrips_through_the_thread():
    t = _Thread(_orch())
    s = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    flt = _filters(s)
    assert flt["country"] == ("EC", "user")
    assert flt["product"] == ("agentes_ia", "user")
    assert flt["exclude_defunct"] == (True, "default")  # lo aplica el sistema
    assert flt["order_by"] == ("priority", "default")
    contract = s.state.to_contract()
    assert set(contract) == {
        "objective", "product", "use_case", "countries", "filters", "order_by",
        "result_set_id", "selected", "excluded",
    }
    assert set(contract["filters"][0]) == {"field", "label", "value", "origin", "removable"}
    # El estado viaja en el payload y se reconstruye desde el último turno.
    rebuilt = state_from_history(t.history)
    assert rebuilt.to_contract() == contract
    assert rebuilt.previous_queries == ["¿A qué empresas de Ecuador puedo vender agentes de IA?"]


def test_de_esas_starts_from_the_structured_state_of_the_last_results():
    t = _Thread(_orch())
    first = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    second = t.say("De esas, solo las que tengan teléfono")
    f = second.primary.filter
    assert (f.product_key, f.countries, f.has_phone) == ("agentes_ia", ("EC",), True)
    assert f.exclude_defunct is True
    flt = _filters(second)
    assert flt["has_phone"] == (True, "user")
    assert flt["product"] == ("agentes_ia", "inherited")
    assert flt["country"] == ("EC", "inherited")
    assert flt["exclude_defunct"] == (True, "default")
    assert second.state.result_set_id != first.state.result_set_id
    assert second.intent_type == "refinamiento"


def test_changing_one_filter_keeps_the_others():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    t.say("De esas, solo las de Guayas")
    s = t.say("De esas, solo las de Pichincha")
    f = s.primary.filter
    assert f.province == "PICHINCHA"  # cambió
    assert (f.product_key, f.countries) == ("agentes_ia", ("EC",))  # se conservan
    s = t.say("De esas, ordénalas por empleados")
    f = s.primary.filter
    assert (f.order_by, f.province, f.product_key) == ("employees", "PICHINCHA", "agentes_ia")
    assert _filters(s)["order_by"] == ("employees", "user")


def test_user_can_drop_a_filter_explicitly():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    t.say("De esas, solo las de Guayas")
    s = t.say("Quita el filtro de provincia")
    assert s.primary.filter.province is None
    assert s.primary.filter.product_key == "agentes_ia"
    assert "province" not in _filters(s)


def test_a_new_topic_does_not_inherit_old_filters_but_keeps_the_commercial_goal():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    t.say("De esas, solo las de Guayas")
    s = t.say("Encuentra empresas de retail en Quito y Lima.")
    assert all(x.filter.province is None for x in s.tasks)
    assert s.tasks[0].filter.product_key == "agentes_ia"
    assert _filters(s)["product"] == ("agentes_ia", "inherited")


def test_result_set_id_is_stable_for_the_same_filters():
    a = _Thread(_orch()).say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    b = _Thread(_orch()).say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    assert a.state.result_set_id == b.state.result_set_id
    assert len(a.state.result_set_id) == 12


def test_previous_queries_keep_only_the_last_n():
    t = _Thread(_orch())
    for i in range(8):
        t.say(f"bancos en Ecuador {i}")
    assert len(state_from_history(t.history).previous_queries) == 5


# --- el context de la UI -----------------------------------------------------------
def test_ui_context_applies_as_a_user_filter():
    t = _Thread(_orch())
    s = t.say("bancos", context={"countries": ["EC"], "product": "socialhub"})
    f = s.primary.filter
    assert f.countries == ("EC",) and f.product_key == "socialhub" and f.order_by == "priority"
    flt = _filters(s)
    assert flt["country"] == ("EC", "user") and flt["product"] == ("socialhub", "user")


def test_message_contradicting_the_context_wins():
    t = _Thread(_orch())
    s = t.say("¿a qué empresas de Perú puedo vender agentes de IA?",
              context={"countries": ["EC"], "product": "socialhub"})
    f = s.primary.filter
    assert f.countries == ("PE",) and f.product_key == "agentes_ia"


def test_invalid_context_is_rejected():
    with pytest.raises(ValidationError):
        _orch().run("bancos", [], context={"countries": ["US"]})
    with pytest.raises(ValidationError):
        _orch().run("bancos", [], context={"product": "inventado"})
    with pytest.raises(ValidationError):
        TurnContext.parse({"otra": 1}, CATALOG)


# --- patch determinista -------------------------------------------------------------
def test_patch_set_remove_select_deselect_offset():
    t = _Thread(_orch(_Repo()))
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    s = t.patch({"set": {"province": "Pichincha", "min_revenue": 1_000_000}, "select": ["1790012345001"]})
    f = s.primary.filter
    assert (f.province, f.min_revenue, f.product_key) == ("PICHINCHA", 1_000_000.0, "agentes_ia")
    flt = _filters(s)
    assert flt["province"] == ("PICHINCHA", "user")
    assert flt["product"] == ("agentes_ia", "inherited")
    assert s.state.selected == ["1790012345001"]
    assert [r.ruc for r in s.primary.results] == ["1790012345001"]

    s = t.patch({"remove": ["min_revenue"], "deselect": ["1790012345001"], "select": ["0990098765001"]})
    assert s.primary.filter.min_revenue is None and s.primary.filter.province == "PICHINCHA"
    assert s.state.selected == ["0990098765001"]

    s = t.patch({"offset": 1})
    assert (s.primary.offset, s.primary.limit) == (1, 20)
    assert s.primary.filter.province == "PICHINCHA"  # no toca los filtros
    assert s.state.selected == ["0990098765001"]  # ni la selección


def test_patch_offset_pagination_and_has_more():
    rows = [EcCompany(ruc=f"{i:013d}", name=f"EMPRESA {i}") for i in range(1, 8)]
    t = _Thread(_orch(_Repo(rows)))
    first = t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?", limit=3)
    o = first.primary
    assert (o.offset, o.limit, o.has_more, o.total) == (0, 3, True, 7)
    second = t.patch({"offset": 3}, limit=3)
    assert (second.primary.offset, len(second.primary.results), second.primary.has_more) == (3, 3, True)
    last = t.patch({"offset": 6}, limit=3)
    assert (len(last.primary.results), last.primary.has_more) == (1, False)
    assert build_payload(last)["tasks"][0]["has_more"] is False


def test_changing_a_filter_through_patch_goes_back_to_the_first_page():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    t.patch({"offset": 2})
    s = t.patch({"set": {"has_phone": True}})
    assert s.primary.offset == 0


def test_patch_rejects_unknown_fields_and_bad_values():
    st = ConversationState()
    for bad in (
        {"set": {"drop_table": 1}},
        {"remove": ["password"]},
        {"set": {"order_by": "x; drop table"}},
        {"set": {"min_tier": "ultra"}},
        {"set": {"country": "US"}},
        {"set": {"province": "Atlantis"}},
        {"set": {"min_revenue": -5}},
        {"set": {"product": "inventado"}},
        {"select": ["no-es-un-ruc"]},
        {"offset": -1},
        {"otra_cosa": 1},
    ):
        with pytest.raises(ValidationError):
            apply_patch(st, parse_patch(bad), catalog=CATALOG)


def test_patch_without_a_previous_search_starts_from_an_empty_state():
    s = _Thread(_orch()).patch({"set": {"province": "Guayas"}})
    assert s.primary.filter.province == "GUAYAS"
    assert s.primary.filter.exclude_defunct is True  # el valor por defecto sigue


def test_patch_removing_the_default_exclusion_includes_every_status():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    s = t.patch({"remove": ["exclude_defunct"]})
    assert s.primary.filter.exclude_defunct is False and s.primary.filter.legal_status is None
    assert "exclude_defunct" not in _filters(s)


def test_patch_turn_content_is_readable():
    assert describe_patch(parse_patch({"remove": ["min_revenue"]})) == "Quitar filtro: ventas mínimas"
    assert "provincia" in describe_patch(parse_patch({"set": {"province": "Guayas"}}))
    assert describe_patch(parse_patch({"set": {"order_by": "priority"}})) == "Ordenar por priority"


def test_patch_context_overrides_the_state_countries():
    t = _Thread(_orch())
    t.say("¿A qué empresas de Ecuador puedo vender agentes de IA?")
    s = t.patch({"offset": 0}, context={"countries": ["EC", "PE"]})
    assert s.primary.filter.countries == ("EC", "PE")
    assert _filters(s)["country"] == ("EC,PE", "user")


# --- planificador con LLM: refinamiento = delta sobre el estado ----------------------
class _Scripted:
    name = "scripted"

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    def complete(self, prompt, **kw):
        self.prompts.append(prompt)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def test_llm_refinement_is_a_delta_over_the_structured_state():
    first = json.dumps({
        "mode": "buscar", "intent_type": "busqueda_producto", "intent": "x", "title": "x",
        "objective": "Vender agentes de IA de cobranzas", "product": "agentes_ia",
        "use_case": "cobranzas", "countries": ["EC"],
        "tasks": [{"kind": "sector", "label": "agentes", "min_tier": "alta"}],
    })
    delta = json.dumps({
        "mode": "buscar", "intent_type": "refinamiento", "intent": "x", "title": "x",
        "tasks": [{"kind": "sector", "label": "con teléfono", "has_phone": True}],
    })
    llm = _Scripted(first, delta, "Respuesta dos.")
    t = _Thread(_orch(llm=llm))
    s1 = t.say("quiero vender agentes de IA para cobranzas en Ecuador")
    assert s1.state.objective == "Vender agentes de IA de cobranzas"
    assert s1.state.use_case == "cobranzas"
    s2 = t.say("solo las que tengan teléfono")
    f = s2.primary.filter
    assert (f.min_tier, f.has_phone, f.product_key, f.countries) == ("alta", True, "agentes_ia", ("EC",))
    assert _filters(s2)["min_tier"] == ("alta", "inherited")
    assert s2.state.use_case == "cobranzas"
    # El planificador ve el estado estructurado (filtros con su origen) y el catálogo.
    planner_prompt = llm.prompts[1]
    assert '"origen": "user"' in planner_prompt and "agentes_ia" in planner_prompt
    assert "Casos de uso" in planner_prompt and "cobranzas (Cobranzas)" in planner_prompt
    # Las reglas comerciales (pesos, sectores objetivo) no se escriben en el prompt.
    assert "target_industries" not in planner_prompt and "weight" not in planner_prompt


def test_llm_plan_remove_drops_a_filter_from_the_state():
    first = json.dumps({"mode": "buscar", "intent_type": "busqueda_industria", "intent": "x",
                        "title": "x", "tasks": [{"kind": "sector", "sector": "banca", "province": "Guayas"}]})
    second = json.dumps({"mode": "buscar", "intent_type": "refinamiento", "intent": "x", "title": "x",
                         "tasks": [{"kind": "sector", "remove": ["province"]}]})
    t = _Thread(_orch(llm=_Scripted(first, second, "b")))
    t.say("bancos en Guayas")
    s = t.say("quita ese filtro")
    assert s.primary.filter.province is None and s.primary.filter.sector == "banca"
