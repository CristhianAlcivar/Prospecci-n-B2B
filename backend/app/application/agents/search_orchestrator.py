"""Orchestrator–worker agent over the Ecuador catalogue (chat de empresas).

The chat is not a query box with extra steps: you can SEARCH ("call centers en
Guayas") but also CONSULT it ("¿en qué provincia hay más?", "¿a cuál llamo
primero?"), and every turn comes back with follow-ups you can click.

1. PLANNER (orchestrator, LLM): reads the conversation history plus the new
   message and decides the turn's MODE — ``buscar`` (the user wants a list of
   companies) or ``consultar`` (a question, a panorama, a recommendation: the
   text IS the answer) — then decomposes it into 0..3 TASKS. A follow-up
   ("de esas, solo las de Guayas") inherits the previous turn's filters; a
   comparison becomes several tasks; a question answerable from what is
   already on screen becomes ZERO tasks and hits no database at all.
2. WORKERS: each task queries the catalogue concurrently in its own thread —
   safe because the SQL repository opens one short-lived session per call
   (unlike the web-scraping ladder, which must stay single-threaded). Tasks
   the planner marked as ``analisis`` also compute an INSIGHT: aggregates over
   the whole matching set (distribution by province, dialable phones, high-fit
   count), which is what lets the agent inform instead of just list.
3. SYNTHESIS (orchestrator, LLM): writes ONE answer grounded exclusively in
   what the workers returned — in ``consultar`` mode it answers the question
   and closes with a recommendation. Every LLM step degrades to a
   deterministic summary, so the chat keeps working offline.

Finally the turn carries SUGGESTIONS: next questions computed from the applied
filter and the insight (no LLM, no invented filters) that the UI renders as
clickable chips.

The interpretation guardrails (verbatim company names, dropped hallucinated
bounds, legal-status three-state…) are NOT re-implemented here: every task
goes through ``interpret_task`` from ``company_chat``, where they live.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from ..llm_json import extract_json_object
from ..ports.llm import LLMPort
from ..use_cases.company_chat import (
    describe_criteria,
    extract_lone_ruc,
    format_money,
    interpret_task,
    summarize_results,
)
from ...domain.entities.ec_company import EcCompany
from ...domain.entities.search_conversation import SearchChatMessage
from ...domain.repositories.ec_company_repository import (
    EcCompanyFilter,
    EcCompanyInsight,
    EcCompanyRepository,
)
from ...domain.services.genesys_fit import score_genesys_fit

logger = logging.getLogger("prospeccion.search_orchestrator")

_PLANNER_SYSTEM = (
    "Eres el orquestador de búsqueda de un asistente de prospección B2B en "
    "Ecuador. Respondes SIEMPRE con JSON válido y nada más."
)

_PLANNER_PROMPT = """Planifica el turno del asistente sobre el registro oficial de compañías \
de Ecuador (SuperCías).

## 1. Decide el modo del turno
- "buscar": el usuario quiere una LISTA de empresas ("call centers en Guayas", \
"las 20 más grandes"). La tabla de resultados es la respuesta.
- "consultar": el usuario PREGUNTA algo — un panorama ("¿cuántas hay?", "¿en \
qué provincia se concentran?", "¿cuántas tienen teléfono?"), una comparación, \
un porqué o una recomendación ("¿a cuál llamo primero?", "¿qué me \
recomiendas?", "¿vale la pena este sector?"). Aquí el TEXTO es la respuesta.

## 2. Divide el turno en TAREAS (máximo {max_tasks})
Cada tarea la ejecuta un trabajador en paralelo y es un filtro completo sobre \
el registro. Casi siempre basta UNA. Usa varias SOLO si el usuario pide cosas \
distintas a la vez: comparar una empresa concreta con un sector, dos sectores o \
dos provincias "por separado", varias empresas por nombre.

En modo "consultar", si la pregunta se responde con lo que YA aparece en el \
historial (las empresas que acabas de mostrar: sus nombres, ciudades, ventas, \
empleados, teléfonos), devuelve "tasks": [] y no consultes nada nuevo.

