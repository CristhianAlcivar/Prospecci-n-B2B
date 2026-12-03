"""Unit tests for the orchestrator–worker search (chat de empresas)."""
from __future__ import annotations

import json

from app.application.agents.search_orchestrator import (
    SearchOrchestrator,
    build_payload,
    history_block,
)
from app.domain.entities.ec_company import EcCompany
from app.domain.entities.search_conversation import SearchChatMessage
from app.domain.repositories.ec_company_repository import EcCompanyInsight
from app.infrastructure.llm.fake import FakeLLM


class _StubLLM:
    """Scripted LLM: returns replies in order (last repeats) and records
    every prompt so tests can assert what each stage actually saw."""

    name = "stub"

    def __init__(self, *replies: str) -> None:
        self._replies = list(replies)
        self.prompts: list[str] = []
        self.systems: list[str | None] = []

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.prompts.append(prompt)
        self.systems.append(system)
        if not self._replies:
            raise AssertionError("no scripted reply left")
        if len(self._replies) > 1:
            return self._replies.pop(0)
        return self._replies[0]


class _FailingLLM(_StubLLM):
    """First reply scripted (the plan); every later call raises."""

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        if self.prompts:  # any call after the first one blows up
            self.prompts.append(prompt)
            raise RuntimeError("LLM caído")
        return super().complete(
            prompt, system=system, temperature=temperature, max_tokens=max_tokens
        )


class _RoutingRepo:
    """Routes list/count by the filter's q (or its sector key, for sector
    searches, which filter by CIIU code and carry no q), and records every filter — the
    stand-in for the catalogue the workers hit in parallel."""

    def __init__(self, by_q: dict[str | None, list[EcCompany]]) -> None:
        self._by_q = by_q
        self.filters: list = []

    def list(self, flt):
        self.filters.append(flt)
        return list(self._by_q.get(flt.q or flt.sector, []))

    def count(self, flt):
        if not (flt.q or flt.sector) and None not in self._by_q:
            # Catalogue-wide probe ("is anything loaded?"): the stand-in is a
            # loaded catalogue unless a test says otherwise.
            return 1_000
        return len(self._by_q.get(flt.q or flt.sector, []))


def _company(name="CONTACT CENTER GUAYAS SA", ruc="0990098765001", **kw) -> EcCompany:
    return EcCompany(ruc=ruc, name=name, **kw)


def _turn(seq: int, role: str, content: str, payload: dict | None = None):
    return SearchChatMessage(
        conversation_id="conv1", seq=seq, role=role, content=content, payload=payload
    )


_TWO_TASK_PLAN = json.dumps(
    {
        "intent": "Comparar TRANSFERUNION con call centers de Guayas",
        "title": "TRANSFERUNION vs call centers",
        "tasks": [
            {
                "kind": "empresa",
                "label": "Ficha de TRANSFERUNION S.A.",
                "q": "TRANSFERUNION S.A.",
                "legal_status": None,
                "min_revenue": 999,  # hallucinated: must be dropped (lookup)
            },
            {
                "kind": "sector",
                "label": "Call centers en Guayas",
                "q": "centros de llamadas",
                "province": "Guayas",
            },
        ],
    }
)


def test_plan_with_two_tasks_runs_both_workers_and_keeps_order():
    repo = _RoutingRepo(
        {
            "TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.", ruc="0991111111001")],
            "call_center": [_company(), _company(name="OTRO BPO SA", ruc="0992222222001")],
        }
    )
    llm = _StubLLM(_TWO_TASK_PLAN, "Respuesta sintetizada con ambos totales.")
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("compara TRANSFERUNION S.A. con los call centers de Guayas")

    assert len(res.tasks) == 2
    # Plan order preserved: primary = first planned task.
    assert res.primary.label == "Ficha de TRANSFERUNION S.A."
    assert res.primary.lookup is True
    # interpret_task guardrails applied per task: hallucinated bound dropped.
    assert res.primary.filter.min_revenue is None
    # La provincia se normaliza (sin acentos, mayúsculas) contra las 24 de Ecuador.
    assert res.tasks[1].filter.province == "GUAYAS"
    assert res.tasks[1].total == 2
    assert res.intent.startswith("Comparar TRANSFERUNION")
    assert res.title == "TRANSFERUNION vs call centers"
    # Multi-task → the answer comes from the synthesis LLM call.
    assert res.answer == "Respuesta sintetizada con ambos totales."


def test_history_reaches_the_planner_prompt():
    repo = _RoutingRepo({"call_center": [_company()]})
    llm = _StubLLM(
        json.dumps(
            {
                "intent": "refinar",
                "title": "Call centers Pichincha",
                "tasks": [
                    {
                        "kind": "sector",
                        "label": "Call centers Pichincha >100",
                        "q": "centros de llamadas",
                        "province": "Pichincha",
                        "min_employees": 100,
                    }
                ],
            }
        ),
        "Con el filtro anterior quedan 1.",
    )
    orch = SearchOrchestrator(llm, repo)
    history = [
        _turn(1, "user", "call centers en Pichincha"),
        _turn(
            2,
            "assistant",
            "Encontré 74 compañías…",
            payload={
                "tasks": [
                    {
                        "label": "Call centers en Pichincha",
                        "applied_filter": {
                            "q": "centros de llamadas",
                            "province": "Pichincha",
                            "exclude_defunct": True,
                            "order_by": "revenue",
                        },
                        "total": 74,
                    }
                ]
            },
        ),
    ]

    res = orch.run("solo las de más de 100 empleados", history)

    planner_prompt = llm.prompts[0]
    # The user's previous message and the assistant's structured trace
    # (filters + total) are both in the planner's history block.
    assert "Usuario: call centers en Pichincha" in planner_prompt
    assert '"province": "Pichincha"' in planner_prompt
    assert "74 coincidencias" in planner_prompt
    assert res.primary.filter.min_employees == 100
    # Follow-up (history present) → synthesis LLM writes the answer.
    assert res.answer == "Con el filtro anterior quedan 1."
    synth_prompt = llm.prompts[1]
    assert "Total de coincidencias: 1" in synth_prompt


