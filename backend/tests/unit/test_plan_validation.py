"""Validación determinista entre el planificador (LLM) y los trabajadores."""
from __future__ import annotations

from app.application.agents.search_orchestrator import SearchOrchestrator
from app.application.discovery.plan_validation import (
    INTENT_TYPES,
    PlanBudget,
    check_filter,
    parse_plan,
    task_notes,
)
from app.application.use_cases.company_chat import interpret_task
from app.config.settings import get_settings
from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter
from app.domain.services.geography import PROVINCES_EC, normalize_province
from app.infrastructure.context.product_catalog import YamlProductCatalog

CATALOG = YamlProductCatalog(get_settings().products_config_path).get()


def _one(task: dict, **plan) -> tuple:
    parsed = parse_plan({"tasks": [task], **plan}, catalog=CATALOG)
    assert parsed is not None and len(parsed.tasks) == 1
    t = parsed.tasks[0]
    return t, [str(n) for n in task_notes(t)], parsed


def test_there_are_24_provinces_and_they_normalise_without_accents():
    assert len(PROVINCES_EC) == 24
    assert normalize_province("Manabí") == "MANABI"
    assert normalize_province("  provincia de  Santo Domingo ") == "SANTO DOMINGO DE LOS TSACHILAS"
    assert normalize_province("Cañar") == "CANAR"
    assert normalize_province("Quito") is None  # ciudad, no provincia
    assert normalize_province("Narnia") is None


def test_intent_type_must_be_allowed():
    assert "refinamiento" in INTENT_TYPES and len(INTENT_TYPES) == 13
    ok = parse_plan({"intent_type": "priorizacion", "tasks": []}, catalog=CATALOG)
    assert ok.intent_type == "priorizacion"
    bad = parse_plan({"intent_type": "hackear", "tasks": []}, catalog=CATALOG)
    assert bad.intent_type is None
    assert any("hackear" in str(n) for n in bad.notes)


def test_kind_must_be_allowed_else_search():
    t, notes, _ = _one({"kind": "borrar_todo", "q": "banca"})
    assert t.kind == "sector"
    assert any("borrar_todo" in n for n in notes)


def test_unknown_keys_are_dropped_and_recorded(caplog):
    t, notes, _ = _one({"kind": "sector", "sector": "banca", "sql": "1=1", "evil": {"a": 1}})
    d = t.task_dict()
    assert "sql" not in d and "evil" not in d
    assert any("sql" in n and "evil" in n for n in notes)
    assert "campos desconocidos" in caplog.text


def test_countries_must_be_ec_or_pe():
    t, notes, _ = _one({"kind": "sector", "countries": ["ec", "US", "Perú", "MX"]})
    assert t.countries == ["EC", "PE"]
    assert any("US" in n for n in notes) and any("MX" in n for n in notes)
    t, notes, _ = _one({"kind": "sector", "country": "US"})
    assert t.countries == [] and notes


def test_unknown_product_and_use_case_are_dropped():
    t, notes, _ = _one({"kind": "sector", "product": "producto_falso"})
    assert t.product is None and any("producto_falso" in n for n in notes)
    t, _, _ = _one({"kind": "sector", "product": "Agentes de IA"})  # por nombre
    assert t.product == "agentes_ia"
    parsed = parse_plan(
        {"product": "agentes_ia", "use_case": "inventado", "tasks": []}, catalog=CATALOG
    )
    assert parsed.product == "agentes_ia" and parsed.use_case is None


def test_min_greater_than_max_drops_the_pair_and_notes_it():
    t, notes, _ = _one({"kind": "sector", "min_revenue": 5_000_000, "max_revenue": 1_000})
    assert t.min_revenue is None and t.max_revenue is None
    assert any("al revés" in n for n in notes)
    t, notes, _ = _one({"kind": "sector", "min_employees": 100, "max_employees": 10})
    assert t.min_employees is None and t.max_employees is None