## Historial de la conversación (del más antiguo al más reciente)
{history}

Si el mensaje nuevo es un SEGUIMIENTO ("de esas…", "solo las de…", "¿y con \
teléfono?", "ordénalas por empleados", "quita ese filtro"), parte de los filtros \
de la última búsqueda del historial y modifica SOLO lo que el usuario cambió, \
conservando el resto. Si el mensaje cambia de tema, ignora los filtros \
anteriores.

## Cómo llenar cada tarea
Primero decide su "kind":

1. "sector": busca un TIPO de empresa (actividad o industria). La actividad \
económica está EN ESPAÑOL (clasificación CIIU de Ecuador), así que "q" va en \
español, nunca en inglés. Traduce el sector a la(s) palabra(s) que aparecerían \
en el texto oficial, por ejemplo:
- call center / BPO / contact center → "centros de llamadas"
- software / IT / tecnología → "informática"
- fintech / financiera → "financieras"
- logística / courier → "transporte"
- agroindustria banano → "banano"
Usa 1-3 palabras clave (raíces singulares cuando puedas).

2. "empresa": busca UNA empresa concreta por su nombre propio o su RUC (13 \
dígitos). "q" lleva el nombre o el RUC LITERAL, copiado tal cual (NO lo \
traduzcas a palabras de sector, no quites sufijos como "S.A." o "CIA. LTDA.") y \
NO inventes filtros de actividad, ventas o empleados que el usuario no pidió.

3. "analisis": el usuario quiere el PANORAMA de un conjunto (cuántas son, cómo \
se reparten por provincia, cuántas tienen teléfono, qué actividades pesan más) \
más que las filas. Se llena con los mismos campos que "sector"; además calculo \
los agregados de TODAS las coincidencias. Úsalo siempre que el modo sea \
"consultar" y haga falta consultar el registro.

Campos de cada tarea:
{{
  "kind": "sector | empresa | analisis",
  "label": "3-6 palabras que resuman la tarea (se muestran al usuario)",
  "q": "sector: palabra(s) clave EN ESPAÑOL. empresa: nombre o RUC tal cual. null si no aplica",
  "province": "provincia de Ecuador SOLO si el usuario la dice, o null",
  "city": "ciudad o cantón SOLO si el usuario lo nombra. NO deduzcas la provincia desde la ciudad. null si no aplica",
  "legal_status": "NO incluyas este campo salvo que el usuario nombre la situación legal ('inactivas' => 'INACTIVA'). Pon null explícito SOLO si pide incluir todas las situaciones ('incluye las liquidadas'). En kind=empresa: SIEMPRE null",
  "has_phone": "true SOLO si pide empresas con teléfono; null en caso contrario",
  "min_revenue": "facturación anual mínima en USD como entero, o null (p.ej. 'más de 1 millón' => 1000000)",
  "max_revenue": "facturación anual máxima en USD o null",
  "min_employees": "número mínimo de empleados o null",
  "max_employees": "número máximo de empleados o null",
  "order_by": "revenue | employees | net_profit | assets | name | genesys_score (por defecto revenue; genesys_score cuando pida las que más necesiten o mejor encajen con un contact center)"
}}

## Respuesta
Devuelve SOLO este JSON:
{{
  "mode": "buscar | consultar",
  "intent": "una frase corta en español de lo que entendiste",
  "title": "título de máximo 6 palabras para el hilo de conversación",
  "tasks": [ …de 0 a {max_tasks} tareas… ]
}}