def test_first_turn_single_task_keeps_deterministic_answer():
    """No history + one task → the proven deterministic phrasing, and the
    LLM is consulted exactly once (the planner)."""
    repo = _RoutingRepo({"software": [_company(name="SOFTWARE ANDINO SA")]})
    llm = _StubLLM(
        '{"intent":"software","title":"Software","tasks":[{"kind":"sector","label":"Software","q":"informática"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("empresas de software")

    assert len(llm.prompts) == 1  # planner only, no synthesis call
    assert res.answer.startswith("Encontré 1 compañías en Ecuador")
    assert "actividad de Software y tecnología" in res.answer


def test_synthesis_failure_falls_back_to_deterministic_summaries():
    repo = _RoutingRepo(
        {
            "TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.")],
            "call_center": [_company()],
        }
    )
    llm = _FailingLLM(_TWO_TASK_PLAN)
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("compara TRANSFERUNION S.A. con los call centers de Guayas")

    # Two bullet lines, one per task label, built without any LLM.
    assert "• Ficha de TRANSFERUNION S.A.:" in res.answer
    assert "• Call centers en Guayas:" in res.answer
    assert "Encontré TRANSFERUNION S.A." in res.answer


def test_offline_planner_falls_back_to_verbatim_single_task():
    repo = _RoutingRepo({"centros de contacto en Quito": []})
    orch = SearchOrchestrator(FakeLLM(), repo)

    res = orch.run("centros de contacto en Quito")

    assert len(res.tasks) == 1
    flt = res.primary.filter
    assert flt.q == "centros de contacto en Quito"  # message verbatim
    assert flt.exclude_defunct is True  # offline sector default
    assert "No encontré" in res.answer


def test_bare_ruc_bypasses_planner_and_synthesis():
    repo = _RoutingRepo({"0990098765001": [_company(name="TRANSFERUNION S.A.")]})
    llm = _StubLLM('{"never": "called"}')
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("0990098765001")

    assert llm.prompts == []  # no LLM at all: the RUC IS the plan
    assert res.primary.lookup is True
    assert res.answer.startswith("Encontré TRANSFERUNION S.A.")


def test_worker_error_is_isolated_per_task():
    class _BoomRepo(_RoutingRepo):
        def list(self, flt):
            if flt.sector == "call_center":
                raise RuntimeError("db down")
            return super().list(flt)

    repo = _BoomRepo({"TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.")]})
    llm = _FailingLLM(_TWO_TASK_PLAN)  # synthesis also fails → deterministic
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("compara TRANSFERUNION S.A. con los call centers de Guayas")

    ok, bad = res.tasks
    assert ok.error is None and ok.total == 1
    assert bad.error is not None and bad.results == []
    assert "No pude ejecutar la búsqueda «Call centers en Guayas»" in res.answer