def test_numbers_must_be_non_negative_and_capped():
    t, notes, _ = _one(
        {"kind": "sector", "max_revenue": -5, "min_employees": 10**9, "min_revenue": "abc"}
    )
    assert t.max_revenue is None and t.min_employees is None and t.min_revenue is None
    assert len(notes) == 3
    t, _, _ = _one({"kind": "sector", "min_revenue": "1,500,000", "min_employees": 50.4})
    assert t.min_revenue == 1_500_000 and t.min_employees == 50


def test_order_by_is_whitelisted_and_priority_is_allowed():
    t, notes, _ = _one({"kind": "sector", "order_by": "priority"})
    assert t.order_by == "priority" and not notes
    t, notes, _ = _one({"kind": "sector", "order_by": "drop table ec_companies; --"})
    assert t.order_by is None and any("Orden no admitido" in n for n in notes)


def test_province_is_normalised_or_dropped_with_a_note():
    t, notes, _ = _one({"kind": "sector", "province": "Manabí"})
    assert t.province == "MANABI" and not notes
    t, notes, _ = _one({"kind": "sector", "province": "Quito"})
    assert t.province is None and any("no es una provincia" in n for n in notes)


def test_min_tier_only_alta_or_media():
    t, _, _ = _one({"kind": "sector", "min_tier": "ALTA"})
    assert t.min_tier == "alta"
    t, notes, _ = _one({"kind": "sector", "min_tier": "altísima"})
    assert t.min_tier is None and notes


def test_legal_status_keeps_its_three_states():
    absent, _, _ = _one({"kind": "sector"})
    assert "legal_status" not in absent.task_dict()
    explicit_null, _, _ = _one({"kind": "sector", "legal_status": None})
    assert explicit_null.task_dict()["legal_status"] is None
    value, _, _ = _one({"kind": "sector", "legal_status": "inactiva"})
    assert value.task_dict()["legal_status"] == "INACTIVA"


def test_task_budget_is_enforced_and_noted():
    tasks = [{"kind": "sector", "q": f"x{i}"} for i in range(8)]
    parsed = parse_plan({"tasks": tasks}, catalog=CATALOG, budget=PlanBudget(max_tasks=2))
    assert len(parsed.tasks) == 2
    assert any("6 de las pedidas" in str(n) for n in parsed.notes)


def test_investigation_budget_degrades_extras_to_lookups():
    tasks = [{"kind": "investigar", "q": f"EMP{i}"} for i in range(3)]
    parsed = parse_plan(
        {"tasks": tasks}, catalog=CATALOG, budget=PlanBudget(max_tasks=3, max_investigations=1)
    )
    assert [t.kind for t in parsed.tasks] == ["investigar", "empresa", "empresa"]
    assert any("Solo investigo" in str(n) for n in task_notes(parsed.tasks[1]))


def test_garbage_plans_are_unusable_not_fatal():
    for junk in (None, "texto", [], 42, {}):
        assert parse_plan(junk, catalog=CATALOG) is None
    parsed = parse_plan({"tasks": ["x", 3, None, {"kind": "sector", "q": "banca"}]}, catalog=CATALOG)
    assert len(parsed.tasks) == 1


def test_check_filter_repairs_what_interpret_task_let_through():
    flt = EcCompanyFilter(
        countries=("EC", "US"),
        product_key="inventado",
        min_tier="ultra",
        order_by="x; drop table",
        min_revenue=-1.0,
        max_employees=10**9,
        province="Atlantis",
        limit=10_000,
        offset=-5,
    )
    out, notes = check_filter(flt, catalog=CATALOG)
    assert out.countries == ("EC",)
    assert out.product_key is None and out.min_tier is None
    assert out.order_by == "revenue"
    assert out.min_revenue is None and out.max_employees is None
    assert out.province is None
    assert out.limit == 100 and out.offset == 0
    assert len(notes) >= 6
    ok, none = check_filter(EcCompanyFilter(countries=("PE",), product_key="agentes_ia"), catalog=CATALOG)
    assert ok.countries == ("PE",) and none == []