Ejemplos:
- Sin historial, "call centers grandes en Guayas" → {{"mode":"buscar","intent":"Call centers grandes en Guayas","title":"Call centers en Guayas","tasks":[{{"kind":"sector","label":"Call centers en Guayas","q":"centros de llamadas","province":"Guayas"}}]}}
- Historial: [Usuario: call centers en Pichincha | Asistente: 74 coincidencias]; mensaje "solo las de más de 100 empleados" → {{"mode":"buscar","intent":"Call centers de Pichincha con más de 100 empleados","title":"Call centers en Pichincha","tasks":[{{"kind":"sector","label":"Call centers Pichincha >100 empleados","q":"centros de llamadas","province":"Pichincha","min_employees":100}}]}}
- "compara TRANSFERUNION S.A. con los call centers de Guayas" → {{"mode":"consultar","intent":"Comparar TRANSFERUNION S.A. con los call centers de Guayas","title":"TRANSFERUNION vs call centers","tasks":[{{"kind":"empresa","label":"Ficha de TRANSFERUNION S.A.","q":"TRANSFERUNION S.A.","legal_status":null}},{{"kind":"sector","label":"Call centers en Guayas","q":"centros de llamadas","province":"Guayas"}}]}}
- "¿en qué provincia se concentran los call centers?" → {{"mode":"consultar","intent":"Distribución de los call centers por provincia","title":"Call centers por provincia","tasks":[{{"kind":"analisis","label":"Call centers del país","q":"centros de llamadas"}}]}}
- Historial con 20 empresas ya mostradas; mensaje "¿a cuál llamo primero?" → {{"mode":"consultar","intent":"Priorizar a quién contactar de la lista mostrada","title":"A quién llamar primero","tasks":[]}}

## Mensaje nuevo del usuario
{message}"""

_SYNTH_SYSTEM = (
    "Eres un asistente de prospección B2B en Ecuador. Respondes en español, "
    "breve y directo, usando SOLO datos que aparezcan en los resultados que te "
    "entregan."
)

_SYNTH_PROMPT = """Redacta la respuesta del asistente para el turno actual del chat de búsqueda \
de empresas.

## Historial de la conversación
{history}

## Mensaje del usuario
{message}

## Resultados de los trabajadores (única fuente de verdad)
{outcomes}

## Instrucciones
- 2 a 5 frases en español, tono profesional y directo; responde exactamente a \
lo que pidió el usuario.
- Menciona el total de coincidencias de cada tarea. Las tablas con las filas se \
muestran aparte: no las repitas ni listes más de 3 empresas por su nombre.
- Si hay varias tareas, compara brevemente lo más relevante.
- No inventes NINGÚN dato que no esté en los resultados; si una tarea falló o \
no encontró nada, dilo tal cual.
- Sin markdown ni viñetas: solo texto corrido."""

_ADVISOR_SYSTEM = (
    "Eres un asesor comercial B2B en Ecuador que trabaja con el registro "
    "oficial de compañías. Respondes en español, con números concretos y "
    "SOLO con los datos que te entregan; nunca inventas empresas ni cifras."
)

_ADVISOR_PROMPT = """Responde la PREGUNTA del usuario en el chat de prospección. Aquí el \
texto es la respuesta: el usuario no pidió una lista, pidió que le informes o \
le recomiendes algo.

## Historial de la conversación (incluye las empresas ya mostradas)
{history}

## Pregunta del usuario
{message}

## Datos consultados para este turno (única fuente de verdad)
{outcomes}