def test_legacy_single_object_plan_is_tolerated():
    """A model that ignores the tasks array and replies with one legacy
    filter object must still produce that exact single task."""
    repo = _RoutingRepo({"llamadas": [_company()]})
    llm = _StubLLM(
        '{"kind": "sector", "q": "llamadas", "city": "Quito", "intent": "call centers en Quito"}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("call centers en Quito")

    assert len(res.tasks) == 1
    assert res.primary.filter.q == "llamadas"
    assert res.primary.filter.city == "Quito"
    assert res.intent == "call centers en Quito"


def test_build_payload_round_trips_through_history_block():
    """What build_payload stores is exactly what history_block reads back —
    the contract that lets a follow-up inherit the previous filters."""
    repo = _RoutingRepo({"software": [_company(name="SOFTWARE ANDINO SA", revenue=1_200_000.0)]})
    llm = _StubLLM(
        '{"intent":"software","title":"Software","tasks":[{"kind":"sector","label":"Software Quito","q":"informática","city":"Quito"}]}'
    )
    orch = SearchOrchestrator(llm, repo)
    res = orch.run("software en Quito")

    payload = build_payload(res)
    assert payload["tasks"][0]["applied_filter"]["sector"] == "software"
    assert payload["tasks"][0]["total"] == 1
    assert payload["tasks"][0]["results"][0]["name"] == "SOFTWARE ANDINO SA"

    block = history_block(
        [_turn(2, "assistant", res.answer, payload=payload)]
    )
    assert "Software Quito" in block
    assert '"city": "Quito"' in block
    assert "1 coincidencias" in block


# --- modo consultar: informar y recomendar, no solo listar ---------------
class _InsightRepo(_RoutingRepo):
    """Repo que además agrega: lo que consulta un trabajador de análisis."""

    def __init__(self, by_q, insight):
        super().__init__(by_q)
        self._insight = insight
        self.insight_calls = 0

    def insight(self, flt, *, top: int = 6):
        self.insight_calls += 1
        return self._insight


_CONSULT_PLAN = json.dumps(
    {
        "mode": "consultar",
        "intent": "Distribución de los call centers por provincia",
        "title": "Call centers por provincia",
        "tasks": [
            {
                "kind": "analisis",
                "label": "Call centers del país",
                "q": "centros de llamadas",
            }
        ],
    }
)


def _insight(**kw) -> EcCompanyInsight:
    base = dict(
        total=4,
        with_phone=2,
        with_financials=3,
        high_fit=3,
        revenue_total=3_500_000.0,
        employees_total=450,
        with_employees=3,
        by_province=[("GUAYAS", 3), ("PICHINCHA", 1)],
        by_activity=[("CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES", 4)],
    )
    base.update(kw)
    return EcCompanyInsight(**base)


def test_consult_turn_computes_the_insight_and_feeds_it_to_the_advisor():
    repo = _InsightRepo({"call_center": [_company()]}, _insight())
    llm = _StubLLM(
        _CONSULT_PLAN, "El 75% está en Guayas; empieza por las de mayor afinidad."
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("¿en qué provincia se concentran los call centers?")

    assert res.mode == "consultar"
    assert repo.insight_calls == 1
    assert res.primary.insight is not None
    # Una consulta SIEMPRE pasa por el LLM asesor, aunque sea una sola tarea
    # sin historial (una búsqueda en ese caso se queda en lo determinista).
    assert res.answer.startswith("El 75% está en Guayas")
    advisor_prompt = llm.prompts[1]
    assert "Panorama del conjunto completo (4 empresas)" in advisor_prompt
    assert "Por provincia: GUAYAS 3, PICHINCHA 1" in advisor_prompt
    assert "Pregunta del usuario" in advisor_prompt  # asesor, no sintetizador


def test_search_turn_computes_aggregates_but_skips_the_synthesis_call():
    """Modo "buscar": sin llamada de síntesis (el camino barato de siempre),
    pero con agregados: los indicadores de la tabla (afinidad alta, con
    teléfono, por país) salen del insight de CADA búsqueda (contrato it. 1)."""
    repo = _InsightRepo(
        {"software": [_company(name="SOFTWARE ANDINO SA")]}, _insight()
    )
    llm = _StubLLM(
        '{"mode":"buscar","intent":"software","title":"Software",'
        '"tasks":[{"kind":"sector","label":"Software","q":"informática"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("empresas de software")

    assert repo.insight_calls == 1
    assert len(llm.prompts) == 1  # solo el planner
    assert res.mode == "buscar"
    assert res.primary.insight is not None


def test_consult_turn_can_answer_from_history_without_querying():
    """"¿a cuál llamo primero?" no necesita otra búsqueda: el planner
    devuelve tasks: [] y el asesor responde con las filas del historial."""
    repo = _InsightRepo({}, _insight())
    llm = _StubLLM(
        json.dumps(
            {
                "mode": "consultar",
                "intent": "Priorizar a quién contactar",
                "title": "A quién llamar primero",
                "tasks": [],
            }
        ),
        "Llama primero a CONTACT CENTER GUAYAS: 300 empleados y teléfono directo.",
    )
    orch = SearchOrchestrator(llm, repo)
    history = [
        _turn(1, "user", "call centers en Guayas"),
        _turn(
            2,
            "assistant",
            "Encontré 2 compañías…",
            payload={
                "tasks": [
                    {
                        "label": "Call centers en Guayas",
                        "applied_filter": {
                            "q": "centros de llamadas",
                            "province": "Guayas",
                        },
                        "total": 2,
                        "results": [
                            {
                                "name": "CONTACT CENTER GUAYAS SA",
                                "ruc": "0990098765001",
                                "city": "GUAYAQUIL",
                                "revenue": 2_000_000.0,
                                "employees": 300,
                                "genesys_score": 80,
                                "phone": "+593999000001",
                            }
                        ],
                    }
                ]
            },
        ),
    ]

    res = orch.run("¿a cuál llamo primero?", history)

    assert res.tasks == []  # ningún trabajador se ejecutó
    assert repo.filters == []  # el repositorio ni se tocó
    assert res.answer.startswith("Llama primero a CONTACT CENTER GUAYAS")
    # El historial del asesor incluye las FILAS (el planner solo ve filtros).
    advisor_prompt = llm.prompts[1]
    assert "CONTACT CENTER GUAYAS SA" in advisor_prompt
    assert "300 empleados" in advisor_prompt
    assert "CONTACT CENTER GUAYAS SA" not in llm.prompts[0]
    # Un turno sin tareas sigue siendo serializable y replayable.
    assert build_payload(res)["tasks"] == []


def test_empty_plan_is_only_honoured_for_questions_not_for_searches():
    """Un plan sin tareas en modo "buscar" es un plan roto: degradamos a la
    búsqueda literal en vez de contestar con la pantalla vacía."""
    repo = _RoutingRepo({"call centers en Guayas": [_company()]})
    llm = _StubLLM('{"mode":"buscar","intent":"","title":"","tasks":[]}')
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("call centers en Guayas")

    assert len(res.tasks) == 1
    assert res.primary.filter.q == "call centers en Guayas"


def test_insight_failure_degrades_to_a_plain_search():
    class _BoomInsight(_InsightRepo):
        def insight(self, flt, *, top: int = 6):
            raise RuntimeError("agregado caído")

    repo = _BoomInsight({"call_center": [_company()]}, _insight())
    llm = _StubLLM(_CONSULT_PLAN, "Respuesta del asesor.")
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("¿cuántos call centers hay?")

    assert res.primary.insight is None
    assert res.primary.total == 1  # la búsqueda sí se ejecutó
    assert res.answer == "Respuesta del asesor."


def test_deterministic_answer_reports_the_aggregates_when_the_llm_is_down():
    repo = _InsightRepo({"call_center": [_company()]}, _insight())
    llm = _FailingLLM(_CONSULT_PLAN)  # el asesor revienta
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("¿en qué provincia se concentran?")

    # Sin LLM, los agregados SON la parte informativa de la respuesta.
    assert "la mayor concentración está en guayas (3, 75%)" in res.answer.lower()
    assert "2 tienen teléfono marcable (50%)" in res.answer
    assert "3 son de alta afinidad" in res.answer


# --- sugerencias: qué preguntar después ---------------------------------
def test_suggestions_are_built_from_the_filter_and_the_insight():
    repo = _InsightRepo({"call_center": [_company()]}, _insight())
    llm = _StubLLM(_CONSULT_PLAN, "Respuesta.")
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("call centers")

    # La provincia líder sale del agregado; el resto son ejes que este chat
    # sabe aplicar de verdad (teléfono, orden por afinidad, recomendación).
    assert "De esas, solo las de GUAYAS (3)" in res.suggestions
    assert "Solo las que tengan teléfono" in res.suggestions
    assert "Ordénalas por afinidad con contact center" in res.suggestions
    assert "¿A cuáles llamo primero y por qué?" in res.suggestions
    assert len(res.suggestions) <= 4
    # Y viajan con el turno guardado, para que el hilo se reabra igual.
    assert build_payload(res)["suggestions"] == res.suggestions


def test_suggestions_after_no_results_offer_to_widen_the_search():
    repo = _RoutingRepo({"call_center": []})
    llm = _StubLLM(
        '{"mode":"buscar","intent":"","title":"","tasks":[{"kind":"sector",'
        '"label":"Call centers en Bolívar","q":"centros de llamadas",'
        '"province":"Bolívar"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("call centers en Bolívar")

    assert "Búscalas en todo el país, no solo en BOLIVAR" in res.suggestions


def test_suggestions_for_one_company_are_about_that_company():
    repo = _RoutingRepo({"0990098765001": [_company(province="GUAYAS")]})
    orch = SearchOrchestrator(_StubLLM("{}"), repo)

    res = orch.run("0990098765001")

    # Sales-judgement chips are worded as investigation commands, so clicking
    # them really runs the ficha de venta instead of promising it.
    assert "Investiga a CONTACT CENTER GUAYAS SA para venta" in res.suggestions
    # "Empresas parecidas" se quitó: no hay modelo de similitud, y un chip no
    # puede prometer lo que el chat no hace. Se ofrece algo que sí corre.
    assert not any("parecidas" in c for c in res.suggestions)
    assert "Explica la afinidad de CONTACT CENTER GUAYAS SA" in res.suggestions
    assert "¿Por qué encajaría con un contact center?" not in res.suggestions


# --- investigar: la ficha de venta dentro del chat -----------------------
import threading  # noqa: E402

from app.application.use_cases.ec_sales_intel import SalesIntel  # noqa: E402


class _RucRepo(_RoutingRepo):
    """Routing repo that also answers exact RUC lookups (get_by_ruc)."""

    def get_by_ruc(self, ruc):
        for rows in self._by_q.values():
            for c in rows:
                if c.ruc == ruc:
                    return c
        return None


class _FakeSalesIntel:
    """Records every investigation (and the thread it ran on)."""

    def __init__(self, *, status="ok", boom: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self.threads: list[str] = []
        self._status = status
        self._boom = boom

    def execute(self, workspace_id, ruc, *, domain=None, refresh=False):
        self.calls.append(
            {"workspace_id": workspace_id, "ruc": ruc, "domain": domain, "refresh": refresh}
        )
        self.threads.append(threading.current_thread().name)
        if self._boom is not None:
            raise self._boom
        if self._status == "needs_domain" and domain is None:
            return SalesIntel(
                status="needs_domain",
                message="No pude confirmar el sitio web oficial.",
                ruc=ruc,
                suggested_domain="acme.com.ec",
                commercial_name="Acme",
            )
        return SalesIntel(
            status="ok",
            message="Investigué a ACME.",
            ruc=ruc,
            company_id="tc-1",
            name="Acme",
            domain=domain or "acme.com.ec",
            account_band="A",
            summary="Retail con 40 tiendas y venta en línea.",
            fit_score=78,
            fit_reason="Atiende por WhatsApp y teléfono sin plataforma unificada.",
            pain_hypothesis="Picos de reclamos en temporada sin visibilidad de colas.",
            discovery_questions=["¿Cómo miden hoy el tiempo de respuesta en WhatsApp?"],
            findings=[
                {
                    "topic": "canales",
                    "finding": "Publica un WhatsApp de atención y un 1800.",
                    "confidence": "alta",
                    "source": "https://acme.com.ec/contacto",
                }
            ],
            web_evidence=True,
            contacts=[
                {
                    "name": "Ana Pérez",
                    "title": "Gerente de Experiencia del Cliente",
                    "email": None,
                    "phone": None,
                    "linkedin_url": None,
                    "source": "web",
                }
            ],
            researched_at="2026-11-17T10:00:00+00:00",
        )


_ACME = dict(name="ACME S.A.", ruc="0991234567001", province="GUAYAS")


def _investigar_plan(**task) -> str:
    base = {"kind": "investigar", "label": "Ficha de venta de ACME S.A.", "q": "ACME S.A."}
    base.update(task)
    return json.dumps(
        {"mode": "consultar", "intent": "Ficha de ACME", "title": "Ficha de ACME", "tasks": [base]}
    )


class _DownLLM(_StubLLM):
    """Every call raises: the fully offline, provider-down case."""

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.prompts.append(prompt)
        raise RuntimeError("LLM caído")


def test_investigar_task_runs_the_sales_intel_and_the_llm_advises_from_the_ficha():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    intel = _FakeSalesIntel()
    llm = _StubLLM(
        _investigar_plan(), "Acme vende retail; llama a Ana Pérez y abre con WhatsApp."
    )
    orch = SearchOrchestrator(llm, repo, sales_intel=intel)

    res = orch.run("¿qué le propondría a ACME S.A.?", workspace_id="ws1", user_id="u1")

    assert intel.calls == [
        {"workspace_id": "ws1", "ruc": "0991234567001", "domain": None, "refresh": False}
    ]
    # Never in the worker pool: the scraping ladder stays in the caller thread.
    assert intel.threads == [threading.current_thread().name]
    assert res.mode == "consultar"
    o = res.primary
    assert o.kind == "investigar" and o.sales_intel is not None
    assert o.results[0].ruc == "0991234567001"
    assert res.answer.startswith("Acme vende retail")
    sales_prompt, sales_system = llm.prompts[1], llm.systems[1]
    assert "Genesys Cloud" in sales_system
    assert "Publica un WhatsApp de atención" in sales_prompt  # findings
    assert "Ana Pérez (Gerente de Experiencia del Cliente)" in sales_prompt
    assert "¿Cómo miden hoy el tiempo de respuesta en WhatsApp?" in sales_prompt
    # Real next steps, each one an action the chat performs.
    assert res.suggestions == [
        "Prepárame la llamada con ACME S.A.",
        "Explica la afinidad de ACME S.A.",
        "Actualiza la investigación de ACME S.A.",
    ]
    # The ficha travels in the payload: reopening the thread replays it.
    task = build_payload(res)["tasks"][0]
    assert task["kind"] == "investigar"
    assert task["sales_intel"]["status"] == "ok"
    assert task["sales_intel"]["company_id"] == "tc-1"
    assert task["sales_intel"]["findings"][0]["topic"] == "canales"


def test_search_tasks_carry_their_kind_in_the_payload():
    repo = _RoutingRepo(
        {
            "TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.", ruc="0991111111001")],
            "call_center": [_company()],
        }
    )
    orch = SearchOrchestrator(_StubLLM(_TWO_TASK_PLAN, "ok"), repo)
    res = orch.run("compara TRANSFERUNION S.A. con los call centers de Guayas")
    kinds = [t["kind"] for t in build_payload(res)["tasks"]]
    assert kinds == ["empresa", "sector"]
    assert all(t["sales_intel"] is None for t in build_payload(res)["tasks"])


def test_sales_advisor_failure_degrades_to_a_deterministic_ficha():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    orch = SearchOrchestrator(_FailingLLM(_investigar_plan()), repo, sales_intel=_FakeSalesIntel())

    res = orch.run("investiga a ACME S.A.", workspace_id="ws1")

    assert "Acme: Retail con 40 tiendas" in res.answer
    assert "Encaje con contact center: 78/100" in res.answer
    assert "A quién llamar: Ana Pérez (Gerente de Experiencia del Cliente)" in res.answer
    assert "Para abrir: «¿Cómo miden hoy" in res.answer


def test_ambiguous_name_returns_candidates_without_investigating():
    repo = _RucRepo(
        {
            "ACME": [
                _company(name="ACME RETAIL S.A.", ruc="0991234567001"),
                _company(name="ACME LOGISTICA CIA. LTDA.", ruc="0997654321001"),
            ]
        }
    )
    intel = _FakeSalesIntel()
    orch = SearchOrchestrator(
        _StubLLM(_investigar_plan(q="ACME", label="Ficha de ACME")), repo, sales_intel=intel
    )

    res = orch.run("investiga a ACME", workspace_id="ws1")

    assert intel.calls == []
    o = res.primary
    assert o.kind == "investigar" and o.sales_intel is None
    assert o.total == 2 and len(o.results) == 2
    assert "Encontré 2 empresas que coinciden" in res.answer
    # Each candidate chip carries its RUC → resolves exactly when clicked.
    assert "Investiga a ACME LOGISTICA CIA. LTDA. (RUC 0997654321001) para venta" in res.suggestions


def test_exact_name_wins_over_partial_namesakes():
    repo = _RucRepo(
        {
            "Acme": [
                _company(name="ACME LOGISTICA CIA. LTDA.", ruc="0997654321001"),
                _company(name="ACME S.A.", ruc="0991234567001"),
            ]
        }
    )
    intel = _FakeSalesIntel()
    orch = SearchOrchestrator(_StubLLM(_investigar_plan(q="Acme"), "ok"), repo, sales_intel=intel)

    orch.run("investiga a Acme", workspace_id="ws1")

    # "Acme" == "ACME S.A." once the legal suffix is ignored.
    assert [c["ruc"] for c in intel.calls] == ["0991234567001"]


def test_needs_domain_asks_for_the_site_and_the_reply_completes_it():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    intel = _FakeSalesIntel(status="needs_domain")
    llm = _StubLLM(_investigar_plan())
    orch = SearchOrchestrator(llm, repo, sales_intel=intel)

    first = orch.run("investiga a ACME S.A.", workspace_id="ws1")

    assert first.primary.sales_intel.status == "needs_domain"
    assert "No pude confirmar el sitio web oficial de ACME S.A." in first.answer
    assert "¿Es acme.com.ec?" in first.answer
    assert len(llm.prompts) == 1  # planner only: no advisor without a ficha
    assert "Es acme.com.ec" in first.suggestions

    history = [
        _turn(1, "user", "investiga a ACME S.A."),
        _turn(2, "assistant", first.answer, payload=build_payload(first)),
    ]
    llm.prompts.clear()
    second = orch.run("es acmeretail.com.ec", history, workspace_id="ws1")

    # Deterministic resume: straight to the investigation, no planner call.
    assert intel.calls[-1] == {
        "workspace_id": "ws1",
        "ruc": "0991234567001",
        "domain": "acmeretail.com.ec",
        "refresh": False,
    }
    assert len(llm.prompts) == 1
    assert "Prepara al vendedor" in llm.prompts[0]  # the advisor, not the planner
    assert "investigación pendiente de ACME S.A." in llm.prompts[0]
    assert second.primary.sales_intel.status == "ok"


def test_affirmative_reply_uses_the_suggested_domain():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    intel = _FakeSalesIntel(status="needs_domain")
    orch = SearchOrchestrator(_DownLLM(), repo, sales_intel=intel)
    first = orch.run("Investiga a ACME S.A. para venta", workspace_id="ws1")
    history = [_turn(2, "assistant", first.answer, payload=build_payload(first))]

    orch.run("sí, ese", history, workspace_id="ws1")

    assert intel.calls[-1]["domain"] == "acme.com.ec"


def test_chip_commands_investigate_without_any_llm():
    """The chips the chat offers must work even with the LLM down."""
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    intel = _FakeSalesIntel()
    orch = SearchOrchestrator(_DownLLM(), repo, sales_intel=intel)

    res = orch.run("Investiga a ACME S.A. para venta", workspace_id="ws1")
    assert intel.calls[-1]["ruc"] == "0991234567001"
    assert "A quién llamar: Ana Pérez" in res.answer  # deterministic ficha

    orch.run("Actualiza la investigación de ACME S.A.", workspace_id="ws1")
    assert intel.calls[-1]["refresh"] is True

    orch.run("Investiga a ACME S.A. (RUC 0991234567001) para venta", workspace_id="ws1")
    assert intel.calls[-1]["ruc"] == "0991234567001"


def test_offline_natural_phrasing_still_investigates_with_the_fake_llm():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    intel = _FakeSalesIntel()
    orch = SearchOrchestrator(FakeLLM(), repo, sales_intel=intel)

    res = orch.run("¿Qué le propondría a ACME S.A.?", workspace_id="ws1")

    assert [c["ruc"] for c in intel.calls] == ["0991234567001"]
    assert res.primary.kind == "investigar"


def test_reference_to_a_row_of_the_history_resolves_by_ruc():
    repo = _RucRepo(
        {
            "call_center": [
                _company(name="UNO SA", ruc="0990000000001"),
                _company(name="DOS SA", ruc="0990000000002"),
            ]
        }
    )
    intel = _FakeSalesIntel()
    orch = SearchOrchestrator(
        _StubLLM(_investigar_plan(q=None, ref=2), "ok"), repo, sales_intel=intel
    )
    history = [
        _turn(1, "user", "call centers"),
        _turn(
            2,
            "assistant",
            "Encontré 2…",
            payload={
                "tasks": [
                    {
                        "label": "Call centers",
                        "applied_filter": {"q": "centros de llamadas"},
                        "total": 2,
                        "results": [
                            {"name": "UNO SA", "ruc": "0990000000001"},
                            {"name": "DOS SA", "ruc": "0990000000002"},
                        ],
                    }
                ]
            },
        ),
    ]

    orch.run("investiga la segunda", history, workspace_id="ws1")

    assert [c["ruc"] for c in intel.calls] == ["0990000000002"]


def test_at_most_one_investigation_per_turn():
    repo = _RucRepo(
        {
            "ACME S.A.": [_company(**_ACME)],
            "BETA S.A.": [_company(name="BETA S.A.", ruc="0992222222001")],
        }
    )
    intel = _FakeSalesIntel()
    plan = json.dumps(
        {
            "mode": "consultar",
            "tasks": [
                {"kind": "investigar", "q": "ACME S.A."},
                {"kind": "investigar", "q": "BETA S.A."},
            ],
        }
    )
    orch = SearchOrchestrator(_StubLLM(plan, "ok"), repo, sales_intel=intel)

    res = orch.run("investiga a ACME S.A. y a BETA S.A.", workspace_id="ws1")

    assert len(intel.calls) == 1  # the second one degraded to a lookup
    assert [t.kind for t in res.tasks] == ["investigar", "empresa"]
    assert res.tasks[1].results[0].name == "BETA S.A."


def test_investigation_without_workspace_or_with_a_failure_never_raises():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    orch = SearchOrchestrator(_DownLLM(), repo, sales_intel=_FakeSalesIntel())
    res = orch.run("Investiga a ACME S.A. para venta")  # no workspace
    assert res.primary.resolution == "unavailable"
    assert "no puedo investigarla desde aquí" in res.answer

    boom = SearchOrchestrator(
        _DownLLM(), repo, sales_intel=_FakeSalesIntel(boom=RuntimeError("scraper caído"))
    )
    res = boom.run("Investiga a ACME S.A. para venta", workspace_id="ws1")
    assert res.primary.resolution == "failed"
    assert "la investigación falló" in res.answer
    assert res.suggestions[0] == "Investiga a ACME S.A. para venta"  # retry chip


def test_history_block_carries_the_ficha_for_follow_ups():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    orch = SearchOrchestrator(_DownLLM(), repo, sales_intel=_FakeSalesIntel())
    res = orch.run("Investiga a ACME S.A. para venta", workspace_id="ws1")
    history = [_turn(2, "assistant", res.answer, payload=build_payload(res))]

    compact = history_block(history)
    detailed = history_block(history, rows=5)

    assert "ficha de venta lista de Acme (RUC 0991234567001)" in compact
    assert "Ana Pérez" not in compact  # the planner stays compact
    assert "contactos: Ana Pérez (Gerente de Experiencia del Cliente)" in detailed
    assert "encaje 78/100" in detailed


def test_lookup_missing_from_the_catalogue_falls_back_to_the_tax_registry():
    """A bank is not a SuperCías company: the seller still gets it, and it is
    saved so the ficha and later searches find it."""
    bank = EcCompany(ruc="1790010937001", name="BANCO PICHINCHA CA")
    saved: list[EcCompany] = []

    class _Repo:
        def list(self, flt):
            return []

        def count(self, flt):
            return 0

        def add_many(self, companies):
            saved.extend(companies)
            return len(companies)

    class _Tax:
        def find(self, query):
            return bank if "pichincha" in query.lower() else None

    plan = json.dumps(
        {"tasks": [{"kind": "empresa", "label": "Banco Pichincha", "q": "Banco Pichincha"}]}
    )
    orch = SearchOrchestrator(_StubLLM(plan), _Repo(), tax_registry=_Tax())

    out = orch.run("Banco Pichincha")

    assert [c.ruc for c in out.primary.results] == ["1790010937001"]
    assert out.primary.total == 1
    assert saved == [bank]


# --- respuestas simuladas: nunca se muestran al usuario ---------------------
def test_simulated_llm_text_never_replaces_the_deterministic_investigation():
    repo = _RucRepo({"ACME S.A.": [_company(**_ACME)]})
    sim = FakeLLM().complete("hola")  # the fake's placeholder
    llm = _StubLLM(_investigar_plan(), sim)
    orch = SearchOrchestrator(llm, repo, sales_intel=_FakeSalesIntel())

    res = orch.run("investiga a ACME S.A.", workspace_id="ws1")

    assert "simulada" not in res.answer
    assert "Encaje con contact center: 78/100" in res.answer


def test_simulated_llm_text_never_replaces_the_deterministic_synthesis():
    repo = _RoutingRepo(
        {"TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.")], "call_center": [_company()]}
    )
    llm = _StubLLM(_TWO_TASK_PLAN, FakeLLM().complete("hola"))
    res = SearchOrchestrator(llm, repo).run("compara TRANSFERUNION S.A. con los call centers de Guayas")
    assert "simulada" not in res.answer
    assert "• Call centers en Guayas:" in res.answer


def test_fake_llm_declares_itself_simulated():
    from app.application.ports.llm import is_simulated_text, llm_is_simulated

    fake = FakeLLM()
    assert llm_is_simulated(fake) is True
    assert llm_is_simulated(_StubLLM("x")) is False
    assert is_simulated_text(fake.complete("hola")) is True
    assert is_simulated_text("Respuesta real") is False


def test_empty_catalogue_says_so_instead_of_suggesting_fewer_filters():
    """Base sin catálogo (instalación nueva o copia de pruebas): "prueba con
    menos filtros" sería un mal consejo; hay que decir que la fuente falta."""
    from app.application.agents.search_orchestrator import EC_EMPTY_NOTE

    orch = SearchOrchestrator(FakeLLM(), _RoutingRepo({None: []}))  # nada cargado
    res = orch.run("empresa de medicina prepagada")
    assert res.primary.total == 0
    assert "vacío" in res.answer and "ingest_supercias" in res.answer
    assert "menos filtros" not in res.answer
    assert res.primary.coverage == EC_EMPTY_NOTE
    assert res.suggestions == []


def test_catalogue_with_rows_keeps_the_usual_no_results_answer():
    orch = SearchOrchestrator(FakeLLM(), _RoutingRepo({}))  # hay catálogo, nada coincide
    res = orch.run("empresas de unicornios espaciales")
    assert "vacío" not in res.answer and "No encontré" in res.answer


# --- respaldo fuera del registro (Apollo / web) -------------------------------
class _External:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def search(self, filters):
        self.calls.append(filters)
        return self.result


def test_no_registry_match_falls_back_to_apollo_and_web():
    from app.application.dto.external import ProspectHit, ProspectSearchResult

    ext = _External(
        ProspectSearchResult(
            hits=[
                ProspectHit(name="Ana", title="Gerente General", company="Salud Total", company_domain="saludtotal.ec"),
                ProspectHit(name="Luis", title="Gerente Comercial", company="Salud Total", company_domain="saludtotal.ec"),
                ProspectHit(name="Confiamed", company="Confiamed", company_domain="confiamed.com.ec"),
            ],
            provider="apollo+scraping",
        )
    )
    orch = SearchOrchestrator(FakeLLM(), _RoutingRepo({}), external_search=ext)
    res = orch.run("empresa de medicina prepagada")

    assert len(ext.calls) == 1 and "Ecuador" in ext.calls[0].org_locations[0]
    ext_rows = res.primary.external
    assert [c.name for c in ext_rows] == ["Salud Total", "Confiamed"]
    assert ext_rows[0].contacts == 2 and ext_rows[0].domain == "saludtotal.ec"
    assert "Fuera del registro" in res.answer and "Salud Total" in res.answer
    assert "No están verificadas" in res.answer


def test_registry_hits_never_trigger_the_external_search():
    ext = _External(None)
    repo = _RoutingRepo({"medicina_prepagada": [_company(name="SALUD SA")], "empresa de medicina prepagada": [_company(name="SALUD SA")]})
    orch = SearchOrchestrator(FakeLLM(), repo, external_search=ext)
    res = orch.run("empresa de medicina prepagada")
    assert res.primary.total >= 1
    assert ext.calls == []


def test_unconfigured_external_source_is_explained():
    from app.application.dto.external import ProspectSearchResult

    ext = _External(ProspectSearchResult(provider="none", error="Define APOLLO_API_KEY"))
    orch = SearchOrchestrator(FakeLLM(), _RoutingRepo({}), external_search=ext)
    res = orch.run("empresa de medicina prepagada")
    assert "APOLLO_API_KEY" in res.answer
    assert res.primary.external == []


def test_offline_sentence_naming_a_sector_retries_by_ciiu_when_text_finds_nothing():
    """"empresas de salud y atencion medica" sin plan del LLM: la frase literal
    no coincide con ninguna actividad del registro, pero nombra el sector
    Salud → se reintenta por sus códigos CIIU en vez de responder 0."""
    message = "empresas de salud y atencion medica"
    clinic = _company("HOSPITAL METROPOLITANO SA", ruc="1790000000001")
    repo = _RoutingRepo({message: [], "salud": [clinic]})
    orch = SearchOrchestrator(_FailingLLM("no es json"), repo)

    out = orch.run(message)

    t = out.primary
    assert t.total == 1
    assert t.filter.sector == "salud"
    assert t.filter.q is None
    assert "Q862" in t.filter.ciiu_prefixes
    assert any("sector Salud" in n for n in t.notes)


def test_sector_retry_keeps_a_literal_match():
    """Si el texto ya encontró algo (p. ej. una empresa por su nombre), no se
    cambia a búsqueda por sector."""
    message = "clinica kennedy"
    row = _company("CLINICA KENNEDY SA", ruc="0990000000001")
    repo = _RoutingRepo({message: [row], "salud": [_company(), _company()]})
    orch = SearchOrchestrator(_FailingLLM("no es json"), repo)

    t = orch.run(message).primary

    assert t.total == 1
    assert t.filter.sector is None


def test_current_clients_are_excluded_from_searches_but_flagged_on_lookup():
    from app.application.client_exclusion import ClientExclusion
    from app.application.dto.context import ExistingClient

    repo = _RoutingRepo(
        {
            "TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.", ruc="0991111111001")],
            "call_center": [_company()],
        }
    )
    llm = _StubLLM(_TWO_TASK_PLAN, "Respuesta.")
    exclusion = ClientExclusion.from_clients(
        [ExistingClient(name="Transferunion"), ExistingClient(name="", ruc="0993333333001")]
    )
    orch = SearchOrchestrator(llm, repo, exclusion=lambda: exclusion)

    res = orch.run("compara TRANSFERUNION S.A. con los call centers de Guayas")

    lookup, sector = res.tasks
    # The sector search carries the exclusion down to the SQL filter…
    assert sector.filter.exclude_rucs == ("0993333333001",)
    assert sector.filter.exclude_name_patterns == ("%tr_nsf_r_n__n%",)
    # …while a company asked for by name still resolves, flagged as a client.
    assert lookup.filter.exclude_name_patterns == ()
    assert any("cliente actual" in n for n in lookup.notes)