def test_check_filter_fixes_reversed_ranges():
    out, notes = check_filter(
        EcCompanyFilter(min_revenue=10.0, max_revenue=1.0, min_employees=5, max_employees=1),
        catalog=CATALOG,
    )
    assert out.min_revenue is None and out.max_revenue is None
    assert out.min_employees is None and out.max_employees is None and len(notes) == 2


def test_interpret_task_understands_product_countries_and_priority_order():
    flt, lookup = interpret_task(
        {"kind": "sector", "product": "agentes_ia", "countries": ["EC"], "min_tier": "alta"}, "x"
    )
    assert (flt.product_key, flt.countries, flt.min_tier) == ("agentes_ia", ("EC",), "alta")
    assert flt.order_by == "priority" and lookup is False
    # una empresa concreta no se esconde detrás de un nivel mínimo
    flt, lookup = interpret_task(
        {"kind": "empresa", "q": "ACME S.A.", "product": "agentes_ia", "min_tier": "alta"}, "x"
    )
    assert lookup and flt.product_key is None and flt.min_tier is None


# --- plan malicioso o absurdo, de punta a punta ----------------------------------
class _ScriptedLLM:
    name = "scripted"

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt, **kw):
        self.prompts.append(prompt)
        return self.reply if len(self.prompts) == 1 else "Respuesta."


class _Repo:
    def __init__(self) -> None:
        self.filters: list[EcCompanyFilter] = []

    def list(self, flt):
        self.filters.append(flt)
        return [EcCompany(ruc="1790012345001", name="BANCO ANDINO SA", province="PICHINCHA")]

    def count(self, flt):
        return 1

    def scores_for(self, keys):
        return {}


def test_malicious_plan_never_reaches_a_worker_as_is():
    plan = (
        '{"mode":"buscar","intent_type":"ejecutar_sql","intent":"x","title":"x","hack":"1",'
        '"tasks":[{"kind":"sector","label":"malo","q":"banca","hack_field":"; DROP TABLE x",'
        '"max_revenue":-1000,"min_revenue":5,"countries":["US"],"order_by":"drop table",'
        '"province":"Atlantis","product":"no_existe","min_tier":"dios","max_employees":99999999999}]}'
    )
    repo = _Repo()
    orch = SearchOrchestrator(
        _ScriptedLLM(plan), repo, catalog=lambda: CATALOG, max_tasks=2
    )
    res = orch.run("busca banca")
    flt = repo.filters[0]
    assert flt.countries == () and flt.product_key is None and flt.min_tier is None
    assert flt.order_by == "revenue" and flt.province is None
    assert flt.max_revenue is None and flt.max_employees is None
    assert flt.min_revenue == 5.0  # lo válido se conserva
    # Lo descartado es visible: el redactor se lo explica al usuario.
    notes = " ".join(res.primary.notes)
    for needle in ("hack_field", "negativo", "US", "drop table", "Atlantis", "no_existe", "dios"):
        assert needle in notes, needle
    assert "Ojo:" in res.answer and "hack_field" in res.answer
    assert res.intent_type is None  # "ejecutar_sql" no es una intención
    assert any("ejecutar_sql" in n for n in res.notes)


def test_plan_with_more_tasks_than_the_budget_runs_only_the_budget():
    tasks = ",".join('{"kind":"sector","q":"banca%d"}' % i for i in range(7))
    plan = '{"mode":"buscar","intent":"x","title":"x","tasks":[%s]}' % tasks
    repo = _Repo()
    orch = SearchOrchestrator(_ScriptedLLM(plan), repo, catalog=lambda: CATALOG, max_tasks=2)
    res = orch.run("muchas cosas")
    assert len(res.tasks) == 2
    assert any("5 de las pedidas" in n for n in res.notes)
