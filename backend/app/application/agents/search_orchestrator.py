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

INVESTIGAR. The registry alone says who a company is, not how to sell to it.
When the user asks for the ficha de venta of ONE concrete company ("investiga
a X", "¿qué le propondría a X?", "prepárame la llamada con la primera") the
planner emits a task of kind ``investigar``: its worker resolves the company in
the registry (RUC, literal name or a reference to a row already shown; an
ambiguous name comes back as candidates, never as a guess) and runs the
``EcSalesIntel`` use case — promote to account, investigate, brief. That
investigation scrapes the web SEQUENTIALLY for tens of seconds, so it never
runs in the worker pool: at most one per turn, in the calling thread. Its
answer is written by the LLM as a sales advisor grounded only in the ficha
(degrading to a deterministic ficha summary), and the ficha travels in the
turn payload so reopening the thread replays it without investigating again.
When the website could not be confirmed the turn asks for it, and the user's
next message ("es empresa.com.ec") completes the investigation
deterministically — no planner involved.

The interpretation guardrails (verbatim company names, dropped hallucinated
bounds, legal-status three-state…) are NOT re-implemented here: every task
goes through ``interpret_task`` from ``company_chat``, where they live.
"""
from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from .. import progress
from ..errors import NotFoundError, ValidationError
from ..llm_json import extract_json_object
from ..ports.llm import LLMPort, is_simulated_text
from ..ports.tax_registry import TaxRegistryPort
from ..untrusted import with_untrusted_notice, wrap_untrusted
from ..use_cases.company_chat import (
    coverage_note,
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
from ...domain.services.sectors import get_sector, planner_catalogue

if TYPE_CHECKING:  # typing only: the use case is injected, never imported here
    from ..use_cases.ec_sales_intel import SalesIntel

logger = logging.getLogger("prospeccion.search_orchestrator")

# Task kinds as they travel in the payload (tasks[].kind).
KIND_SECTOR = "sector"
KIND_EMPRESA = "empresa"
KIND_ANALISIS = "analisis"
KIND_INVESTIGAR = "investigar"


class SalesIntelPort(Protocol):
    """What the ``investigar`` worker needs: the ficha de venta by RUC
    (implemented by ``use_cases.ec_sales_intel.EcSalesIntel``)."""

    def execute(
        self,
        workspace_id: str,
        ruc: str,
        *,
        domain: str | None = None,
        refresh: bool = False,
    ) -> "SalesIntel": ...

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
Si el usuario pide INVESTIGAR o preparar la venta a UNA empresa concreta, el \
modo es "consultar" y la tarea es de kind "investigar" (ver abajo).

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

1. "sector": busca un TIPO de empresa (actividad o industria).
Si el tipo de empresa es uno de los sectores de este CATÁLOGO, pon su clave en \
"sector" y deja "q" en null (se filtra por el código oficial CIIU, que es exacto):
{sectors}
SOLO si ninguno aplica, deja "sector" en null y usa "q": la actividad económica \
está EN ESPAÑOL (clasificación CIIU de Ecuador), así que "q" va en español, \
nunca en inglés, con 1-2 palabras que aparecerían en el texto oficial (raíces \
singulares cuando puedas), por ejemplo "banano", "transporte de carga", \
"camarón".

2. "empresa": busca UNA empresa concreta por su nombre propio o su RUC (13 \
dígitos). "q" lleva el nombre o el RUC LITERAL, copiado tal cual (NO lo \
traduzcas a palabras de sector, no quites sufijos como "S.A." o "CIA. LTDA.") y \
NO inventes filtros de actividad, ventas o empleados que el usuario no pidió.

3. "analisis": el usuario quiere el PANORAMA de un conjunto (cuántas son, cómo \
se reparten por provincia, cuántas tienen teléfono, qué actividades pesan más) \
más que las filas. Se llena con los mismos campos que "sector"; además calculo \
los agregados de TODAS las coincidencias. Úsalo siempre que el modo sea \
"consultar" y haga falta consultar el registro.

4. "investigar": el usuario quiere la FICHA DE VENTA de UNA empresa concreta: \
qué hace, por qué encajaría con un contact center, a quién llamar, con qué \
abrir ("investiga a X", "¿qué le propondría a X?", "¿por qué encajaría X con \
un contact center?", "prepárame la llamada con X", "investiga la primera", \
"esa empresa"). Investiga la web de la empresa (tarda), así que como MÁXIMO \
una tarea "investigar" por turno y nunca para un sector entero. Campos:
  - "q": el nombre o RUC LITERAL tal cual lo escribió el usuario, o null si se \
refiere a una empresa del historial.
  - "ref": si se refiere a una empresa YA mostrada en el historial, su posición \
en la última lista (1 = la primera; "esa empresa" con una sola mostrada = 1); \
si no, null.
  - "domain": el sitio web SOLO si el usuario lo escribe ("empresa.com.ec"), o null.
  - "refresh": true SOLO si pide actualizar o volver a investigar.

Campos de cada tarea:
{{
  "kind": "sector | empresa | analisis | investigar",
  "label": "3-6 palabras que resuman la tarea (se muestran al usuario)",
  "sector": "clave del catálogo de sectores, o null si ninguno aplica o es kind=empresa",
  "q": "sector fuera del catálogo: palabra(s) clave EN ESPAÑOL. empresa: nombre o RUC tal cual. null si no aplica",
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
- Sin historial, "call centers grandes en Guayas" → {{"mode":"buscar","intent":"Call centers grandes en Guayas","title":"Call centers en Guayas","tasks":[{{"kind":"sector","label":"Call centers en Guayas","sector":"call_center","province":"Guayas"}}]}}
- Historial: [Usuario: call centers en Pichincha | Asistente: 74 coincidencias]; mensaje "solo las de más de 100 empleados" → {{"mode":"buscar","intent":"Call centers de Pichincha con más de 100 empleados","title":"Call centers en Pichincha","tasks":[{{"kind":"sector","label":"Call centers Pichincha >100 empleados","sector":"call_center","province":"Pichincha","min_employees":100}}]}}
- "compara TRANSFERUNION S.A. con los call centers de Guayas" → {{"mode":"consultar","intent":"Comparar TRANSFERUNION S.A. con los call centers de Guayas","title":"TRANSFERUNION vs call centers","tasks":[{{"kind":"empresa","label":"Ficha de TRANSFERUNION S.A.","q":"TRANSFERUNION S.A.","legal_status":null}},{{"kind":"sector","label":"Call centers en Guayas","sector":"call_center","province":"Guayas"}}]}}
- "¿en qué provincia se concentran los call centers?" → {{"mode":"consultar","intent":"Distribución de los call centers por provincia","title":"Call centers por provincia","tasks":[{{"kind":"analisis","label":"Call centers del país","sector":"call_center"}}]}}
- Historial con 20 empresas ya mostradas; mensaje "¿a cuál llamo primero?" → {{"mode":"consultar","intent":"Priorizar a quién contactar de la lista mostrada","title":"A quién llamar primero","tasks":[]}}
- "¿qué le propondría a TRANSFERUNION S.A.?" → {{"mode":"consultar","intent":"Ficha de venta de TRANSFERUNION S.A.","title":"Ficha de TRANSFERUNION","tasks":[{{"kind":"investigar","label":"Ficha de venta de TRANSFERUNION S.A.","q":"TRANSFERUNION S.A.","ref":null}}]}}
- Historial con call centers ya mostrados; mensaje "investiga la segunda" → {{"mode":"consultar","intent":"Investigar la segunda empresa mostrada","title":"Ficha de venta","tasks":[{{"kind":"investigar","label":"Ficha de venta de la segunda empresa","q":null,"ref":2}}]}}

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

# Sales-advisor answer of an "investigar" turn. Grounded ONLY in the ficha:
# the registry row and the investigation are all the model may cite.
_SALES_SYSTEM = (
    "Eres un asesor comercial de Seteinfo, partner de Genesys Cloud (contact "
    "center omnicanal en la nube) en Ecuador. Respondes en español, concreto y "
    "accionable, usando SOLO la ficha de venta que te entregan: nunca inventas "
    "datos, nombres, cargos ni cifras."
)

_SALES_PROMPT = """Prepara al vendedor para abordar a esta empresa a partir de su ficha de venta.

## Historial de la conversación
{history}

## Pedido del usuario
{message}

## Ficha de venta (única fuente de verdad)
{ficha}

## Instrucciones
- Responde a lo que pidió el usuario y cubre, en este orden: qué hace la \
empresa; por qué encajaría (o no) con un contact center Genesys Cloud, citando \
los hallazgos o señales concretos de la ficha; a quién llamar (nombre y cargo, \
SOLO si aparecen en la ficha); y con qué abrir la conversación (una pregunta de \
discovery o el dolor probable).
- Si la ficha no tiene evidencia web o lista vacíos de información, dilo en una \
frase y no los rellenes con suposiciones.
- Máximo 8 frases. Sin markdown ni viñetas: texto corrido."""


@dataclass(frozen=True)
class PlannedTask:
    """One unit of work the planner delegated to a worker."""

    label: str
    filter: EcCompanyFilter
    lookup: bool
    # kind="analisis": the worker also computes the aggregate insight.
    analyze: bool = False
    # sector | empresa | analisis | investigar (travels as tasks[].kind).
    kind: str = KIND_SECTOR
    # --- kind="investigar" only ---
    # Exact RUC when already known (typed, or taken from the history); else
    # the worker resolves ``filter.q`` (the literal name) in the registry.
    target_ruc: str | None = None
    domain: str | None = None  # website the user supplied
    refresh: bool = False  # re-investigate even if a fresh ficha is stored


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
    kind: str = KIND_SECTOR
    # kind="investigar": the ficha de venta ("ok" or "needs_domain"), None
    # when the company could not be resolved or investigated.
    sales_intel: "SalesIntel | None" = None
    # kind="investigar": how the resolution ended — ok | ambiguous |
    # not_found | unavailable | failed. Drives the deterministic text and the
    # chips; not part of the payload (the answer already says it).
    resolution: str = ""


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
        sales_intel: SalesIntelPort | None = None,
        tax_registry: TaxRegistryPort | None = None,
    ) -> None:
        self._llm = llm
        self._repo = repo
        self._max = max_results
        self._max_tasks = max_tasks
        self._max_workers = max_workers
        # Optional: without it an "investigar" task still resolves the company
        # in the registry and says it cannot investigate from here.
        self._sales_intel = sales_intel
        # Optional: where a company asked for BY NAME is looked up when the
        # SuperCías catalogue does not list it (banks, co-ops, insurers…).
        self._tax_registry = tax_registry

    # --- entry point ----------------------------------------------------
    def run(
        self,
        message: str,
        history: Sequence[SearchChatMessage] = (),
        *,
        workspace_id: str | None = None,
        user_id: str | None = None,
    ) -> OrchestratedSearch:
        """Plan, execute and answer one turn.

        ``workspace_id``/``user_id`` are keyword-only and optional so every
        existing ``run(message, history)`` caller keeps working; they are only
        needed by the ``investigar`` worker (the investigated company becomes
        an account of that workspace). ``user_id`` is accepted for symmetry
        with the conversation use case and future auditing."""
        message = (message or "").strip()
        history = list(history or ())
        progress.step("Recibe la consulta y decide qué agentes la atienden")
        # Deterministic: the user answering a "needs_domain" turn with the
        # website ("es empresa.com.ec") resumes that investigation. Runs
        # before anything else because the planner has no reason to know a
        # bare domain means "continue the previous ficha".
        resumed = self._domain_reply(message, history)
        if resumed is not None:
            return self._investigation_turn(
                resumed, message, history, workspace_id=workspace_id
            )
        # Deterministic shortcut: a bare 13-digit RUC needs no planning at
        # all — one lookup task, no LLM anywhere (offline mode included).
        ruc = extract_lone_ruc(message)
        if ruc is not None:
            task = PlannedTask(
                label=f"Empresa con RUC {ruc}",
                filter=EcCompanyFilter(q=ruc, limit=self._max),
                lookup=True,
                kind=KIND_EMPRESA,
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
        # Deterministic: the investigation commands this chat itself offers
        # as chips ("Investiga a X para venta", "Prepárame la llamada con X",
        # "Actualiza la investigación de X") and any investigate verb next to
        # a RUC. Exact by construction, so they work offline too.
        direct = self._direct_investigation(message, history, strict=True)
        if direct is not None:
            return self._investigation_turn(
                direct, message, history, workspace_id=workspace_id
            )

        progress.step(
            "Divide la consulta en tareas para los agentes",
            agent="planificador",
            detail=[f"Consulta: «{message}»", f"Turnos previos considerados: {len(history)}"],
        )
        plan = self._plan(message, history)
        tasks, intent, title, planned, mode = self._tasks_from_plan(
            plan, message, history
        )
        progress.done(
            "planificador",
            f"{len(tasks)} tarea(s) planificada(s)" if tasks else "Se responde con lo ya conversado",
            detail=[f"Tarea ({t.kind}): {t.label}" for t in tasks],
        )
        if not planned:
            # Offline: the verbatim fallback cannot tell "investiga a X" from a
            # search, so recognise the usual phrasings before giving up.
            loose = self._direct_investigation(message, history, strict=False)
            if loose is not None:
                return self._investigation_turn(
                    loose, message, history, workspace_id=workspace_id
                )
        outcomes = self._execute(tasks, workspace_id=workspace_id)
        progress.step("Redacta la respuesta con lo que trajeron los agentes", agent="redactor")
        answer = self._synthesize(
            message, history, outcomes, planned=planned, mode=mode
        )
        progress.done("redactor", "Respuesta lista")
        investigated = _investigation(outcomes)
        if investigated is not None:
            # The text IS the answer of an investigation turn.
            mode = "consultar"
            title = title or _investigation_title(investigated)
        return OrchestratedSearch(
            answer=answer,
            intent=intent,
            title=title,
            tasks=outcomes,
            mode=mode,
            suggestions=suggest_followups(outcomes),
        )

    def _investigation_turn(
        self,
        task: PlannedTask,
        message: str,
        history: Sequence[SearchChatMessage],
        *,
        workspace_id: str | None,
    ) -> OrchestratedSearch:
        """A turn made of ONE deterministic investigar task (no planner)."""
        outcomes = self._execute([task], workspace_id=workspace_id)
        o = outcomes[0]
        return OrchestratedSearch(
            answer=self._synthesize(message, history, outcomes, planned=True, mode="consultar"),
            intent=f"Ficha de venta de {_investigation_name(o) or task.label}",
            title=_investigation_title(o),
            tasks=outcomes,
            mode="consultar",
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
                    sectors=planner_catalogue(),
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
        self,
        plan: dict | None,
        message: str,
        history: Sequence[SearchChatMessage] = (),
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
            investigating = False
            for item in raw_tasks[: self._max_tasks]:
                if not isinstance(item, dict):
                    continue
                kind = str(item.get("kind") or "").strip().lower()
                if kind == KIND_INVESTIGAR:
                    inv = (
                        None
                        if investigating
                        else self._investigar_task(item, history)
                    )
                    if inv is not None:
                        # The investigation scrapes sequentially for tens of
                        # seconds: one per turn, never a batch.
                        investigating = True
                        mode = "consultar"
                        tasks.append(inv)
                        continue
                    # A second investigation (or one we cannot pin to a
                    # company) degrades to a plain lookup of that name.
                    item = {**item, "kind": KIND_EMPRESA, "legal_status": None}
                    kind = KIND_EMPRESA
                    if not str(item.get("q") or "").strip():
                        continue
                flt, lookup = interpret_task(item, message, max_results=self._max)
                label = str(item.get("label") or "").strip()[:80]
                # Aggregates are what a "consultar" turn answers with, so
                # compute them for any task of a consult turn — not only when
                # the planner remembered to say "analisis".
                analyze = kind == KIND_ANALISIS or (mode == "consultar" and not lookup)
                tasks.append(
                    PlannedTask(
                        label=label or (flt.q or "búsqueda"),
                        filter=flt,
                        lookup=lookup,
                        analyze=analyze,
                        kind=(
                            KIND_EMPRESA
                            if lookup
                            else KIND_ANALISIS
                            if analyze
                            else KIND_SECTOR
                        ),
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
    def _execute(
        self, tasks: Sequence[PlannedTask], *, workspace_id: str | None = None
    ) -> list[TaskOutcome]:
        if not tasks:
            # "Consultar" turn answered from the history: nothing to query.
            # (Also keeps ThreadPoolExecutor from being built with 0 workers.)
            return []
        out: list[TaskOutcome | None] = [None] * len(tasks)
        searches = [(i, t) for i, t in enumerate(tasks) if t.kind != KIND_INVESTIGAR]
        if len(searches) == 1:
            i, t = searches[0]
            out[i] = self._run_task(t)
        elif searches:
            workers = min(self._max_workers, len(searches))
            with ThreadPoolExecutor(
                max_workers=workers, thread_name_prefix="search-worker"
            ) as pool:
                for (i, _), res in zip(
                    searches, pool.map(progress.bound(self._run_task), [t for _, t in searches])
                ):
                    out[i] = res
        # Investigations run AFTER the pool and in THIS thread, one at a time:
        # they drive the web-scraping ladder, which must stay single-threaded.
        for i, t in enumerate(tasks):
            if t.kind == KIND_INVESTIGAR:
                out[i] = self._run_investigation(t, workspace_id)
        # Plan order preserved, so tasks[0] stays primary.
        return [o for o in out if o is not None]

    def _run_task(self, task: PlannedTask) -> TaskOutcome:
        started = time.perf_counter()
        progress.step(
            f"Consulta el catálogo de empresas — {task.label}",
            agent="catalogo",
            detail=_filter_detail(task.filter),
        )
        try:
            results = self._repo.list(task.filter)
            total = self._repo.count(task.filter)
            if task.lookup:
                results, total = self._with_tax_registry(task.filter, results, total)
        except Exception as exc:
            logger.warning("search worker '%s' failed: %s", task.label, exc)
            return TaskOutcome(
                label=task.label,
                filter=task.filter,
                lookup=task.lookup,
                error=str(exc),
                kind=task.kind,
            )
        insight = self._insight(task) if task.analyze else None
        progress.done(
            "catalogo",
            f"{total} coincidencia(s) — {task.label}",
            detail=[f"{c.name} (RUC {c.ruc})" for c in results[:5]],
        )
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
            kind=task.kind,
        )

    # --- 2b. the "investigar" worker ----------------------------------------
    def _investigar_task(
        self, item: dict, history: Sequence[SearchChatMessage]
    ) -> PlannedTask | None:
        """Planner item → investigar task, or None when it names no company.

        Resolution inputs, most exact first: a RUC (in "ruc" or inside "q"),
        a reference to a row of the history ("ref"), the literal name."""
        q = str(item.get("q") or "").strip()[:200]
        ruc = _find_ruc(str(item.get("ruc") or "")) or _find_ruc(q)
        if ruc is None and (item.get("ref") is not None or not q):
            ruc = _history_ref(history, item.get("ref"))
        if ruc is None and not q:
            return None
        domain = str(item.get("domain") or "").strip() or None
        refresh = item.get("refresh") is True or str(item.get("refresh")).lower() == "true"
        label = str(item.get("label") or "").strip()[:80]
        return self._make_investigation(
            ruc=ruc, q=q, domain=domain, refresh=refresh, label=label
        )

    def _make_investigation(
        self,
        *,
        ruc: str | None,
        q: str = "",
        domain: str | None = None,
        refresh: bool = False,
        label: str = "",
    ) -> PlannedTask:
        target = ruc or q
        # The resolution filter is a plain lookup through interpret_task, so
        # it carries exactly the lookup guardrails (verbatim q, no status /
        # size / phone filters that could hide the company).
        flt, _ = interpret_task(
            {"kind": KIND_EMPRESA, "q": target, "legal_status": None},
            target,
            max_results=self._max,
        )
        return PlannedTask(
            label=label or f"Ficha de venta de {target}",
            filter=flt,
            lookup=True,
            kind=KIND_INVESTIGAR,
            target_ruc=ruc,
            domain=domain,
            refresh=refresh,
        )

    def _run_investigation(
        self, task: PlannedTask, workspace_id: str | None
    ) -> TaskOutcome:
        started = time.perf_counter()
        base = dict(
            label=task.label, filter=task.filter, lookup=True, kind=KIND_INVESTIGAR
        )
        progress.step(
            f"Identifica la empresa en el catálogo — {task.label}",
            agent="catalogo",
            detail=_filter_detail(task.filter)
            + ([f"RUC indicado: {task.target_ruc}"] if task.target_ruc else []),
        )
        try:
            company, results, total = self._resolve(task)
        except Exception as exc:
            logger.warning("investigation resolve '%s' failed: %s", task.label, exc)
            return TaskOutcome(**base, error=str(exc), resolution="failed")
        if company is None:
            progress.done(
                "catalogo",
                "Varias empresas coinciden: hay que elegir una"
                if total > 1
                else "Ninguna empresa coincide",
                detail=[f"{c.name} (RUC {c.ruc})" for c in results[:5]],
            )
            return TaskOutcome(
                **base,
                results=results,
                total=total,
                resolution="ambiguous" if total > 1 else "not_found",
            )
        found = dict(base, results=[company], total=1)
        progress.done("catalogo", f"Empresa identificada: {company.name} (RUC {company.ruc})")
        if self._sales_intel is None or not workspace_id:
            return TaskOutcome(**found, resolution="unavailable")
        try:
            intel = self._sales_intel.execute(
                workspace_id, company.ruc, domain=task.domain, refresh=task.refresh
            )
        except ValidationError as exc:
            # Typically a website that is not one ("hola"): ask again.
            return TaskOutcome(**found, error=str(exc), resolution="failed")
        except NotFoundError as exc:
            return TaskOutcome(**found, error=str(exc), resolution="failed")
        except Exception as exc:  # scraping/provider failure: never the turn
            logger.warning("investigation of %s failed: %s", company.ruc, exc)
            return TaskOutcome(**found, error=str(exc), resolution="failed")
        logger.info(
            "investigation worker %s (%s): %s in %.0f ms",
            company.ruc,
            company.name,
            intel.status,
            (time.perf_counter() - started) * 1000,
        )
        return TaskOutcome(**found, sales_intel=intel, resolution="ok")

    def _resolve(
        self, task: PlannedTask
    ) -> tuple[EcCompany | None, list[EcCompany], int]:
        """(company, candidates, total). The company is only picked when the
        match is unambiguous: an exact RUC, a single hit, or one hit whose
        name equals the query once legal suffixes and punctuation are
        ignored. Anything else returns the candidates — investigating the
        wrong namesake would be confidently wrong for a whole call."""
        if task.target_ruc:
            company = self._by_ruc(task.target_ruc)
            return (company, [company] if company else [], 1 if company else 0)
        results = self._repo.list(task.filter)
        total = self._repo.count(task.filter)
        results, total = self._with_tax_registry(task.filter, results, total)
        if not results:
            return None, [], total
        wanted = _norm_name(task.filter.q)
        exact = [c for c in results if _norm_name(c.name) == wanted]
        if len(exact) == 1:
            return exact[0], results, total
        if total == 1 and len(results) == 1:
            return results[0], results, total
        return None, results, total

    def _with_tax_registry(
        self, flt: EcCompanyFilter, results: list[EcCompany], total: int
    ) -> tuple[list[EcCompany], int]:
        """``results`` led by the tax registry's answer when none of them IS
        the company asked for. The catalogue matches loosely (activity text,
        any word), so "Banco Pichincha" returns a money-transfer firm that
        merely mentions it — a wrong company stated as found."""
        wanted = set(_norm_name(flt.q).split())
        if not wanted or any(c.ruc == flt.q for c in results):
            return results, total
        named = [c for c in results if wanted <= set(_norm_name(c.name).split())]
        if named:
            # Same reason, other half: the one that IS it goes first.
            return named + [c for c in results if c not in named], total
        found = self._outside_catalogue(flt)
        if not found:
            return results, total
        rest = [c for c in results if c.ruc != found[0].ruc]
        return found + rest, total + len(found) + len(rest) - len(results)

    def _outside_catalogue(self, flt: EcCompanyFilter) -> list[EcCompany]:
        """The company the tax registry knows under ``flt.q`` when the
        catalogue has no such row — saved into the catalogue, so its ficha and
        every later search find it like any other company."""
        if self._tax_registry is None or not (flt.q or "").strip():
            return []
        progress.step(
            f"«{flt.q}» no está en el catálogo: busca su RUC en la web y lo "
            "verifica en el SRI",
            agent="sri",
        )
        company = self._tax_registry.find(flt.q)
        if company is None:
            progress.done("sri", "El SRI no confirmó ninguna empresa con ese nombre")
            return []
        progress.done(
            "sri",
            f"Confirmada: {company.name} (RUC {company.ruc})",
            detail=[
                f"Estado: {company.legal_status or 's/d'}",
                f"Actividad: {company.activity or 's/d'}",
                f"Representante legal: {company.legal_rep_name or 's/d'}",
            ],
        )
        known = self._by_ruc(company.ruc)
        if known is not None:  # listed, just not under the words that were typed
            return [known]
        try:
            self._repo.add_many([company])
        except Exception as exc:  # still answer the turn with what was found
            logger.warning("could not save %s into the catalogue: %s", company.ruc, exc)
        logger.info("tax registry resolved %r -> %s (%s)", flt.q, company.ruc, company.name)
        return [company]

    def _by_ruc(self, ruc: str) -> EcCompany | None:
        getter = getattr(self._repo, "get_by_ruc", None)
        if getter is not None:
            return getter(ruc)
        # Minimal repos (tests) only list: an exact-RUC lookup through q.
        rows = self._repo.list(EcCompanyFilter(q=ruc, limit=self._max))
        return next((c for c in rows if c.ruc == ruc), None)

    # --- deterministic investigation intents --------------------------------
    def _domain_reply(
        self, message: str, history: Sequence[SearchChatMessage]
    ) -> PlannedTask | None:
        """The previous turn asked for the website; this message gives it."""
        pending = _pending_domain(history)
        if pending is None or not message:
            return None
        ruc, suggested, name = pending
        domain = _find_domain(message)
        if (
            domain is None
            and suggested
            and _AFFIRM_RE.search(message)
            and not re.search(r"(?i)\bno\b", message)
        ):
            domain = suggested  # "sí, ese" → the suggestion we offered
        if domain is None or len(message.split()) > 12:
            return None
        return self._make_investigation(
            ruc=ruc,
            domain=domain,
            label=f"Ficha de venta de {name or ruc}",
        )

    def _direct_investigation(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        *,
        strict: bool,
    ) -> PlannedTask | None:
        """Investigation commands recognised without the planner.

        ``strict`` (before the LLM): only the exact chip phrasings and an
        investigate verb next to a RUC — unambiguous, cannot hijack a normal
        search. Loose (offline fallback only): also the usual natural
        phrasings ("investiga a X", "¿qué le propondría a X?")."""
        if not message:
            return None
        ruc = _find_ruc(message)
        if ruc is not None and _INVESTIGATE_VERB_RE.search(message):
            refresh = bool(_REFRESH_RE.search(message))
            return self._make_investigation(ruc=ruc, refresh=refresh)
        patterns = _STRICT_COMMANDS if strict else _STRICT_COMMANDS + _LOOSE_COMMANDS
        for pattern, refresh in patterns:
            m = pattern.match(message)
            if not m:
                continue
            target = _clean_target(m.group("t"))
            if not target:
                return None
            if _REF_RE.match(target):
                ruc = _history_ref(history, _ref_index(target))
                if ruc is None:
                    return None  # a reference we cannot pin: let the planner try
                return self._make_investigation(ruc=ruc, refresh=refresh)
            return self._make_investigation(ruc=None, q=target, refresh=refresh)
        return None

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
        investigated = _investigation(outcomes)
        if investigated is not None:
            return self._investigation_answer(message, history, outcomes, investigated)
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
        if is_simulated_text(answer):
            return deterministic  # placeholder of the offline LLM: never shown
        return answer[:1500] if answer else deterministic

    def _investigation_answer(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        outcomes: list[TaskOutcome],
        o: TaskOutcome,
    ) -> str:
        """The text of an investigar turn: the LLM writes it as a sales
        advisor ONLY when there is a ficha to ground it; every other ending
        (needs_domain, ambiguous, not found, failure) is deterministic."""
        others = [x for x in outcomes if x is not o]
        tail = ("\n" + self._deterministic_answer(others)) if others else ""
        intel = o.sales_intel
        fallback = investigation_text(o)
        if intel is None or not intel.ok:
            return fallback + tail
        try:
            raw = self._llm.complete(
                _SALES_PROMPT.format(
                    history=history_block(history),
                    message=message,
                    # The ficha carries scraped web text: fence it.
                    ficha=wrap_untrusted(
                        ficha_block(intel, o.results[0] if o.results else None)
                    ),
                ),
                system=with_untrusted_notice(_SALES_SYSTEM),
                temperature=0.3,
                max_tokens=600,
            )
        except Exception as exc:
            logger.warning("sales advisor LLM failed: %s", exc)
            return fallback + tail
        answer = (raw or "").strip()
        if is_simulated_text(answer):
            answer = ""  # placeholder of the offline LLM: show the real text
        return (answer[:2000] if answer else fallback) + tail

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
            if o.kind == KIND_INVESTIGAR:
                parts.append(investigation_text(o))
                continue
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
            note = coverage_note(o.filter)
            if note:
                lines.append(f"Limitación del catálogo (dísela al usuario): {note}")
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


# --- investigar: deterministic intents, resolution and texts -------------
_RUC_ANY_RE = re.compile(r"(?<!\d)(\d{13})(?!\d)")
# A website as people type it: "empresa.com.ec", "www.x.ec", "https://x.com/".
# The look-behind keeps the domain of an e-mail address from matching.
_DOMAIN_RE = re.compile(
    r"(?i)(?<![@\w.-])(?:https?://)?(?:www\.)?"
    r"((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24})(?![\w@-])(?:/\S*)?"
)
_AFFIRM_RE = re.compile(
    r"(?i)^\s*(s[ií]|correcto|exacto|confirmo|ese|esa|ese mismo|esa misma|"
    r"usa(?:lo|la)?\s+es[ea]|es\s+es[ea])\b"
)
_INVESTIGATE_VERB_RE = re.compile(
    r"(?i)\b(investig\w*|ficha de venta|prep[aá]rame la llamada|propondr\w*|"
    r"actualiza la investigaci[oó]n)"
)
_REFRESH_RE = re.compile(r"(?i)\b(actualiza\w*|refresca\w*|de nuevo|otra vez|vuelve a)\b")
# Trailing "?"/"!" only: a final period may belong to the name ("S.A.") and
# is handled by _clean_target.
_END = r"\s*[!?¿¡]*\s*$"
# Exact phrasings of the chips suggest_followups emits (pattern, refresh).
_STRICT_COMMANDS: list[tuple[re.Pattern, bool]] = [
    (
        re.compile(
            r"(?i)^\s*investiga(?:r|me)?\s+(?:a\s+)?(?P<t>.+?)\s+para\s+(?:la\s+)?venta" + _END
        ),
        False,
    ),
    (
        re.compile(
            r"(?i)^\s*prep[aá]rame\s+(?:la\s+)?llamada\s+(?:con|a|para)\s+(?P<t>.+?)" + _END
        ),
        False,
    ),
    (
        re.compile(r"(?i)^\s*actualiza\s+la\s+investigaci[oó]n\s+de\s+(?P<t>.+?)" + _END),
        True,
    ),
]
# Natural phrasings, only used when the planner is unavailable (offline).
_LOOSE_COMMANDS: list[tuple[re.Pattern, bool]] = [
    (re.compile(r"(?i)^\s*(?:investiga(?:r|me)?|invest[ií]game)\s+(?:a\s+)?(?P<t>.+?)" + _END), False),
    (re.compile(r"(?i)^\s*ficha\s+de\s+venta\s+(?:de|para)\s+(?P<t>.+?)" + _END), False),
    (
        re.compile(
            r"(?i)^\s*[¿]?\s*qu[eé]\s+le\s+(?:propondr[ií]a(?:s)?|propongo|ofrecer[ií]a|ofrezco)"
            r"\s+a\s+(?P<t>.+?)" + _END
        ),
        False,
    ),
    (
        re.compile(
            r"(?i)^\s*[¿]?\s*por\s+qu[eé]\s+encajar[ií]a\s+(?P<t>.+?)\s+con\s+(?:un\s+)?contact\s+center"
            + _END
        ),
        False,
    ),
]
_ORDINALS = {
    "primera": 1, "primero": 1, "primer": 1,
    "segunda": 2, "segundo": 2,
    "tercera": 3, "tercero": 3, "tercer": 3,
    "cuarta": 4, "cuarto": 4,
    "quinta": 5, "quinto": 5,
}
# A reference to a row already shown: "la primera", "la 2", "esa empresa".
_REF_RE = re.compile(
    r"(?i)^(?:a\s+)?(?:(?:la|el)\s+(?:empresa\s+)?(?:n[uú]mero\s+)?"
    r"(?:primera|primero|primer|segunda|segundo|tercera|tercero|tercer|cuarta|cuarto|"
    r"quinta|quinto|\d{1,2})(?:\s+empresa)?"
    r"|(?:esa|esta|ésa|ésta|ese|este)(?:\s+(?:empresa|compañ[ií]a|cuenta))?)$"
)
_LEGAL_SUFFIX_RE = re.compile(
    r"\b(s\s*a|c\s*a|s\s*a\s*s|cia|ltda|cia\s+ltda|compania|limitada|sociedad anonima|"
    r"e\s*p|ep|s\s*c\s*c|en\s+liquidacion)\b"
)


def _find_ruc(text: str) -> str | None:
    m = _RUC_ANY_RE.search(text or "")
    return m.group(1) if m else None


def _find_domain(text: str) -> str | None:
    for m in _DOMAIN_RE.finditer(text or ""):
        host = m.group(1).lower().strip(".")
        # "S.A." / "C.A." never match (TLD needs 2+ letters), but numbers do
        # not either; anything left that looks like a host is the website.
        if "." in host:
            return host
    return None


def _fold(text: str | None) -> str:
    norm = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _norm_name(name: str | None) -> str:
    """Comparable company name: accents, punctuation and legal suffixes
    ("S.A.", "CIA. LTDA.") ignored — "Transferunion" == "TRANSFERUNION S.A."."""
    text = re.sub(r"[^\w\s]", " ", _fold(name))
    text = _LEGAL_SUFFIX_RE.sub(" ", text)
    return " ".join(text.split())


def _clean_target(raw: str | None) -> str:
    text = (raw or "").strip().strip("«»\"'“”").strip()
    text = re.sub(r"[\s!?¿¡]+$", "", text)
    # Drop a sentence-ending period, but not the one of a legal suffix the
    # registry name needs verbatim ("ACME S.A.", "CIA. LTDA.").
    if text.endswith(".") and not re.search(r"(?i)(\b\w\.|ltda\.|cia\.)$", text):
        text = text[:-1].rstrip()
    return text[:200]


def _ref_index(target: str) -> int:
    low = _fold(target)
    m = re.search(r"\d{1,2}", low)
    if m:
        return int(m.group(0))
    for word, n in _ORDINALS.items():
        if re.search(rf"\b{word}\b", low):
            return n
    return 1  # "esa empresa": the one in focus


def _assistant_payloads(history: Sequence[SearchChatMessage]):
    for msg in reversed(list(history or ())):
        if msg.role == "assistant" and isinstance(msg.payload, dict):
            yield msg.payload


def _history_ref(history: Sequence[SearchChatMessage], ref) -> str | None:
    """RUC of the company a reference points at, from the LAST assistant
    turn: position ``ref`` (1-based) of its first task with rows, or —
    for ``ref`` 1/None — the company that turn investigated."""
    try:
        index = int(ref) if ref is not None else 1
    except (TypeError, ValueError):
        index = 1
    for payload in _assistant_payloads(history):
        tasks = [t for t in (payload.get("tasks") or []) if isinstance(t, dict)]
        if index == 1:
            for t in tasks:
                intel = t.get("sales_intel")
                if t.get("kind") == KIND_INVESTIGAR and isinstance(intel, dict) and intel.get("ruc"):
                    return str(intel["ruc"])
        for t in tasks:
            rows = [r for r in (t.get("results") or []) if isinstance(r, dict)]
            if rows:
                if 1 <= index <= len(rows):
                    return _find_ruc(str(rows[index - 1].get("ruc") or ""))
                return None
        return None  # only the LAST assistant turn is "what is on screen"
    return None


def _pending_domain(history: Sequence[SearchChatMessage]) -> tuple[str, str | None, str | None] | None:
    """(ruc, suggested_domain, name) when the LAST assistant turn stopped
    at needs_domain — the only state in which a bare website is an answer."""
    for payload in _assistant_payloads(history):
        for t in payload.get("tasks") or []:
            if not isinstance(t, dict) or t.get("kind") != KIND_INVESTIGAR:
                continue
            intel = t.get("sales_intel")
            if isinstance(intel, dict) and intel.get("status") == "needs_domain":
                ruc = _find_ruc(str(intel.get("ruc") or ""))
                if ruc:
                    rows = [r for r in (t.get("results") or []) if isinstance(r, dict)]
                    name = (rows[0].get("name") if rows else None) or intel.get("commercial_name")
                    return ruc, intel.get("suggested_domain") or None, name
        return None
    return None


def _investigation(outcomes: Sequence[TaskOutcome]) -> TaskOutcome | None:
    return next((o for o in outcomes if o.kind == KIND_INVESTIGAR), None)


def _investigation_name(o: TaskOutcome) -> str | None:
    if o.sales_intel is not None and o.sales_intel.ok and o.sales_intel.name:
        return o.sales_intel.name
    if o.results and o.total == 1:
        return o.results[0].name
    return None


def _investigation_title(o: TaskOutcome) -> str:
    name = _investigation_name(o)
    return (f"Ficha de venta: {name}" if name else "Ficha de venta")[:120]


def _clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _contact_label(c: dict) -> str:
    title = c.get("title")
    return f"{c.get('name')} ({title})" if title else str(c.get("name"))


def investigation_text(o: TaskOutcome) -> str:
    """Deterministic (LLM-free) text of an investigar outcome: the whole
    answer when there is no ficha, the fallback when the advisor LLM fails."""
    company = o.results[0] if o.results else None
    intel = o.sales_intel
    if o.resolution == "not_found":
        q = o.filter.q or "esa empresa"
        return (
            f"No encontré “{q}” en el registro de Ecuador, así que no pude "
            "investigarla. Verifica el nombre (la razón social legal puede "
            "diferir del nombre comercial) o dame su RUC de 13 dígitos."
        )
    if o.resolution == "ambiguous":
        names = ", ".join(c.name for c in o.results[:3])
        return (
            f"Encontré {o.total} empresas que coinciden con “{o.filter.q}” "
            f"({names}…). Dime cuál quieres investigar —por su RUC o su nombre "
            "exacto— y preparo su ficha de venta."
        )
    label = (
        f"{company.name} (RUC {company.ruc})" if company is not None else "la empresa"
    )
    if o.resolution == "unavailable":
        return (
            f"Encontré {label} en el registro, pero no puedo investigarla desde "
            "aquí. Ábrela en Buscar empresas para prepararla como cuenta."
        )
    if intel is None:
        return (
            f"Encontré {label}, pero la investigación falló"
            + (f" ({_clip(o.error, 160)})" if o.error else "")
            + ". Vuelve a intentarlo en unos minutos."
        )
    if not intel.ok:  # needs_domain
        name = company.name if company is not None else intel.ruc
        msg = (
            f"No pude confirmar el sitio web oficial de {name}, así que todavía "
            "no la investigué (evito armar la ficha con datos de otra empresa "
            "homónima)."
        )
        if intel.commercial_name and _norm_name(intel.commercial_name) != _norm_name(name):
            msg += f" Parece operar como “{intel.commercial_name}”."
        if intel.suggested_domain:
            msg += (
                f" ¿Es {intel.suggested_domain}? Respóndeme «sí» o escríbeme su "
                "sitio (p. ej. empresa.com.ec) y completo la investigación."
            )
        else:
            msg += " Escríbeme su sitio web (p. ej. empresa.com.ec) y completo la investigación."
        return msg
    # ok: a compact ficha in prose.
    name = intel.name or (company.name if company is not None else intel.ruc)
    parts: list[str] = []
    if intel.summary:
        parts.append(f"{name}: {_clip(intel.summary, 300)}")
    else:
        parts.append(f"Investigué a {name}" + (f" ({intel.domain})." if intel.domain else "."))
    fit = []
    if intel.fit_score is not None:
        fit.append(f"Encaje con contact center: {intel.fit_score}/100")
    if intel.account_band:
        fit.append(f"cuenta banda {intel.account_band}")
    if fit:
        sentence = ", ".join(fit)
        if intel.fit_reason:
            sentence += f" — {_clip(intel.fit_reason, 220)}"
        parts.append(sentence + ".")
    if intel.buy_signals:
        sig = "; ".join(_clip(s["description"], 120) for s in intel.buy_signals[:2])
        parts.append(f"Señales de compra: {sig}.")
    if intel.contacts:
        who = ", ".join(_contact_label(c) for c in intel.contacts[:2])
        parts.append(f"A quién llamar: {who}.")
    else:
        parts.append("Aún no hay contactos identificados en la cuenta.")
    if intel.discovery_questions:
        parts.append(f"Para abrir: «{_clip(intel.discovery_questions[0], 200)}»")
    elif intel.pain_hypothesis:
        parts.append(f"Dolor probable: {_clip(intel.pain_hypothesis, 220)}.")
    if not intel.web_evidence and not intel.evidence:
        parts.append(
            "Ojo: la investigación no encontró evidencia web; valida estos "
            "supuestos en la llamada."
        )
    return _clip(" ".join(parts), 1500)


def ficha_block(intel: "SalesIntel", company: EcCompany | None) -> str:
    """The ficha as prompt text — everything the sales advisor may cite."""
    lines = [
        f"Empresa: {intel.name or (company.name if company else intel.ruc)}"
        f" (RUC {intel.ruc}, sitio {intel.domain or 's/d'})."
    ]
    if company is not None:
        reg = [f"actividad {company.activity or 's/d'}"]
        if company.province:
            reg.append(f"provincia {company.province}")
        if company.revenue is not None:
            reg.append(f"ventas {format_money(company.revenue)}")
        if company.employees is not None:
            reg.append(f"{company.employees} empleados")
        lines.append("Registro SuperCías: " + ", ".join(reg) + ".")
    if intel.account_band:
        lines.append(f"Banda de cuenta: {intel.account_band}.")
    if intel.summary:
        lines.append(f"Qué hace: {_clip(intel.summary, 700)}")
    if intel.fit_score is not None or intel.fit_reason:
        lines.append(
            f"Encaje con contact center: {intel.fit_score if intel.fit_score is not None else 's/d'}/100. "
            f"{_clip(intel.fit_reason, 400)}"
        )
    if intel.suggested_approach:
        lines.append(f"Enfoque sugerido: {_clip(intel.suggested_approach, 400)}")
    if intel.technologies or intel.tech_verdict:
        lines.append(
            "Tecnología detectada: "
            + (", ".join(intel.technologies[:8]) or "ninguna")
            + (f". {_clip(intel.tech_verdict, 200)}" if intel.tech_verdict else "")
        )
    if intel.findings:
        lines.append("Hallazgos de la investigación:")
        for f in intel.findings[:10]:
            src = f" (fuente: {f['source']})" if f.get("source") else ""
            lines.append(
                f"- [{f.get('topic') or 'general'}, confianza {f.get('confidence')}] "
                f"{_clip(f['finding'], 300)}{src}"
            )
    lines.append(
        "Evidencia web: " + ("sí" if intel.web_evidence or intel.evidence else "no se encontró")
        + "."
    )
    if intel.gaps:
        lines.append("Vacíos de información: " + "; ".join(_clip(g, 160) for g in intel.gaps[:6]) + ".")
    if intel.buy_signals:
        lines.append("Señales de compra:")
        for sig in intel.buy_signals[:6]:
            lines.append(
                f"- {sig.get('category') or 'señal'} ({sig.get('strength') or 's/d'}): "
                f"{_clip(sig['description'], 240)}"
            )
    if intel.signals_summary:
        lines.append(f"Lectura de las señales: {_clip(intel.signals_summary, 300)}")
    if intel.pain_hypothesis:
        lines.append(f"Dolor probable: {_clip(intel.pain_hypothesis, 400)}")
    if intel.value_hypothesis:
        lines.append(f"Hipótesis de valor: {_clip(intel.value_hypothesis, 400)}")
    if intel.discovery_questions:
        lines.append("Preguntas de discovery:")
        lines.extend(f"- {_clip(q, 200)}" for q in intel.discovery_questions[:5])
    if intel.contacts:
        lines.append("Contactos (en orden de prioridad):")
        lines.extend(f"- {_contact_label(c)}" for c in intel.contacts[:6])
    else:
        lines.append("Contactos: ninguno identificado todavía.")
    return "\n".join(lines)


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
    set, advise, investigate one company), so no chip can promise a
    capability that does not exist. The chips that promise SALES judgement
    about one company are worded as the investigation commands the
    orchestrator recognises deterministically, so clicking them really runs
    the investigation — even offline.
    """
    investigated = _investigation(outcomes)
    if investigated is not None:
        return _investigation_followups(investigated)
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
        if top is not None:
            out.append(f"Investiga a {top.name} para venta")
        if top is not None and top.province:
            out.append(f"Muéstrame empresas parecidas en {top.province}")
        else:
            out.append("Muéstrame empresas parecidas")
        if top is not None:
            out.append(f"Prepárame la llamada con {top.name}")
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


def _investigation_followups(o: TaskOutcome) -> list[str]:
    """Next steps after an investigar turn — each one a real action."""
    company = o.results[0] if o.results else None
    similar = (
        f"Muéstrame empresas parecidas en {company.province}"
        if company is not None and company.province
        else "Muéstrame empresas parecidas"
    )
    intel = o.sales_intel
    if o.resolution == "ambiguous":
        # The RUC makes each chip resolve to exactly that candidate.
        return _dedupe(
            [f"Investiga a {c.name} (RUC {c.ruc}) para venta" for c in o.results[:3]]
        )
    if o.resolution == "not_found":
        return ["¿Con qué otras palabras puedo buscar esto?"]
    if company is None:
        return ["¿Cómo se reparten por provincia?"]
    if intel is not None and not intel.ok:  # needs_domain
        out = [f"Es {intel.suggested_domain}"] if intel.suggested_domain else []
        out.append(similar)
        return _dedupe(out)[:3]
    if intel is None:  # unavailable / failed: offer the retry
        return _dedupe([f"Investiga a {company.name} para venta", similar])[:3]
    return _dedupe(
        [
            f"Prepárame la llamada con {company.name}",
            similar,
            f"Actualiza la investigación de {company.name}",
        ]
    )[:3]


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
            line = (
                f"{task.get('label') or 'búsqueda'}: filtros "
                f"{json.dumps(compact, ensure_ascii=False)} → "
                f"{task.get('total', 0)} coincidencias"
            )
            intel = task.get("sales_intel")
            if isinstance(intel, dict):
                shown = [r for r in (task.get("results") or []) if isinstance(r, dict)]
                line += " " + _intel_trace(
                    intel,
                    detailed=rows > 0,
                    registry_name=shown[0].get("name") if shown else None,
                )
            parts.append(line)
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


def _intel_trace(
    intel: dict, *, detailed: bool, registry_name: str | None = None
) -> str:
    """A stored ficha as one history line: the planner only needs to know it
    exists (and for whom); the advisor also gets what a follow-up question
    ("¿a quién llamo?") would reason about."""
    name = (
        intel.get("name")
        or registry_name
        or intel.get("commercial_name")
        or intel.get("ruc")
        or "la empresa"
    )
    if intel.get("status") == "needs_domain":
        hint = intel.get("suggested_domain")
        return (
            f"[investigación pendiente de {name} (RUC {intel.get('ruc')}): falta "
            f"el sitio web" + (f", sugerido {hint}" if hint else "") + "]"
        )
    bits = [f"ficha de venta lista de {name} (RUC {intel.get('ruc')})"]
    if detailed:
        if intel.get("fit_score") is not None:
            bits.append(f"encaje {intel.get('fit_score')}/100")
        if intel.get("account_band"):
            bits.append(f"banda {intel.get('account_band')}")
        if intel.get("pain_hypothesis"):
            bits.append(f"dolor: {_clip(str(intel['pain_hypothesis']), 160)}")
        contacts = [
            c for c in (intel.get("contacts") or []) if isinstance(c, dict) and c.get("name")
        ][:3]
        if contacts:
            bits.append("contactos: " + ", ".join(_contact_label(c) for c in contacts))
    return "[" + "; ".join(bits) + "]"


def _filter_detail(flt: EcCompanyFilter) -> list[str]:
    """The filter a catalogue query ran with, one readable line per criterion."""
    labels = {
        "q": "Texto buscado",
        "sector_label": "Sector",
        "province": "Provincia",
        "city": "Ciudad",
        "legal_status": "Estado legal",
        "has_phone": "Con teléfono",
        "min_revenue": "Ventas mínimas",
        "max_revenue": "Ventas máximas",
        "min_employees": "Empleados mínimos",
        "max_employees": "Empleados máximos",
        "order_by": "Orden",
    }
    payload = filter_payload(flt)
    lines = ["Fuente: catálogo de compañías (SuperCías + SRI)"]
    lines += [f"{label}: {payload[k]}" for k, label in labels.items() if payload.get(k)]
    return lines


def filter_payload(flt: EcCompanyFilter) -> dict:
    """The applied_filter dict stored in the thread and sent to the UI."""
    sector = get_sector(flt.sector) if flt.sector else None
    return {
        "q": flt.q,
        "sector": flt.sector,
        "sector_label": sector.label if sector is not None else None,
        "coverage_note": coverage_note(flt) or None,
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
        activity=c.activity, employees=c.employees, revenue=c.revenue, ciiu=c.ciiu_code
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
                "kind": o.kind,
                "lookup": o.lookup,
                "error": o.error,
                "applied_filter": filter_payload(o.filter),
                "total": o.total,
                "insight": insight_payload(o.insight),
                "results": [company_payload(c) for c in o.results],
                # The whole ficha, so reopening the thread replays it without
                # investigating again (same shape as SalesIntelOut).
                "sales_intel": (
                    o.sales_intel.as_dict() if o.sales_intel is not None else None
                ),
            }
            for o in search.tasks
        ],
    }