# --- toda pregunta tiene respuesta ---------------------------------------


class _ExplodingRepo(_RoutingRepo):
    def list(self, flt):
        raise RuntimeError("BD caída")

    def count(self, flt):
        raise RuntimeError("BD caída")


def test_consult_question_with_nothing_on_screen_and_llm_down_still_answers():
    """Pregunta sin datos en pantalla y con el redactor caído: nada de
    «No pude redactar», sino qué puede hacer el chat y cómo pedirlo."""
    plan = json.dumps({"mode": "consultar", "intent": "Duda", "title": "Duda", "tasks": []})
    orch = SearchOrchestrator(_FailingLLM(plan), _RoutingRepo({}))

    res = orch.run("¿qué me recomiendas hacer hoy?")

    assert res.answer.strip()
    assert "No pude redactar" not in res.answer
    assert "Puedo ayudarte" in res.answer


def test_unexpected_failure_inside_the_turn_still_returns_an_answer(monkeypatch):
    """Un fallo inesperado del turno no se convierte en un 500: se responde
    con un texto honesto y chips que sí funcionan."""
    orch = SearchOrchestrator(FakeLLM(), _RoutingRepo({}))

    def boom(*a, **kw):
        raise RuntimeError("fallo interno")

    monkeypatch.setattr(orch, "_execute", boom)
    res = orch.run("call centers en Guayas")

    assert res.answer.startswith("Tuve un problema interno")
    assert res.mode == "consultar"
    assert res.tasks == []
    assert res.suggestions
    assert build_payload(res)["tasks"] == []


def test_patch_failure_still_returns_an_answer():
    orch = SearchOrchestrator(FakeLLM(), _ExplodingRepo({}))

    res = orch.run_patch({"set": {"province": "Pichincha"}}, [], label="Provincia: Pichincha")

    assert res.answer.strip()