## Instrucciones
- Empieza respondiendo exactamente lo que preguntó, con las CIFRAS concretas \
(totales, cuántas por provincia, cuántas con teléfono, facturación). Nada de \
rodeos ni de repetir la pregunta.
- Puedes nombrar hasta 3 empresas; las tablas se muestran aparte.
- Cierra con UNA recomendación accionable para vender contact center \
(a quién priorizar y por qué), en la misma línea de texto.
- Si los datos no alcanzan para responder, dilo y di qué haría falta preguntar.
- Máximo 6 frases. Sin markdown ni viñetas: texto corrido."""


@dataclass(frozen=True)
class PlannedTask:
    """One unit of work the planner delegated to a worker."""

    label: str
    filter: EcCompanyFilter
    lookup: bool
    # kind="analisis": the worker also computes the aggregate insight.
    analyze: bool = False


@dataclass
class TaskOutcome:
    """What a worker brought back for its task."""

    label: str
    filter: EcCompanyFilter
    lookup: bool
    results: list[EcCompany] = field(default_factory=list)
    total: int = 0
    error: str | None = None
    # Aggregates over the WHOLE matching set (analysis tasks only).
    insight: EcCompanyInsight | None = None


@dataclass
class OrchestratedSearch:
    answer: str
    intent: str
    title: str
    tasks: list[TaskOutcome]
    # "buscar" (the table is the answer) | "consultar" (the text is).
    mode: str = "buscar"
    # Clickable next questions for the UI (deterministic, no LLM).
    suggestions: list[str] = field(default_factory=list)

    @property
    def primary(self) -> TaskOutcome:
        """First task = the backward-compatible single filter/results view.

        A ``consultar`` turn answered straight from the history runs no task
        at all, so this falls back to an EMPTY outcome instead of blowing up:
        the top-level filter/results/total of the response are then simply
        empty and the UI draws no table."""
        if not self.tasks:
            return TaskOutcome(label="", filter=EcCompanyFilter(limit=0), lookup=False)
        return self.tasks[0]


class SearchOrchestrator:
    def __init__(
        self,
        llm: LLMPort,
        repo: EcCompanyRepository,
        *,
        max_results: int = 20,
        max_tasks: int = 3,
        max_workers: int = 3,
    ) -> None:
        self._llm = llm
        self._repo = repo
        self._max = max_results
        self._max_tasks = max_tasks
        self._max_workers = max_workers

    # --- entry point ----------------------------------------------------
    def run(
        self, message: str, history: Sequence[SearchChatMessage] = ()
    ) -> OrchestratedSearch:
        message = (message or "").strip()
        # Deterministic shortcut: a bare 13-digit RUC needs no planning at
        # all — one lookup task, no LLM anywhere (offline mode included).
        ruc = extract_lone_ruc(message)
        if ruc is not None:
            task = PlannedTask(
                label=f"Empresa con RUC {ruc}",
                filter=EcCompanyFilter(q=ruc, limit=self._max),
                lookup=True,
            )
            outcomes = self._execute([task])
            intent = f"Buscar la empresa con RUC {ruc}"
            return OrchestratedSearch(
                answer=self._deterministic_answer(outcomes),
                intent=intent,
                title=f"Empresa RUC {ruc}",
                tasks=outcomes,
                suggestions=suggest_followups(outcomes),
            )

        plan = self._plan(message, history)
        tasks, intent, title, planned, mode = self._tasks_from_plan(plan, message)
        outcomes = self._execute(tasks)
        answer = self._synthesize(
            message, history, outcomes, planned=planned, mode=mode
        )
        return OrchestratedSearch(
            answer=answer,
            intent=intent,
            title=title,
            tasks=outcomes,
            mode=mode,
            suggestions=suggest_followups(outcomes),
        )

    # --- 1. planner (orchestrator LLM) ----------------------------------
    def _plan(
        self, message: str, history: Sequence[SearchChatMessage]
    ) -> dict | None:
        if not message:
            return None
        try:
            raw = self._llm.complete(
                _PLANNER_PROMPT.format(
                    max_tasks=self._max_tasks,
                    history=history_block(history),
                    message=message,
                ),
                system=_PLANNER_SYSTEM,
                temperature=0.1,
                max_tokens=700,
            )
        except Exception as exc:  # provider/network failure -> verbatim fallback
            logger.warning("search planner LLM failed: %s", exc)
            return None
        return extract_json_object(raw)

    def _tasks_from_plan(
        self, plan: dict | None, message: str
    ) -> tuple[list[PlannedTask], str, str, bool, str]:
        if plan:
            mode = (
                "consultar"
                if str(plan.get("mode") or "").strip().lower() == "consultar"
                else "buscar"
            )
            raw_tasks = plan.get("tasks")
            # A planner that answers from the history alone returns tasks: [].
            # Only honour that in "consultar" mode: an empty plan for a search
            # would silently show nothing.
            answers_from_history = (
                mode == "consultar" and isinstance(raw_tasks, list) and not raw_tasks
            )
            if not isinstance(raw_tasks, list):
                # Tolerant path: a model that ignored the tasks array and
                # replied with one legacy-style filter object still works —
                # the whole plan becomes the single task.
                raw_tasks = [plan] if any(k in plan for k in ("q", "kind")) else []
            tasks: list[PlannedTask] = []
            for item in raw_tasks[: self._max_tasks]:
                if not isinstance(item, dict):
                    continue
                flt, lookup = interpret_task(item, message, max_results=self._max)
                label = str(item.get("label") or "").strip()[:80]
                kind = str(item.get("kind") or "").strip().lower()
                tasks.append(
                    PlannedTask(
                        label=label or (flt.q or "búsqueda"),
                        filter=flt,
                        lookup=lookup,
                        # Aggregates are what a "consultar" turn answers with,
                        # so compute them for any task of a consult turn — not
                        # only when the planner remembered to say "analisis".
                        analyze=kind == "analisis" or (mode == "consultar" and not lookup),
                    )
                )
            if tasks or answers_from_history:
                intent = str(plan.get("intent") or "").strip()[:200]
                title = str(plan.get("title") or "").strip()[:120]
                logger.info(
                    "search plan (%s): %d task(s) — %s",
                    mode,
                    len(tasks),
                    "; ".join(t.label for t in tasks) or "sin consultas (usa historial)",
                )
                return tasks, intent, title, True, mode
        # Offline / non-JSON plan: the whole message becomes one verbatim
        # task — exactly the degradation the single-shot chat always had.
        flt, lookup = interpret_task(None, message, max_results=self._max)
        return (
            [PlannedTask(label=message[:80] or "búsqueda", filter=flt, lookup=lookup)],
            "",
            "",
            False,
            "buscar",
        )

    # --- 2. workers ------------------------------------------------------
    def _execute(self, tasks: Sequence[PlannedTask]) -> list[TaskOutcome]:
        if not tasks:
            # "Consultar" turn answered from the history: nothing to query.
            # (Also keeps ThreadPoolExecutor from being built with 0 workers.)
            return []
        if len(tasks) == 1:
            return [self._run_task(tasks[0])]
        workers = min(self._max_workers, len(tasks))
        with ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="search-worker"
        ) as pool:
            # pool.map keeps the plan's order, so tasks[0] stays primary.
            return list(pool.map(self._run_task, tasks))

    def _run_task(self, task: PlannedTask) -> TaskOutcome:
        started = time.perf_counter()
        try:
            results = self._repo.list(task.filter)
            total = self._repo.count(task.filter)
        except Exception as exc:
            logger.warning("search worker '%s' failed: %s", task.label, exc)
            return TaskOutcome(
                label=task.label,
                filter=task.filter,
                lookup=task.lookup,
                error=str(exc),
            )
        insight = self._insight(task) if task.analyze else None
        logger.info(
            "search worker '%s': %d/%d in %.0f ms%s",
            task.label,
            len(results),
            total,
            (time.perf_counter() - started) * 1000,
            " (+insight)" if insight is not None else "",
        )
        return TaskOutcome(
            label=task.label,
            filter=task.filter,
            lookup=task.lookup,
            results=results,
            total=total,
            insight=insight,
        )

    def _insight(self, task: PlannedTask) -> EcCompanyInsight | None:
        """Aggregates for an analysis task. Best-effort on purpose: a repo
        without ``insight`` (or a failing aggregate) must degrade to the plain
        search, never break the turn."""
        compute = getattr(self._repo, "insight", None)
        if compute is None:
            return None
        try:
            return compute(task.filter)
        except Exception as exc:
            logger.warning("insight for '%s' failed: %s", task.label, exc)
            return None

    # --- 3. synthesis ----------------------------------------------------
    def _synthesize(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        outcomes: list[TaskOutcome],
        *,
        planned: bool,
        mode: str = "buscar",
    ) -> str:
        deterministic = self._deterministic_answer(outcomes)
        consult = mode == "consultar"
        # The LLM only writes the answer when it can add something over the
        # deterministic summary: answering a QUESTION (consultar), tying a
        # follow-up to the history, or weaving several tasks together. First
        # message + single search = keep the proven deterministic phrasing
        # (and its zero cost / zero risk).
        if not planned or (not consult and len(outcomes) == 1 and not history):
            return deterministic
        try:
            raw = self._llm.complete(
                (_ADVISOR_PROMPT if consult else _SYNTH_PROMPT).format(
                    # A consultative answer often reasons about the rows the
                    # user is looking at ("¿a cuál llamo primero?"), so its
                    # history carries them; the planner's stays compact.
                    history=history_block(history, rows=5 if consult else 0),
                    message=message,
                    outcomes=self._outcomes_block(outcomes),
                ),
                system=_ADVISOR_SYSTEM if consult else _SYNTH_SYSTEM,
                temperature=0.3,
                max_tokens=450 if consult else 350,
            )
        except Exception as exc:
            logger.warning("search synthesis LLM failed: %s", exc)
            return deterministic
        answer = (raw or "").strip()
        return answer[:1500] if answer else deterministic

    @staticmethod
    def _deterministic_answer(outcomes: list[TaskOutcome]) -> str:
        if not outcomes:
            # A consult turn whose LLM died with nothing queried: say so
            # instead of returning an empty bubble.
            return (
                "No pude redactar la respuesta en este momento. Vuelve a "
                "preguntarlo o pídeme la búsqueda directamente."
            )
        parts: list[str] = []
        for o in outcomes:
            if o.error is not None:
                parts.append(
                    f"No pude ejecutar la búsqueda «{o.label}»; inténtalo de nuevo."
                )
                continue
            text = summarize_results(
                "", o.filter, o.results, o.total, lookup=o.lookup
            )
            # Analysis tasks add their aggregates: without an LLM these
            # numbers ARE the informative part of the answer.
            extra = describe_insight(o.insight)
            parts.append(f"{text} {extra}" if extra else text)
        if len(parts) == 1:
            return parts[0]
        return "\n".join(
            f"• {o.label}: {text}" for o, text in zip(outcomes, parts)
        )

    @staticmethod
    def _outcomes_block(outcomes: list[TaskOutcome]) -> str:
        if not outcomes:
            return (
                "(no se consultó el registro en este turno: responde con lo que "
                "ya aparece en el historial)"
            )
        blocks: list[str] = []
        for i, o in enumerate(outcomes, start=1):
            head = f"### Tarea {i}: {o.label}"
            if o.error is not None:
                blocks.append(f"{head}\nFalló: no se pudo consultar el registro.")
                continue
            crit = describe_criteria(o.filter) or "sin filtros"
            lines = [head, f"Criterios: {crit}. Total de coincidencias: {o.total}."]
            if o.insight is not None:
                lines.append(insight_block(o.insight))
            if o.results:
                lines.append("Primeras filas:")
                for c in o.results[:5]:
                    place = c.city or c.province or "s/d"
                    rev = (
                        format_money(c.revenue)
                        if c.revenue is not None
                        else "sin ventas declaradas"
                    )
                    emp = (
                        f"{c.employees} empleados"
                        if c.employees is not None
                        else "empleados s/d"
                    )
                    lines.append(f"- {c.name} (RUC {c.ruc}, {place}) — {rev}, {emp}")
            else:
                lines.append("Sin resultados.")
            blocks.append("\n".join(lines))
        return "\n\n".join(blocks)


# --- informe: aggregates rendered for prompts and for the answer ---------
def insight_block(ins: EcCompanyInsight) -> str:
    """The aggregates as prompt text — the numbers the advisor may cite."""
    bits = [
        f"Panorama del conjunto completo ({ins.total} empresas): "
        f"{ins.with_phone} con teléfono marcable, "
        f"{ins.with_financials} con estados financieros, "
        f"{ins.high_fit} de alta afinidad con contact center."
    ]
    if ins.revenue_total:
        bits.append(f"Facturación sumada: {format_money(ins.revenue_total)}.")
    if ins.employees_total and ins.with_employees:
        bits.append(
            f"Empleados sumados: {ins.employees_total} "
            f"(promedio {ins.employees_total / ins.with_employees:.0f})."
        )
    if ins.by_province:
        top = ", ".join(f"{name} {n}" for name, n in ins.by_province)
        bits.append(f"Por provincia: {top}.")
    if ins.by_activity:
        top = ", ".join(f"{name[:60]} {n}" for name, n in ins.by_activity[:3])
        bits.append(f"Actividades más frecuentes: {top}.")
    return " ".join(bits)


def describe_insight(ins: EcCompanyInsight | None) -> str:
    """One extra sentence for the deterministic (LLM-free) answer: where the
    set is concentrated and how much of it is actually contactable."""
    if ins is None or ins.total <= 0:
        return ""
    bits: list[str] = []
    if ins.by_province:
        name, n = ins.by_province[0]
        share = round(100 * n / ins.total)
        bits.append(f"La mayor concentración está en {name} ({n}, {share}%)")
    if ins.with_phone:
        share = round(100 * ins.with_phone / ins.total)
        bits.append(f"{ins.with_phone} tienen teléfono marcable ({share}%)")
    if ins.high_fit:
        bits.append(f"{ins.high_fit} son de alta afinidad con contact center")
    if not bits:
        return ""
    return "; ".join(bits).capitalize() + "."


# --- sugerencias: qué preguntar después (determinista, sin LLM) ----------
def suggest_followups(outcomes: Sequence[TaskOutcome]) -> list[str]:
    """Next questions the user can click, derived from what just happened.

    Deliberately rule-based: every suggestion maps to something this chat can
    actually do (filter by province, require a phone, rank by fit, analyse the
    set, advise), so no chip can promise a capability that does not exist.
    """
    if not outcomes:
        return [
            "¿Cómo se reparten por provincia?",
            "¿Cuáles tienen mayor afinidad con contact center?",
            "¿A cuáles llamo primero y por qué?",
        ]
    o = outcomes[0]
    flt, ins = o.filter, o.insight
    out: list[str] = []
    if o.error is not None:
        return ["Vuelve a intentar esa búsqueda"]
    if o.total == 0:
        if flt.province:
            out.append(f"Búscalas en todo el país, no solo en {flt.province}")
        if flt.city:
            out.append(f"Búscalas fuera de {flt.city}")
        if flt.min_revenue is not None or flt.min_employees is not None:
            out.append("Quita los filtros de tamaño")
        out.append("¿Con qué otras palabras puedo buscar esto?")
        return _dedupe(out)[:3]
    if o.lookup:
        top = o.results[0] if o.results else None
        out.append("¿Por qué encajaría con un contact center?")
        if top is not None and top.province:
            out.append(f"Muéstrame empresas parecidas en {top.province}")
        else:
            out.append("Muéstrame empresas parecidas")
        out.append("¿Qué le propondría a esta empresa?")
        return _dedupe(out)[:3]
    if ins is None:
        out.append("¿Cómo se reparten por provincia?")
    elif ins.by_province and not flt.province and not flt.city:
        name, n = ins.by_province[0]
        out.append(f"De esas, solo las de {name} ({n})")
    if flt.has_phone is not True:
        out.append("Solo las que tengan teléfono")
    if flt.safe_order_by != "genesys_score":
        out.append("Ordénalas por afinidad con contact center")
    out.append("¿A cuáles llamo primero y por qué?")
    return _dedupe(out)[:4]


def _dedupe(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


# --- serialization shared with the conversation thread -------------------
def history_block(history: Sequence[SearchChatMessage], *, rows: int = 0) -> str:
    """Compact rendering of past turns for the planner/synthesis prompts.

    Assistant turns prefer their structured trace (filters + totals from the
    stored payload) over the prose answer: that is exactly what a follow-up
    needs to inherit. ``rows`` > 0 also lists that many companies per task —
    what a consultative answer ("¿a cuál llamo primero?") reasons about, and
    what the planner does NOT need (it would only bloat its prompt).
    """
    if not history:
        return "(conversación nueva, sin turnos previos)"
    lines: list[str] = []
    for msg in history:
        if msg.role == "user":
            lines.append(f"Usuario: {msg.content[:300]}")
            continue
        parts: list[str] = []
        detail: list[str] = []
        for task in ((msg.payload or {}).get("tasks") or [])[:5]:
            if not isinstance(task, dict):
                continue
            flt = task.get("applied_filter") or {}
            compact = {
                k: v for k, v in flt.items() if v not in (None, False, "")
            }
            parts.append(
                f"{task.get('label') or 'búsqueda'}: filtros "
                f"{json.dumps(compact, ensure_ascii=False)} → "
                f"{task.get('total', 0)} coincidencias"
            )
            for c in (task.get("results") or [])[:rows]:
                if not isinstance(c, dict):
                    continue
                detail.append(
                    "  - {name} (RUC {ruc}, {place}) — {rev}, {emp} empleados, "
                    "afinidad {score}, tel {phone}".format(
                        name=c.get("name", "s/d"),
                        ruc=c.get("ruc", "s/d"),
                        place=c.get("city") or c.get("province") or "s/d",
                        rev=format_money(c.get("revenue")),
                        emp=c.get("employees") if c.get("employees") is not None else "s/d",
                        score=c.get("genesys_score", "s/d"),
                        phone=c.get("phone") or "s/d",
                    )
                )
        if parts:
            lines.append("Asistente: " + " | ".join(parts))
            lines.extend(detail)
        else:
            lines.append(f"Asistente: {msg.content[:300]}")
    return "\n".join(lines)


def filter_payload(flt: EcCompanyFilter) -> dict:
    """The applied_filter dict stored in the thread and sent to the UI."""
    return {
        "q": flt.q,
        "province": flt.province,
        "city": flt.city,
        "legal_status": flt.legal_status,
        "exclude_defunct": flt.exclude_defunct,
        "has_phone": flt.has_phone,
        "min_revenue": flt.min_revenue,
        "max_revenue": flt.max_revenue,
        "min_employees": flt.min_employees,
        "max_employees": flt.max_employees,
        "order_by": flt.safe_order_by,
    }


def company_payload(c: EcCompany) -> dict:
    """JSON-safe subset of a company row: what the chat table renders, under
    the same field names as ``EcCompanyOut`` so the stored thread re-renders
    with the exact component the live search uses."""
    fit = score_genesys_fit(
        activity=c.activity, employees=c.employees, revenue=c.revenue
    )
    score = c.genesys_score if c.genesys_score is not None else fit.score
    return {
        "id": c.id,
        "ruc": c.ruc,
        "name": c.name,
        "activity": c.activity,
        "province": c.province,
        "city": c.city,
        "phone": c.phone,
        "legal_status": c.legal_status,
        "legal_rep_name": c.legal_rep_name,
        "legal_rep_title": c.legal_rep_title,
        "legal_rep_is_company": c.legal_rep_is_company,
        "revenue": c.revenue,
        "employees": c.employees,
        "has_financials": c.has_financials,
        "genesys_score": score,
        "genesys_tier": fit.tier,
        "genesys_sector": fit.sector,
        "genesys_reason": fit.reason,
    }


def insight_payload(ins: EcCompanyInsight | None) -> dict | None:
    """JSON-safe aggregates: what the UI renders as the informe card."""
    if ins is None:
        return None
    return {
        "total": ins.total,
        "with_phone": ins.with_phone,
        "with_financials": ins.with_financials,
        "high_fit": ins.high_fit,
        "revenue_total": ins.revenue_total,
        "employees_total": ins.employees_total,
        "with_employees": ins.with_employees,
        "by_province": [{"label": name, "count": n} for name, n in ins.by_province],
        "by_activity": [{"label": name, "count": n} for name, n in ins.by_activity],
    }


def build_payload(search: OrchestratedSearch) -> dict:
    """Structured record of an assistant turn, stored with the message.

    Everything the UI draws lives here (including the insight and the
    suggestion chips), so reopening a thread replays the turn exactly as it
    was answered — without re-running a single query."""
    return {
        "intent": search.intent,
        "mode": search.mode,
        "suggestions": list(search.suggestions),
        "tasks": [
            {
                "label": o.label,
                "lookup": o.lookup,
                "error": o.error,
                "applied_filter": filter_payload(o.filter),
                "total": o.total,
                "insight": insight_payload(o.insight),
                "results": [company_payload(c) for c in o.results],
            }
            for o in search.tasks
        ],
    }
