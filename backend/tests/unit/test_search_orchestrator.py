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
    """Routes list/count by the filter's q, and records every filter — the
    stand-in for the catalogue the workers hit in parallel."""

    def __init__(self, by_q: dict[str | None, list[EcCompany]]) -> None:
        self._by_q = by_q
        self.filters: list = []

    def list(self, flt):
        self.filters.append(flt)
        return list(self._by_q.get(flt.q, []))

    def count(self, flt):
        return len(self._by_q.get(flt.q, []))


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
            "centros de llamadas": [_company(), _company(name="OTRO BPO SA", ruc="0992222222001")],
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
    assert res.tasks[1].filter.province == "Guayas"
    assert res.tasks[1].total == 2
    assert res.intent.startswith("Comparar TRANSFERUNION")
    assert res.title == "TRANSFERUNION vs call centers"
    # Multi-task → the answer comes from the synthesis LLM call.
    assert res.answer == "Respuesta sintetizada con ambos totales."


def test_history_reaches_the_planner_prompt():
    repo = _RoutingRepo({"centros de llamadas": [_company()]})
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
    repo = _RoutingRepo({"informática": [_company(name="SOFTWARE ANDINO SA")]})
    llm = _StubLLM(
        '{"intent":"software","title":"Software","tasks":[{"kind":"sector","label":"Software","q":"informática"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("empresas de software")

    assert len(llm.prompts) == 1  # planner only, no synthesis call
    assert res.answer.startswith("Encontré 1 compañías en Ecuador")
    assert "“informática”" in res.answer


def test_synthesis_failure_falls_back_to_deterministic_summaries():
    repo = _RoutingRepo(
        {
            "TRANSFERUNION S.A.": [_company(name="TRANSFERUNION S.A.")],
            "centros de llamadas": [_company()],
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
            if flt.q == "centros de llamadas":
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
    repo = _RoutingRepo({"informática": [_company(name="SOFTWARE ANDINO SA", revenue=1_200_000.0)]})
    llm = _StubLLM(
        '{"intent":"software","title":"Software","tasks":[{"kind":"sector","label":"Software Quito","q":"informática","city":"Quito"}]}'
    )
    orch = SearchOrchestrator(llm, repo)
    res = orch.run("software en Quito")

    payload = build_payload(res)
    assert payload["tasks"][0]["applied_filter"]["q"] == "informática"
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
    repo = _InsightRepo({"centros de llamadas": [_company()]}, _insight())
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


def test_search_turn_does_not_pay_for_aggregates():
    """Modo "buscar": ni agregados ni llamada de síntesis — el camino barato
    de siempre."""
    repo = _InsightRepo(
        {"informática": [_company(name="SOFTWARE ANDINO SA")]}, _insight()
    )
    llm = _StubLLM(
        '{"mode":"buscar","intent":"software","title":"Software",'
        '"tasks":[{"kind":"sector","label":"Software","q":"informática"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("empresas de software")

    assert repo.insight_calls == 0
    assert len(llm.prompts) == 1  # solo el planner
    assert res.mode == "buscar"
    assert res.primary.insight is None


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

    repo = _BoomInsight({"centros de llamadas": [_company()]}, _insight())
    llm = _StubLLM(_CONSULT_PLAN, "Respuesta del asesor.")
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("¿cuántos call centers hay?")

    assert res.primary.insight is None
    assert res.primary.total == 1  # la búsqueda sí se ejecutó
    assert res.answer == "Respuesta del asesor."


def test_deterministic_answer_reports_the_aggregates_when_the_llm_is_down():
    repo = _InsightRepo({"centros de llamadas": [_company()]}, _insight())
    llm = _FailingLLM(_CONSULT_PLAN)  # el asesor revienta
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("¿en qué provincia se concentran?")

    # Sin LLM, los agregados SON la parte informativa de la respuesta.
    assert "la mayor concentración está en guayas (3, 75%)" in res.answer.lower()
    assert "2 tienen teléfono marcable (50%)" in res.answer
    assert "3 son de alta afinidad" in res.answer


# --- sugerencias: qué preguntar después ---------------------------------
def test_suggestions_are_built_from_the_filter_and_the_insight():
    repo = _InsightRepo({"centros de llamadas": [_company()]}, _insight())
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
    repo = _RoutingRepo({"centros de llamadas": []})
    llm = _StubLLM(
        '{"mode":"buscar","intent":"","title":"","tasks":[{"kind":"sector",'
        '"label":"Call centers en Bolívar","q":"centros de llamadas",'
        '"province":"Bolívar"}]}'
    )
    orch = SearchOrchestrator(llm, repo)

    res = orch.run("call centers en Bolívar")

    assert "Búscalas en todo el país, no solo en Bolívar" in res.suggestions


def test_suggestions_for_one_company_are_about_that_company():
    repo = _RoutingRepo({"0990098765001": [_company(province="GUAYAS")]})
    orch = SearchOrchestrator(_StubLLM("{}"), repo)

    res = orch.run("0990098765001")

    assert "¿Por qué encajaría con un contact center?" in res.suggestions
    assert "Muéstrame empresas parecidas en GUAYAS" in res.suggestions
