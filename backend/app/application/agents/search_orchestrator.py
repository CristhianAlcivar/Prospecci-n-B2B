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
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol

from .. import progress
from ..client_exclusion import ClientExclusion
from ..errors import NotFoundError, ValidationError
from ..llm_json import extract_json_object
from ..dto.external import ProspectFilters
from ..ports.llm import LLMPort, is_simulated_text
from ..ports.prospect_search import ProspectSearchPort
from ..ports.tax_registry import TaxRegistryPort
from ..untrusted import with_untrusted_notice, wrap_untrusted
from ..discovery import answers, intents
from ..discovery.conversation_state import (
    ConversationState,
    filters_from_filter,
    result_set_id,
    state_from_history,
)
from ..discovery.patch import StatePatch, apply_patch, describe_patch, parse_patch
from ..discovery.plan_validation import (
    PlanBudget,
    check_filter,
    parse_plan,
    task_notes,
)
from ..discovery.resolver import TurnContext, resolve_task
from ..discovery.scoring import CompanyScorer, RowScore, score_to_dict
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
from ...domain.services.geography import detect_countries
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_detection import detect_product, product_prompt_catalogue
from ...domain.services.sectors import get_sector, match_sector, planner_catalogue

if TYPE_CHECKING:  # typing only: the use case is injected, never imported here
    from ..use_cases.ec_sales_intel import SalesIntel

logger = logging.getLogger("prospeccion.search_orchestrator")

# Task kinds as they travel in the payload (tasks[].kind).
KIND_SECTOR = "sector"
KIND_EMPRESA = "empresa"
KIND_ANALISIS = "analisis"
KIND_INVESTIGAR = "investigar"
KIND_EXPLICAR = "explicar"  # planner/internal only: travels as kind="empresa"

PE_COVERAGE_NOTE = "Aún no hay catálogo de empresas de Perú cargado."
# Base sin catálogo (instalación nueva, copia de pruebas): ningún filtro puede
# dar resultados, así que "prueba con menos filtros" sería un mal consejo.
EC_EMPTY_NOTE = (
    "el catálogo de empresas de Ecuador está vacío en esta base de datos "
    "(0 empresas cargadas). Cárgalo con scripts/ingest_supercias.py y vuelve a buscar."
)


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
    "Eres el orquestador de búsqueda de un asistente de prospección B2B de "
    "SETEINFO (Ecuador y Perú). Respondes SIEMPRE con JSON válido y nada más."
)

_PLANNER_PROMPT = """Planifica el turno del asistente sobre el registro oficial de compañías \
(SuperCías de Ecuador; Perú aún no tiene catálogo cargado, pero se planifica igual).

## 0. Soluciones SETEINFO que se pueden vender (catálogo)
{products}
Si el usuario habla de vender o ofrecer una solución (o de un caso de uso: \
"automatizar cobranzas"), pon su clave en "product" (y el caso de uso en \
"use_case"). Cuando hay "product" y el usuario NO nombra un sector, la tarea \
va SIN "sector" ni "q": se filtra por producto y se ordena por "priority" (la \
puntuación de afinidad del producto, calculada por el sistema); pon \
"min_tier": "alta" SOLO si pide las mejores o las de mayor afinidad. No \
inventes reglas comerciales: la puntuación la calcula el sistema.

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

## Estado actual de la búsqueda (lo que hay en pantalla)
{state}

Si el mensaje nuevo es un SEGUIMIENTO ("de esas…", "solo las de…", "¿y con \
teléfono?", "ordénalas por empleados", "quita ese filtro"), usa \
"intent_type": "refinamiento" y devuelve en la tarea SOLO los campos que el \
usuario cambia (el sistema conserva el resto del estado); para quitar un \
filtro pon su nombre en "remove" (p. ej. ["province"]). Si el mensaje cambia \
de tema, es una búsqueda nueva y no heredas filtros.
Estos son los tipos de intención ("intent_type"): busqueda_empresa (una \
empresa por nombre o RUC), busqueda_industria (un tipo de empresa), \
busqueda_producto (a quién vender un producto), oportunidades, \
analisis_mercado, comparar_sectores, comparar_paises, priorizacion (¿a cuál \
llamo primero?), contactos (responsables o personas: aún NO disponible), \
refinamiento, explicar_puntuacion (por qué una empresa tiene esa afinidad), \
recomendacion (qué producto ofrecer a estas empresas) e investigar.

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

4. "explicar": el usuario pregunta POR QUÉ una empresa concreta tiene esa afinidad \
o prioridad ("¿por qué X tiene afinidad alta?"). Campos: "q" (nombre o RUC \
literal) o "ref" (posición en la última lista), y "product" si habla de uno. \
La explicación la calcula el sistema; tú solo identificas la empresa.

5. "investigar": el usuario quiere la FICHA DE VENTA de UNA empresa concreta: \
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
  "kind": "sector | empresa | analisis | investigar | explicar",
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
  "order_by": "revenue | employees | net_profit | assets | name | genesys_score | priority (por defecto revenue; priority cuando haya producto o pida las de mayor afinidad/prioridad comercial)",
  "product": "clave del catálogo de soluciones, o null",
  "use_case": "caso de uso de ese producto, o null",
  "countries": "lista con EC y/o PE SOLO si el usuario nombra el país (Ecuador, Perú, Lima…); ['EC','PE'] para ambos",
  "min_tier": "alta | media (nivel mínimo de afinidad del producto) o null",
  "remove": "solo en refinamiento: nombres de los filtros a quitar"
}}

## Respuesta
Devuelve SOLO este JSON:
{{
  "mode": "buscar | consultar",
  "intent_type": "uno de los tipos de intención de arriba",
  "intent": "una frase corta en español de lo que entendiste",
  "objective": "objetivo comercial en 3-8 palabras (p. ej. 'Vender agentes de IA de cobranzas') o null",
  "product": "clave de solución del catálogo o null",
  "use_case": "caso de uso o null",
  "countries": ["EC" y/o "PE" solo si los nombra el usuario],
  "title": "título de máximo 6 palabras para el hilo de conversación",
  "tasks": [ …de 0 a {max_tasks} tareas… ]
}}
Perú: si el usuario pide Perú, crea igual la tarea con "countries": ["PE"]; el \
sistema avisa que aún no hay catálogo. Si el usuario pide empresas \
similares a una dada, o responsables/contactos de personas, devuelve \
"tasks": [] (aún no están disponibles y el sistema responde con honestidad).

Ejemplos:
- Sin historial, "call centers grandes en Guayas" → {{"mode":"buscar","intent":"Call centers grandes en Guayas","title":"Call centers en Guayas","tasks":[{{"kind":"sector","label":"Call centers en Guayas","sector":"call_center","province":"Guayas"}}]}}
- Historial: [Usuario: call centers en Pichincha | Asistente: 74 coincidencias]; mensaje "solo las de más de 100 empleados" → {{"mode":"buscar","intent":"Call centers de Pichincha con más de 100 empleados","title":"Call centers en Pichincha","tasks":[{{"kind":"sector","label":"Call centers Pichincha >100 empleados","sector":"call_center","province":"Pichincha","min_employees":100}}]}}
- "compara TRANSFERUNION S.A. con los call centers de Guayas" → {{"mode":"consultar","intent":"Comparar TRANSFERUNION S.A. con los call centers de Guayas","title":"TRANSFERUNION vs call centers","tasks":[{{"kind":"empresa","label":"Ficha de TRANSFERUNION S.A.","q":"TRANSFERUNION S.A.","legal_status":null}},{{"kind":"sector","label":"Call centers en Guayas","sector":"call_center","province":"Guayas"}}]}}
- "¿en qué provincia se concentran los call centers?" → {{"mode":"consultar","intent":"Distribución de los call centers por provincia","title":"Call centers por provincia","tasks":[{{"kind":"analisis","label":"Call centers del país","sector":"call_center"}}]}}
- "¿a qué empresas de Ecuador puedo vender agentes de IA?" → {{"mode":"buscar","intent_type":"busqueda_producto","intent":"Empresas de Ecuador para vender agentes de IA","objective":"Vender agentes de IA","product":"agentes_ia","countries":["EC"],"title":"Agentes de IA en Ecuador","tasks":[{{"kind":"sector","label":"Afinidad con agentes de IA","product":"agentes_ia","countries":["EC"],"order_by":"priority"}}]}}
- Estado con filtros de Pichincha; mensaje "solo las que tengan teléfono" → {{"mode":"buscar","intent_type":"refinamiento","intent":"Solo con teléfono","title":"Con teléfono","tasks":[{{"kind":"sector","label":"Solo con teléfono","has_phone":true}}]}}
- Historial con 20 empresas ya mostradas; mensaje "¿a cuál llamo primero?" → {{"mode":"consultar","intent":"Priorizar a quién contactar de la lista mostrada","title":"A quién llamar primero","tasks":[]}}
- "¿qué le propondría a TRANSFERUNION S.A.?" → {{"mode":"consultar","intent":"Ficha de venta de TRANSFERUNION S.A.","title":"Ficha de TRANSFERUNION","tasks":[{{"kind":"investigar","label":"Ficha de venta de TRANSFERUNION S.A.","q":"TRANSFERUNION S.A.","ref":null}}]}}
- Historial con call centers ya mostrados; mensaje "investiga la segunda" → {{"mode":"consultar","intent":"Investigar la segunda empresa mostrada","title":"Ficha de venta","tasks":[{{"kind":"investigar","label":"Ficha de venta de la segunda empresa","q":null,"ref":2}}]}}
- Historial con empresas mostradas; "¿por qué la primera tiene afinidad alta?" → {{"mode":"consultar","intent_type":"explicar_puntuacion","intent":"Explicar la afinidad de la primera empresa","title":"Por qué esa afinidad","tasks":[{{"kind":"explicar","label":"Afinidad de la primera empresa","q":null,"ref":1}}]}}

## Mensaje nuevo del usuario
{message}"""

_SYNTH_SYSTEM = (
    "Eres un asistente de prospección B2B de SETEINFO (Ecuador y Perú). Respondes "
    "en español, breve y directo, usando SOLO datos que aparezcan en los "
    "resultados que te entregan. Separas lo confirmado (registro oficial) de lo "
    "estimado (la afinidad es una estimación, no una probabilidad de cierre) y de "
    "lo desconocido."
)

# Lo que el redactor y el asesor deben cubrir, igual en ambos prompts.
_COMMERCIAL_RULES = """- Cubre, en este orden y solo con lo que haya en los datos: (1) qué empresas \
conviene investigar primero; (2) qué solución tiene más afinidad y por qué; \
(3) qué contactos hay (SOLO los teléfonos del registro; nunca inventes \
personas, cargos ni correos); (4) qué falta validar; (5) una acción concreta \
que el vendedor puede tomar ahora.
- Distingue tres cosas: datos CONFIRMADOS (vienen del registro oficial), \
ESTIMACIONES (la afinidad y la prioridad: son una estimación, no la \
probabilidad de cierre) y lo DESCONOCIDO (dilo tal cual; desconocido no es \
cero).
- No inventes necesidades, tecnologías en uso ni intención de compra.
- Si hay "Restricciones descartadas", explícaselas al usuario en una frase \
(qué pidió y qué no pude aplicar)."""

_SYNTH_PROMPT = """Redacta la respuesta del asistente para el turno actual del chat de búsqueda \
de empresas.

## Historial de la conversación
{history}

## Mensaje del usuario
{message}

## Solución activa
{product}

## Resultados de los trabajadores (única fuente de verdad)
{outcomes}

## Instrucciones
- 3 a 6 frases en español, tono profesional y directo; responde exactamente a \
lo que pidió el usuario.
- Menciona el total de coincidencias de cada tarea. Las tablas con las filas se \
muestran aparte: no las repitas ni listes más de 3 empresas por su nombre.
- Si hay varias tareas, compara brevemente lo más relevante.
- Si no hay solución activa, recomienda la de mayor afinidad según los datos; \
si la hay, habla de esa.
{rules}
- Si una tarea falló o no encontró nada, dilo tal cual.
- Sin markdown ni viñetas: solo texto corrido."""

_ADVISOR_SYSTEM = (
    "Eres un asesor comercial B2B de SETEINFO (Ecuador y Perú) que trabaja con el "
    "registro oficial de compañías y la puntuación de afinidad por solución. "
    "Respondes en español, con números concretos y SOLO con los datos que te "
    "entregan; nunca inventas empresas, personas ni cifras."
)

_ADVISOR_PROMPT = """Responde la PREGUNTA del usuario en el chat de prospección. Aquí el \
texto es la respuesta: el usuario no pidió una lista, pidió que le informes o \
le recomiendes algo.

## Historial de la conversación (incluye las empresas ya mostradas)
{history}

## Pregunta del usuario
{message}

## Solución activa
{product}

## Datos consultados para este turno (única fuente de verdad)
{outcomes}

## Instrucciones
- Empieza respondiendo exactamente lo que preguntó, con las CIFRAS concretas \
(totales, cuántas por provincia o país, cuántas con teléfono, cuántas de \
afinidad alta, facturación). Nada de rodeos ni de repetir la pregunta.
- Puedes nombrar hasta 3 empresas; las tablas se muestran aparte.
- Cierra con UNA recomendación accionable (a quién priorizar y por qué) para la \
solución activa o, si no hay ninguna, para la solución de mayor afinidad.
{rules}
- Si los datos no alcanzan para responder, dilo y di qué haría falta preguntar.
- Máximo 7 frases. Sin markdown ni viñetas: texto corrido."""

_EXPLAIN_PROMPT = """Explica al vendedor por qué esta empresa tiene la afinidad indicada. Todo \
sale de la puntuación calculada por el sistema; tú solo la redactas.

## Pregunta del usuario
{message}

## Puntuación calculada (única fuente de verdad)
{facts}

## Instrucciones
- Di la afinidad, la prioridad y la confianza; luego los factores (con sus \
puntos), qué datos hay, cuáles faltan y qué hay que validar.
- Recuerda que es afinidad ESTIMADA con datos del registro, no probabilidad de \
cierre; copia el descargo del modelo.
- No agregues factores, necesidades, tecnologías ni intención de compra que no \
estén en los datos.
- Máximo 8 frases. Sin markdown ni viñetas: texto corrido."""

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
    # --- iteración 1 ---
    # Restricciones del plan que el validador descartó o corrigió (se explican).
    notes: tuple[str, ...] = ()
    # campo del estado -> "user" | "inherited" (para el origen de las etiquetas).
    origin_of: dict = field(default_factory=dict)
    product: str | None = None
    use_case: str | None = None
    # kind="empresa" + explain: explicar la puntuación de esa empresa.
    explain: bool = False
    ref: int | None = None


@dataclass
class ExternalCompany:
    """Una empresa hallada FUERA del registro (Apollo / web) cuando el
    catálogo no tiene coincidencias. No está verificada en SuperCías: la UI
    la muestra aparte y el texto lo dice."""

    name: str
    domain: str | None = None
    location: str | None = None
    contacts: int = 0  # personas de Apollo en esa empresa (0 si vino de la web)
    titles: list[str] = field(default_factory=list)
    providers: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "domain": self.domain,
            "location": self.location,
            "contacts": self.contacts,
            "titles": list(self.titles),
            "providers": list(self.providers),
        }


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
    # kind="analisis" con producto: las actividades más frecuentes ENTRE las de
    # afinidad alta (responde "¿qué sectores tienen más oportunidad?").
    high_activity: list = field(default_factory=list)
    # kind="investigar": the ficha de venta ("ok" or "needs_domain"), None
    # when the company could not be resolved or investigated.
    sales_intel: "SalesIntel | None" = None
    # kind="investigar": how the resolution ended — ok | ambiguous |
    # not_found | unavailable | failed. Drives the deterministic text and the
    # chips; not part of the payload (the answer already says it).
    resolution: str = ""
    # --- iteración 1 ---
    notes: list[str] = field(default_factory=list)
    origin_of: dict = field(default_factory=dict)
    product: str | None = None
    use_case: str | None = None
    # Puntuación por fila (misma longitud que ``results`` cuando hay scorer).
    row_scores: list[RowScore] = field(default_factory=list)
    # Puntuación completa de la fila por la que conviene empezar.
    top_score: dict | None = None
    # Respaldo externo: empresas fuera del registro (Apollo / web) cuando el
    # catálogo no devolvió nada, o por qué no se pudo buscar fuera.
    external: list[ExternalCompany] = field(default_factory=list)
    external_note: str | None = None
    top_ruc: str | None = None
    # Explicación de puntuación (intención explicar_puntuacion), como dict.
    explanation: dict | None = None
    coverage: str | None = None  # aviso de cobertura de país (p. ej. Perú sin catálogo)

    @property
    def offset(self) -> int:
        return self.filter.offset

    @property
    def limit(self) -> int:
        return self.filter.limit

    @property
    def has_more(self) -> bool:
        return self.error is None and self.filter.offset + len(self.results) < self.total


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
    # --- iteración 1 ---
    intent_type: str | None = None
    # Memoria de la conversación tras este turno (se guarda en el payload).
    state: ConversationState | None = None
    # Restricciones del plan descartadas/corregidas a nivel de turno.
    notes: list[str] = field(default_factory=list)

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


@dataclass
class PlanResult:
    """What the planner stage decided for the turn, after validation."""

    tasks: list[PlannedTask]
    intent: str = ""
    title: str = ""
    # True when an LLM plan was used (False = offline / non-JSON plan).
    planned: bool = False
    mode: str = "buscar"
    intent_type: str | None = None
    objective: str | None = None
    # Restricciones descartadas a nivel de plan (no de una tarea).
    notes: list[str] = field(default_factory=list)
    # "consultar" answered from what is already on screen (no task).
    from_history: bool = False


class SearchOrchestrator:
    def __init__(
        self,
        llm: LLMPort,
        repo: EcCompanyRepository,
        *,
        max_results: int = 20,
        max_tasks: int = 3,
        max_investigations: int = 1,
        max_workers: int = 3,
        sales_intel: SalesIntelPort | None = None,
        tax_registry: TaxRegistryPort | None = None,
        catalog: Callable[[], ProductCatalog] | None = None,
        scorer: CompanyScorer | None = None,
        external_search: ProspectSearchPort | None = None,
        exclusion: Callable[[], ClientExclusion] | None = None,
    ) -> None:
        self._llm = llm
        # Optional: current clients (clientes_actuales). Read per task so an
        # edit of the YAML applies on the next search.
        self._exclusion = exclusion
        self._repo = repo
        # Optional: Apollo + web. Only consulted when the registry has NO
        # match for a sector search, so the catalogue stays the first source.
        self._external = external_search
        self._max = max_results
        self._max_tasks = max_tasks
        self._budget = PlanBudget(
            max_tasks=max(1, max_tasks), max_investigations=max(0, max_investigations)
        )
        self._max_workers = max_workers
        # Optional: without it an "investigar" task still resolves the company
        # in the registry and says it cannot investigate from here.
        self._sales_intel = sales_intel
        # Optional: where a company asked for BY NAME is looked up when the
        # SuperCías catalogue does not list it (banks, co-ops, insurers…).
        self._tax_registry = tax_registry
        # Optional (iteración 1): the product catalogue and the scoring of the
        # rows. Without them the orchestrator behaves as before (no products).
        self._catalog = catalog
        self._scorer = scorer

    # --- catalogue helpers ------------------------------------------------
    def _catalog_opt(self) -> ProductCatalog | None:
        if self._catalog is None:
            return None
        try:
            return self._catalog()
        except Exception as exc:  # a broken YAML must not take the chat down
            logger.warning("product catalogue unavailable: %s", exc)
            return None

    def _exclusion_opt(self) -> ClientExclusion:
        if self._exclusion is None:
            return ClientExclusion()
        try:
            return self._exclusion()
        except Exception as exc:  # a broken list must not take the chat down
            logger.warning("current-client exclusion unavailable: %s", exc)
            return ClientExclusion()

    def _product_name(self, key: str | None) -> str | None:
        cat = self._catalog_opt()
        spec = cat.products.get(key) if cat and key else None
        return spec.name if spec else None

    def _clamp_limit(self, limit: int | None) -> int:
        try:
            value = int(limit) if limit is not None else self._max
        except (TypeError, ValueError):
            value = self._max
        return max(1, min(value, 100))

    # --- entry point ----------------------------------------------------
    def run(
        self,
        message: str,
        history: Sequence[SearchChatMessage] = (),
        *,
        workspace_id: str | None = None,
        user_id: str | None = None,
        context: object = None,
        limit: int | None = None,
    ) -> OrchestratedSearch:
        """Plan, execute and answer one turn — always with an answer.

        Any unexpected failure inside the turn is logged and turned into an
        honest fallback answer instead of an HTTP error: a question in this
        chat never goes unanswered (and the thread keeps the turn)."""
        try:
            return self._run(
                message, history, workspace_id=workspace_id, user_id=user_id,
                context=context, limit=limit,
            )
        except (ValidationError, NotFoundError):
            raise  # a malformed request (bad context/patch) is a 4xx, not a question
        except Exception:
            logger.exception("search turn failed; answering with the fallback")
            return self._fallback_turn(message, history)

    def _fallback_turn(
        self, message: str, history: Sequence[SearchChatMessage]
    ) -> OrchestratedSearch:
        history = list(history or ())
        try:
            prior = state_from_history(history)
            rows = _last_rows(history)
        except Exception:
            prior, rows = None, []
        text = answers.fallback_answer(rows)
        return OrchestratedSearch(
            answer="Tuve un problema interno al consultar el registro. " + text,
            intent="",
            title=(message or "").strip()[:60],
            tasks=[],
            mode="consultar",
            suggestions=list(answers.FALLBACK_SUGGESTIONS),
            state=prior,
        )

    def _run(
        self,
        message: str,
        history: Sequence[SearchChatMessage] = (),
        *,
        workspace_id: str | None = None,
        user_id: str | None = None,
        context: object = None,
        limit: int | None = None,
    ) -> OrchestratedSearch:
        """Plan, execute and answer one turn.

        ``workspace_id``/``user_id`` are keyword-only and optional so every
        existing ``run(message, history)`` caller keeps working; they are only
        needed by the ``investigar`` worker (the investigated company becomes
        an account of that workspace). ``user_id`` is accepted for symmetry
        with the conversation use case and future auditing. ``context`` is the
        UI's country/product selection and ``limit`` the page size."""
        message = (message or "").strip()
        history = list(history or ())
        max_results = self._clamp_limit(limit)
        catalog = self._catalog_opt()
        prior = state_from_history(history)
        ctx = TurnContext.parse(context, catalog)
        progress.step("Recibe la consulta y decide qué agentes la atienden")
        # Deterministic: the user answering a "needs_domain" turn with the
        # website ("es empresa.com.ec") resumes that investigation. Runs
        # before anything else because the planner has no reason to know a
        # bare domain means "continue the previous ficha".
        resumed = self._domain_reply(message, history)
        if resumed is not None:
            return self._investigation_turn(
                resumed, message, history, workspace_id=workspace_id, prior=prior
            )
        # Deterministic shortcut: a bare 13-digit RUC needs no planning at
        # all — one lookup task, no LLM anywhere (offline mode included).
        ruc = extract_lone_ruc(message)
        if ruc is not None:
            task = PlannedTask(
                label=f"Empresa con RUC {ruc}",
                filter=EcCompanyFilter(q=ruc, limit=max_results),
                lookup=True,
                kind=KIND_EMPRESA,
            )
            outcomes = self._execute([task])
            intent = f"Buscar la empresa con RUC {ruc}"
            search = OrchestratedSearch(
                answer=self._deterministic_answer(outcomes),
                intent=intent,
                title=f"Empresa RUC {ruc}",
                tasks=outcomes,
                intent_type="busqueda_empresa",
            )
            return self._finish(search, prior, message, history)
        # Deterministic: the investigation commands this chat itself offers
        # as chips ("Investiga a X para venta", "Prepárame la llamada con X",
        # "Actualiza la investigación de X") and any investigate verb next to
        # a RUC. Exact by construction, so they work offline too.
        direct = self._direct_investigation(message, history, strict=True)
        if direct is not None:
            return self._investigation_turn(
                direct, message, history, workspace_id=workspace_id, prior=prior
            )
        # Deterministic: "Busca la empresa X" (the chip offered instead of
        # "empresas similares a X"): a lookup by name, not a free-text search.
        named = _LOOKUP_COMMAND.match(message)
        if named is not None and _clean_target(named.group("t")):
            task = self._make_investigation(ruc=None, q=_clean_target(named.group("t")))
            task = replace(task, kind=KIND_EMPRESA, label=f"Empresa {_clean_target(named.group('t'))}"[:80])
            outcomes = self._execute([task])
            search = OrchestratedSearch(
                answer=self._deterministic_answer(outcomes),
                intent=f"Buscar la empresa {task.filter.q}",
                title=task.label,
                tasks=outcomes,
                intent_type="busqueda_empresa",
            )
            return self._finish(search, prior, message, history)
        # Deterministic: "Explica por qué X tiene afinidad alta" (the chip this
        # chat offers, and its natural phrasings) — the score is computed, not
        # written by a model.
        explained = self._direct_explanation(message, history, prior)
        if explained is not None:
            return self._explanation_turn(explained, message, history, prior)
        # Intents this iteration cannot serve (similar companies, people at
        # the company): answered honestly BEFORE the planner so no model can
        # turn them into a plausible-looking fake result.
        unsupported = intents.detect_unsupported(message)
        if unsupported is not None:
            return self._unsupported_turn(unsupported, message, history, prior, ctx)

        progress.step(
            "Divide la consulta en tareas para los agentes",
            agent="planificador",
            detail=[f"Consulta: «{message}»", f"Turnos previos considerados: {len(history)}"],
        )
        raw_plan = self._plan(message, history, prior)
        plan = self._tasks_from_plan(
            raw_plan, message, history, prior, ctx, max_results=max_results
        )
        progress.done(
            "planificador",
            f"{len(plan.tasks)} tarea(s) planificada(s)"
            if plan.tasks
            else "Se responde con lo ya conversado",
            detail=[f"Tarea ({t.kind}): {t.label}" for t in plan.tasks]
            + [f"Restricción descartada: {n}" for n in plan.notes]
            + [f"Restricción descartada: {n}" for t in plan.tasks for n in t.notes],
        )
        if not plan.planned:
            # Offline: the verbatim fallback cannot tell "investiga a X" from a
            # search, so recognise the usual phrasings before giving up.
            loose = self._direct_investigation(message, history, strict=False)
            if loose is not None:
                return self._investigation_turn(
                    loose, message, history, workspace_id=workspace_id, prior=prior
                )
        outcomes = self._execute(plan.tasks, workspace_id=workspace_id)
        progress.step("Redacta la respuesta con lo que trajeron los agentes", agent="redactor")
        answer = self._synthesize(
            message, history, outcomes, planned=plan.planned, mode=plan.mode,
            intent_type=plan.intent_type, plan_notes=plan.notes,
            product=outcomes[0].product if outcomes else (prior.product if prior else None),
        )
        progress.done("redactor", "Respuesta lista")
        title = plan.title
        mode = plan.mode
        investigated = _investigation(outcomes)
        if investigated is not None:
            # The text IS the answer of an investigation turn.
            mode = "consultar"
            title = title or _investigation_title(investigated)
        search = OrchestratedSearch(
            answer=answer,
            intent=plan.intent,
            title=title,
            tasks=outcomes,
            mode=mode,
            intent_type=plan.intent_type,
            notes=list(plan.notes),
        )
        return self._finish(
            search, prior, message, history, objective=plan.objective, plan=plan, limit=max_results
        )

    # --- patch: the UI's deterministic path ----------------------------------
    def run_patch(
        self,
        patch: StatePatch | dict,
        history: Sequence[SearchChatMessage] = (),
        *,
        context: object = None,
        limit: int | None = None,
        label: str = "",
    ) -> OrchestratedSearch:
        """Apply the UI's ``patch`` to the last search's state and re-query —
        no planner, no LLM: the same filters every time. Never raises: a
        failure becomes a fallback answer."""
        try:
            return self._run_patch(patch, history, context=context, limit=limit, label=label)
        except (ValidationError, NotFoundError):
            raise
        except Exception:
            logger.exception("patch turn failed; answering with the fallback")
            return self._fallback_turn(label, history)

    def _run_patch(
        self,
        patch: StatePatch | dict,
        history: Sequence[SearchChatMessage] = (),
        *,
        context: object = None,
        limit: int | None = None,
        label: str = "",
    ) -> OrchestratedSearch:
        history = list(history or ())
        catalog = self._catalog_opt()
        prior = state_from_history(history)
        ctx = TurnContext.parse(context, catalog)
        patch = parse_patch(patch)
        saved_limit = (prior.preferences.get("limit") if prior else None) or self._max
        max_results = self._clamp_limit(limit if limit is not None else saved_limit)
        patched = apply_patch(prior, patch, catalog=catalog, context=ctx.as_task())
        if patch.offset is not None:
            offset = patch.offset
        elif patch.changes_filters:
            offset = 0
        else:
            offset = int((prior.preferences.get("offset") if prior else 0) or 0)
        progress.step(
            "Aplica el cambio de filtros sobre la última búsqueda",
            agent="planificador",
            detail=[describe_patch(patch)],
        )
        item = {**patched.task, "kind": KIND_SECTOR, "label": label or describe_patch(patch)[:80]}
        resolved = resolve_task(
            item, message="", prior=None, ctx=TurnContext(), refine=False, catalog=catalog,
            max_results=max_results, offset=offset,
        )
        task = PlannedTask(
            label=item["label"],
            filter=resolved.flt,
            lookup=False,
            kind=KIND_SECTOR,
            notes=tuple(str(n) for n in resolved.notes),
            origin_of=dict(patched.origin_of),
            product=resolved.flt.product_key,
            use_case=patched.use_case if resolved.flt.product_key == patched.product else None,
        )
        outcomes = self._execute([task])
        answer = self._deterministic_answer(outcomes)
        search = OrchestratedSearch(
            answer=answer,
            intent=item["label"],
            title="",
            tasks=outcomes,
            mode="buscar",
            intent_type="refinamiento",
        )
        return self._finish(
            search, prior, describe_patch(patch), history, keep_selection=True,
            selected=patched.selected, excluded=patched.excluded, limit=max_results, offset=offset,
        )

    def _investigation_turn(
        self,
        task: PlannedTask,
        message: str,
        history: Sequence[SearchChatMessage],
        *,
        workspace_id: str | None,
        prior: ConversationState | None = None,
    ) -> OrchestratedSearch:
        """A turn made of ONE deterministic investigar task (no planner)."""
        outcomes = self._execute([task], workspace_id=workspace_id)
        o = outcomes[0]
        search = OrchestratedSearch(
            answer=self._synthesize(message, history, outcomes, planned=True, mode="consultar"),
            intent=f"Ficha de venta de {_investigation_name(o) or task.label}",
            title=_investigation_title(o),
            tasks=outcomes,
            mode="consultar",
            intent_type="investigar",
        )
        return self._finish(search, prior, message, history)

    # --- turns answered without a planner ---------------------------------
    def _unsupported_turn(
        self,
        unsupported: intents.Unsupported,
        message: str,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None,
        ctx: TurnContext,
    ) -> OrchestratedSearch:
        """Similar companies / people at the company: say what is missing and
        offer something that really runs. Never a made-up result."""
        catalog = self._catalog_opt()
        product = ctx.product or (prior.product if prior else None)
        text, chips = answers.unsupported_answer(unsupported, catalog=catalog, product=product)
        search = OrchestratedSearch(
            answer=text,
            intent=(
                "Empresas similares (no disponible)"
                if unsupported.kind == "similares"
                else "Responsables y contactos (no disponible)"
            ),
            title=message[:60],
            tasks=[],
            mode="consultar",
            suggestions=chips,
            intent_type="contactos" if unsupported.kind == "contactos" else "busqueda_empresa",
        )
        return self._finish(search, prior, message, history, keep_suggestions=True)

    def _explanation_turn(
        self,
        task: PlannedTask,
        message: str,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None,
    ) -> OrchestratedSearch:
        outcomes = self._execute([task])
        o = outcomes[0]
        search = OrchestratedSearch(
            answer=self._explanation_answer(message, o),
            intent=f"Explicar la afinidad de {o.results[0].name}" if o.results else "Explicar una afinidad",
            title="Por qué esa afinidad",
            tasks=outcomes,
            mode="consultar",
            intent_type="explicar_puntuacion",
        )
        return self._finish(search, prior, message, history)

    # --- state / suggestions of every turn ------------------------------------
    def _finish(
        self,
        search: OrchestratedSearch,
        prior: ConversationState | None,
        message: str,
        history: Sequence[SearchChatMessage],
        *,
        objective: str | None = None,
        plan: PlanResult | None = None,
        keep_selection: bool = False,
        selected: list[str] | None = None,
        excluded: list[str] | None = None,
        keep_suggestions: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> OrchestratedSearch:
        """Attach the structured memory and the chips to a finished turn."""
        refine = keep_selection or (search.intent_type == "refinamiento")
        search.state = self._next_state(
            prior, search, message, objective=objective, refine=refine,
            selected=selected, excluded=excluded, limit=limit, offset=offset,
        )
        if not keep_suggestions:
            search.suggestions = self._suggestions(search, prior, history, message)
        return search

    def _next_state(
        self,
        prior: ConversationState | None,
        search: OrchestratedSearch,
        message: str,
        *,
        objective: str | None,
        refine: bool,
        selected: list[str] | None,
        excluded: list[str] | None,
        limit: int | None,
        offset: int,
    ) -> ConversationState:
        primary = next(
            (o for o in search.tasks if o.kind != KIND_INVESTIGAR and not o.explanation), None
        )
        if primary is None:
            state = prior.carried() if prior is not None else ConversationState()
        else:
            flt = primary.filter
            filters = filters_from_filter(
                flt, origin_of=primary.origin_of, product_name=self._product_name(flt.product_key)
            )
            state = ConversationState(
                objective=objective or self._objective(primary, prior),
                product=flt.product_key,
                use_case=primary.use_case,
                countries=list(flt.countries),
                filters=filters,
                order_by=flt.safe_order_by,
                result_set_id=result_set_id({f.field: f.value for f in filters}),
                selected=list(prior.selected) if (prior and refine) else [],
                excluded=list(prior.excluded) if (prior and refine) else [],
                previous_queries=list(prior.previous_queries) if prior else [],
                preferences=dict(prior.preferences) if prior else {},
            )
            state.preferences["offset"] = offset
            if limit is not None:
                state.preferences["limit"] = limit
        if selected is not None:
            state.selected = list(selected)
        if excluded is not None:
            state.excluded = list(excluded)
        state.remember_query(message)
        return state

    def _objective(self, primary: TaskOutcome, prior: ConversationState | None) -> str | None:
        name = self._product_name(primary.product)
        if name is None:
            return None
        if prior is not None and prior.product == primary.product and prior.objective:
            return prior.objective
        cat = self._catalog_opt()
        spec = cat.products.get(primary.product) if cat else None
        uc = next((u for u in spec.use_cases if u.key == primary.use_case), None) if spec else None
        return f"Vender {name}" + (f" para {uc.name.lower()}" if uc else "")

    def _suggestions(
        self,
        search: OrchestratedSearch,
        prior: ConversationState | None,
        history: Sequence[SearchChatMessage],
        message: str = "",
    ) -> list[str]:
        # What was just asked is not offered back, nor what the last turn offered.
        previous = _previous_suggestions(history)
        if _investigation(search.tasks) is None:  # a retry chip IS the last message
            previous = previous | {message.strip()}
        if not search.tasks and search.intent_type in ("priorizacion", "recomendacion"):
            chips = _history_followups(
                search.intent_type, _last_rows(history), self._product_names()
            )
            return [c for c in _dedupe(chips) if c not in previous][:4]
        return suggest_followups(
            search.tasks,
            state=search.state,
            product_names=self._product_names(),
            previous=previous,
            compare_countries=self._both_countries_loaded(),
        )

    def _product_names(self) -> dict[str, str]:
        cat = self._catalog_opt()
        return {k: p.name for k, p in cat.products.items()} if cat else {}

    def _both_countries_loaded(self) -> bool:
        """Comparing Ecuador and Peru is only worth offering when BOTH have rows
        (today Peru has none: the chip would promise a comparison of nothing)."""
        try:
            return all(
                self._repo.count(EcCompanyFilter(countries=(c,), limit=1)) > 0
                for c in ("EC", "PE")
            )
        except Exception:  # minimal repos (tests) may not filter by country
            return False

    # --- 1. planner (orchestrator LLM) ----------------------------------
    def _plan(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None = None,
    ) -> dict | None:
        if not message:
            return None
        try:
            raw = self._llm.complete(
                _PLANNER_PROMPT.format(
                    products=product_prompt_catalogue(self._catalog_opt()),
                    sectors=planner_catalogue(),
                    max_tasks=self._budget.max_tasks,
                    history=history_block(history),
                    state=state_block(prior),
                    message=message,
                ),
                system=_PLANNER_SYSTEM,
                temperature=0.1,
                max_tokens=900,
            )
        except Exception as exc:  # provider/network failure -> verbatim fallback
            logger.warning("search planner LLM failed: %s", exc)
            return None
        return extract_json_object(raw)

    def _detected(self, message: str, catalog: ProductCatalog | None) -> dict:
        """Product / country the message names, found without the LLM."""
        out: dict = {}
        mention = detect_product(message, catalog)
        if mention:
            out["product"] = mention.product_key
            if mention.use_case:
                out["use_case"] = mention.use_case
        countries = detect_countries(message)
        if len(countries) == 1:
            out["countries"] = countries
        return out

    def _tasks_from_plan(
        self,
        plan: dict | None,
        message: str,
        history: Sequence[SearchChatMessage] = (),
        prior: ConversationState | None = None,
        ctx: TurnContext | None = None,
        *,
        max_results: int | None = None,
    ) -> PlanResult:
        ctx = ctx or TurnContext()
        max_results = max_results or self._max
        catalog = self._catalog_opt()
        parsed = parse_plan(plan, catalog=catalog, budget=self._budget)
        planned = parsed is not None
        if parsed is None:
            # No usable LLM plan: read what the words say (product, country,
            # city, refinement) the same way, with the same validation.
            return self._offline_plan(message, history, prior, ctx, max_results, catalog)
        detected = self._detected(message, catalog)
        mode = parsed.mode
        intent_type = parsed.intent_type
        # A planner that answers from the history alone returns tasks: [].
        # Only honour that in "consultar" mode: an empty plan for a search
        # would silently show nothing.
        from_history = mode == "consultar" and parsed.explicit_tasks and not parsed.tasks
        refine = intent_type == "refinamiento"
        defaults = {
            "product": parsed.product,
            "countries": parsed.countries,
            "use_case": parsed.use_case,
        }
        tasks: list[PlannedTask] = []
        investigating = 0
        multi = len(parsed.tasks) > 1
        for pt in parsed.tasks:
            item = pt.task_dict()
            kind = pt.kind
            notes = task_notes(pt)
            if kind == KIND_INVESTIGAR:
                inv = (
                    None
                    if investigating >= self._budget.max_investigations
                    else self._investigar_task(item, history)
                )
                if inv is not None:
                    # The investigation scrapes sequentially for tens of
                    # seconds: one per turn, never a batch.
                    investigating += 1
                    mode = "consultar"
                    tasks.append(replace(inv, notes=tuple(str(n) for n in notes)))
                    continue
                # A second investigation (or one we cannot pin to a
                # company) degrades to a plain lookup of that name.
                item = {**item, "kind": KIND_EMPRESA, "legal_status": None}
                kind = KIND_EMPRESA
                if not str(item.get("q") or "").strip():
                    continue
            if kind == KIND_EXPLICAR:
                exp = self._explain_task(item, history, prior, message, catalog)
                if exp is not None:
                    mode = "consultar"
                    tasks.append(replace(exp, notes=tuple(str(n) for n in notes)))
                    continue
                item = {**item, "kind": KIND_EMPRESA, "legal_status": None}
                kind = KIND_EMPRESA
                if not str(item.get("q") or "").strip():
                    continue
            det = dict(detected)
            if multi:
                det.pop("countries", None)  # which task is which country is the plan's call
            res = resolve_task(
                item, message=message, prior=prior, ctx=ctx, refine=refine, catalog=catalog,
                max_results=max_results, detected=det, plan_defaults=defaults, notes=notes,
            )
            flt, lookup = res.flt, res.lookup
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
                    notes=tuple(str(n) for n in res.notes),
                    origin_of=res.origin_of,
                    product=res.product,
                    use_case=res.use_case,
                )
            )
        tasks = self._with_data_gap_notes(tasks, message)
        if tasks or from_history:
            logger.info(
                "search plan (%s): %d task(s) — %s",
                mode,
                len(tasks),
                "; ".join(t.label for t in tasks) or "sin consultas (usa historial)",
            )
            return PlanResult(
                tasks=tasks,
                intent=parsed.intent,
                title=parsed.title,
                planned=True,
                mode=mode,
                intent_type=intent_type,
                objective=parsed.objective,
                notes=[str(n) for n in parsed.notes],
                from_history=from_history,
            )
        # A plan with tasks that all vanished (or an empty one in "buscar"
        # mode): fall back to the verbatim search, as for a non-JSON plan.
        result = self._offline_plan(message, history, prior, ctx, max_results, catalog)
        result.notes = [str(n) for n in parsed.notes] + result.notes
        return result

    def _with_data_gap_notes(self, tasks: list[PlannedTask], message: str) -> list[PlannedTask]:
        """"Con correo corporativo": the catalogue has none yet — say so on the
        first search task instead of silently ignoring half the request."""
        if not tasks or not intents.mentions_email(message):
            return tasks
        for i, t in enumerate(tasks):
            if t.kind in (KIND_SECTOR, KIND_ANALISIS, KIND_EMPRESA):
                note = str(intents.EMAIL_GAP_NOTE)
                if note not in t.notes:
                    tasks[i] = replace(t, notes=(*t.notes, note))
                break
        return tasks

    def _offline_plan(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None,
        ctx: TurnContext,
        max_results: int,
        catalog: ProductCatalog | None,
    ) -> PlanResult:
        """The plan without an LLM: deterministic reading of the message."""
        has_rows = bool(_last_rows(history))
        if has_rows and intents.is_prioritization(message):
            return PlanResult(
                tasks=[], mode="consultar", intent_type="priorizacion",
                intent="Priorizar a quién contactar de la lista mostrada", from_history=True,
            )
        if has_rows and intents.is_recommendation(message):
            return PlanResult(
                tasks=[], mode="consultar", intent_type="recomendacion",
                intent="Qué solución ofrecer a las empresas mostradas", from_history=True,
            )
        hp = intents.heuristic_plan(
            message, has_prior_results=has_rows, catalog=catalog, max_tasks=self._budget.max_tasks
        )
        if hp is not None:
            res = self._tasks_from_plan(hp, message, history, prior, ctx, max_results=max_results)
            res.planned = False  # no LLM wrote it: the answer stays deterministic
            return res
        # Nothing readable: the whole message is the search, exactly as before.
        flt, lookup = interpret_task(None, message, max_results=max_results)
        if ctx.countries or ctx.product:
            flt = replace(
                flt,
                countries=ctx.countries or flt.countries,
                product_key=ctx.product,
                order_by="priority" if ctx.product else flt.order_by,
            )
        flt, extra = check_filter(flt, catalog=catalog)
        origin = {}
        if ctx.countries:
            origin["country"] = "user"
        if ctx.product:
            origin["product"] = "user"
        tasks = self._with_data_gap_notes(
            [
                PlannedTask(
                    label=message[:80] or "búsqueda",
                    filter=flt,
                    lookup=lookup,
                    notes=tuple(str(n) for n in extra),
                    origin_of=origin,
                    product=flt.product_key,
                )
            ],
            message,
        )
        return PlanResult(tasks=tasks, planned=False, mode="buscar")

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
        # Registry came back empty? Look outside it (Apollo / web). Runs here,
        # after the pool and one at a time, for the same reason as the
        # investigations: web scraping shares one single-threaded ladder.
        for o in out:
            if o is not None:
                self._external_fallback(o)
        # Plan order preserved, so tasks[0] stays primary.
        return [o for o in out if o is not None]

    def _external_fallback(self, o: TaskOutcome) -> None:
        if (
            self._external is None
            or o.error is not None
            or o.total
            or o.lookup
            or o.kind != KIND_SECTOR
            or o.explanation is not None
        ):
            return
        flt = o.filter
        sector = get_sector(flt.sector) if flt.sector else None
        keywords = (flt.q or (sector.label if sector else "") or o.label or "").strip()
        if not keywords:
            return
        place = ", ".join(p for p in (flt.city, flt.province) if p)
        locations = [f"{place}, Ecuador" if place else "Ecuador"]
        progress.step(
            f"Busca fuera del registro (Apollo / web) — {keywords}",
            agent="externo",
            detail=[f"palabras clave: {keywords}", f"ubicación: {locations[0]}"],
        )
        try:
            res = self._external.search(
                ProspectFilters(keywords=keywords, org_locations=locations, per_page=25)
            )
        except Exception as exc:  # una fuente externa nunca tumba el chat
            logger.warning("external fallback '%s' failed: %s", keywords, exc)
            o.external_note = "Tampoco pude buscar fuera del registro (falló la fuente externa)."
            progress.done("externo", "falló la fuente externa")
            return
        companies = group_external_hits(res.hits, res.provider)
        if companies:
            o.external = companies
        elif res.error:
            o.external_note = f"Fuera del registro tampoco pude buscar: {res.error}"
        else:
            o.external_note = "Fuera del registro (Apollo / web) tampoco encontré empresas."
        progress.done(
            "externo",
            f"{len(companies)} empresa(s) fuera del registro",
            detail=[c.name for c in companies[:5]],
        )

    def _run_task(self, task: PlannedTask) -> TaskOutcome:
        if task.explain:
            return self._run_explanation(task)
        started = time.perf_counter()
        exclusion = self._exclusion_opt()
        if not task.lookup and not exclusion.is_empty:
            # A search for prospects never lists companies we already work
            # with. Applied in the filter (SQL), so totals, insight and
            # pagination agree. A company asked for BY NAME still resolves —
            # it is flagged as a client below instead of hidden.
            task = replace(task, filter=exclusion.apply(task.filter))
        progress.step(
            f"Consulta el catálogo de empresas — {task.label}",
            agent="catalogo",
            detail=_filter_detail(task.filter),
        )
        base = dict(
            label=task.label,
            filter=task.filter,
            lookup=task.lookup,
            kind=task.kind,
            notes=list(task.notes),
            origin_of=dict(task.origin_of),
            product=task.product,
            use_case=task.use_case,
        )
        try:
            results = self._repo.list(task.filter)
            total = self._repo.count(task.filter)
            if task.lookup:
                results, total = self._with_tax_registry(task.filter, results, total)
            elif total == 0:
                retry = _sector_retry(task.filter)
                if retry is not None:
                    flt, label = retry
                    results = self._repo.list(flt)
                    total = self._repo.count(flt)
                    if total:
                        # The whole sentence matched no name/activity text,
                        # but it names a sector: the CIIU codes are the
                        # reliable signal ("empresas de salud y atención
                        # médica" → Q861/Q862/Q869).
                        task = replace(task, filter=flt)
                        base["filter"] = flt
                        base["notes"] = [
                            *base["notes"],
                            f"Busqué por el sector {label} (código CIIU) porque "
                            "la frase literal no coincidía con ninguna actividad.",
                        ]
        except Exception as exc:
            logger.warning("search worker '%s' failed: %s", task.label, exc)
            return TaskOutcome(**base, error=str(exc))
        # Every search (not only the analysis ones) brings the aggregates over
        # the WHOLE match: the UI's indicators (alta afinidad, con teléfono)
        # and the by-country split come from them.
        insight = self._insight(task) if (task.analyze or not task.lookup) else None
        progress.done(
            "catalogo",
            f"{total} coincidencia(s) — {task.label}",
            detail=[f"{c.name} (RUC {c.ruc})" for c in results[:5]],
        )
        outcome = TaskOutcome(
            **base, results=results, total=total, insight=insight,
            coverage=self._coverage_for(task.filter, total),
        )
        if task.lookup and not exclusion.is_empty:
            clients = [c.name for c in results[:3] if exclusion.matches(c.name, ruc=c.ruc)]
            if clients:
                outcome.notes.append(
                    f"{', '.join(clients)}: ya es cliente actual de Seteinfo, "
                    "no es un prospecto nuevo."
                )
        if (
            task.analyze
            and insight is not None
            and task.filter.product_key
            and task.filter.min_tier is None
            and total
        ):
            outcome.high_activity = self._high_activity(task)
        self._score_outcome(outcome)
        logger.info(
            "search worker '%s': %d/%d in %.0f ms%s",
            task.label,
            len(results),
            total,
            (time.perf_counter() - started) * 1000,
            " (+insight)" if insight is not None else "",
        )
        return outcome

    def _high_activity(self, task: PlannedTask) -> list:
        """Activities most frequent among the HIGH-affinity companies of the set."""
        compute = getattr(self._repo, "insight", None)
        if compute is None:
            return []
        try:
            return list(compute(replace(task.filter, min_tier="alta")).by_activity[:3])
        except Exception as exc:
            logger.warning("high-affinity activities of '%s' failed: %s", task.label, exc)
            return []

    def _coverage_for(self, flt: EcCompanyFilter, total: int) -> str | None:
        """Aviso cuando la fuente no existe: un país sin catálogo (hoy Perú) o
        una base sin catálogo alguno. La UI lo muestra como "fuente no
        disponible", no como "sin resultados"."""
        if total != 0:
            return None
        if "PE" in {c.upper() for c in flt.countries}:
            try:
                loaded = self._repo.count(EcCompanyFilter(countries=("PE",), limit=1)) > 0
            except Exception:
                loaded = False
            return None if loaded else PE_COVERAGE_NOTE
        try:
            empty = self._repo.count(EcCompanyFilter(limit=1, exclude_defunct=False)) == 0
        except Exception:
            empty = False  # ante la duda, el mensaje de siempre
        return EC_EMPTY_NOTE if empty else None

    def _score_outcome(self, o: TaskOutcome) -> None:
        """Afinidad por producto de las filas mostradas, y la ficha de
        puntuación de la empresa por la que conviene empezar."""
        if self._scorer is None or not o.results:
            return
        cat = self._catalog_opt()
        active = o.filter.product_key
        name = self._product_name(active)
        version = (
            cat.scoring_for(active).model_version if cat and active in (cat.products if cat else {})
            else (cat.scoring.model_version if cat else "")
        )
        progress.step(
            "Evalúa la afinidad por producto",
            agent="puntuacion",
            detail=[
                f"Producto: {name or 'el de mayor afinidad para cada empresa'}",
                f"Versión del modelo de puntuación: {version}",
                f"Empresas evaluadas: {len(o.results)}",
            ],
        )
        try:
            o.row_scores = self._scorer.rows(o.results, active)
            if not o.lookup:
                top = _best_row(o.results, o.row_scores)
                if top is not None:
                    company, rs = top
                    key = (rs.active or rs.best or {}).get("product_key")
                    if key:
                        o.top_score = score_to_dict(self._scorer.explain(company, key))
                        o.top_ruc = company.ruc
        except Exception as exc:  # scoring is an extra: never the turn
            logger.warning("scoring of '%s' failed: %s", o.label, exc)
            o.row_scores = []
        progress.done("puntuacion", f"{len(o.row_scores)} empresa(s) evaluadas")

    # --- 2a. explain a score (deterministic) ---------------------------------
    def _explain_task(
        self,
        item: dict,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None,
        message: str,
        catalog: ProductCatalog | None,
    ) -> PlannedTask | None:
        """Planner/regex item → "explicar" task, or None when it names no company."""
        q = str(item.get("q") or "").strip()[:200]
        ruc = _find_ruc(str(item.get("ruc") or "")) or _find_ruc(q)
        if ruc is None and (item.get("ref") is not None or not q):
            ruc = _history_ref(history, item.get("ref"))
        if ruc is None and not q:
            return None
        mention = detect_product(message, catalog)
        product = item.get("product") or (mention.product_key if mention else None) or (
            prior.product if prior else None
        )
        base = self._make_investigation(
            ruc=ruc, q=q, label=str(item.get("label") or "").strip()[:80] or f"Afinidad de {q or ruc}"
        )
        return replace(base, kind=KIND_EMPRESA, explain=True, product=product)

    def _direct_explanation(
        self,
        message: str,
        history: Sequence[SearchChatMessage],
        prior: ConversationState | None,
    ) -> PlannedTask | None:
        for pattern in _EXPLAIN_COMMANDS:
            m = pattern.match(message or "")
            if not m:
                continue
            target = _clean_target(m.group("t"))
            if not target:
                return None
            item: dict = {"label": f"Afinidad de {target}"[:80]}
            if _REF_RE.match(target):
                ruc = _history_ref(history, _ref_index(target))
                if ruc is None:
                    return None
                item["ruc"] = ruc
            else:
                item["q"] = target
            return self._explain_task(item, history, prior, message, self._catalog_opt())
        return None

    def _run_explanation(self, task: PlannedTask) -> TaskOutcome:
        base = dict(
            label=task.label, filter=task.filter, lookup=True, kind=KIND_EMPRESA,
            notes=list(task.notes), product=task.product,
        )
        progress.step(
            f"Identifica la empresa en el catálogo — {task.label}",
            agent="catalogo",
            detail=_filter_detail(task.filter),
        )
        try:
            company, results, total = self._resolve(task)
        except Exception as exc:
            logger.warning("explanation resolve '%s' failed: %s", task.label, exc)
            return TaskOutcome(**base, error=str(exc), resolution="failed")
        if company is None:
            progress.done("catalogo", "Ninguna empresa clara coincide")
            return TaskOutcome(
                **base, results=results, total=total,
                resolution="ambiguous" if total > 1 else "not_found",
            )
        progress.done("catalogo", f"Empresa identificada: {company.name} (RUC {company.ruc})")
        found = dict(base, results=[company], total=1)
        if self._scorer is None:
            return TaskOutcome(**found, resolution="unavailable")
        progress.step(
            "Evalúa la afinidad por producto",
            agent="puntuacion",
            detail=[f"Empresa: {company.name}", f"Producto: {self._product_name(task.product) or 'el de mayor afinidad'}"],
        )
        try:
            key = task.product or self._scorer.live(company)[0].product_key
            sc = self._scorer.explain(company, key)
        except Exception as exc:
            logger.warning("explanation of %s failed: %s", company.ruc, exc)
            return TaskOutcome(**found, error=str(exc), resolution="failed")
        progress.done("puntuacion", f"Afinidad {sc.affinity}/100 con {sc.product_name}", detail=[f"Modelo: {sc.model_version}"])
        out = TaskOutcome(
            **{**found, "product": key}, explanation=score_to_dict(sc), resolution="ok"
        )
        out.row_scores = self._scorer.rows([company], key)
        return out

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
        intent_type: str | None = None,
        plan_notes: Sequence[str] = (),
        product: str | None = None,
    ) -> str:
        investigated = _investigation(outcomes)
        if investigated is not None:
            return self._investigation_answer(message, history, outcomes, investigated)
        explained = next((o for o in outcomes if o.explanation or o.resolution), None)
        if explained is not None and explained.lookup and (
            explained.explanation or intent_type == "explicar_puntuacion"
        ):
            return self._explanation_answer(message, explained)
        deterministic = self._deterministic_answer(outcomes)
        facts = ""
        if not outcomes:
            # Answered from what is on screen: the facts are computed here, the
            # LLM (if any) may only word them.
            rows = _last_rows(history)
            if intent_type == "recomendacion":
                facts = answers.recommend_answer(rows, self._catalog_opt())
            elif intent_type == "priorizacion" or answers.rank_rows(rows):
                facts = answers.prioritize_answer(rows)
            # Nothing queried and nothing computed: answer with what is on
            # screen (or what this chat can do) — never "no pude".
            deterministic = facts or answers.fallback_answer(rows)
        if intent_type == "comparar_paises" and any(o.coverage for o in outcomes):
            # Never a comparison of something with nothing: say it first.
            missing = next(o.coverage for o in outcomes if o.coverage)
            deterministic = (
                f"Por ahora no puedo comparar los dos países: {missing} "
                f"Esto es lo que sí hay.\n{deterministic}"
            )
        if plan_notes:
            deterministic = f"{deterministic} Ojo: {' '.join(plan_notes)}"
        consult = mode == "consultar"
        # The LLM only writes the answer when it can add something over the
        # deterministic summary: answering a QUESTION (consultar), tying a
        # follow-up to the history, or weaving several tasks together. First
        # message + single search = keep the proven deterministic phrasing
        # (and its zero cost / zero risk).
        if not planned or (not consult and len(outcomes) == 1 and not history):
            return deterministic
        try:
            outcomes_text = self._outcomes_block(outcomes, plan_notes)
            if facts:
                outcomes_text += "\n\nDatos calculados por el sistema:\n" + facts
            raw = self._llm.complete(
                (_ADVISOR_PROMPT if consult else _SYNTH_PROMPT).format(
                    # A consultative answer often reasons about the rows the
                    # user is looking at ("¿a cuál llamo primero?"), so its
                    # history carries them; the planner's stays compact.
                    history=history_block(history, rows=5 if consult else 0),
                    message=message,
                    product=self._product_line(outcomes, product),
                    outcomes=outcomes_text,
                    rules=_COMMERCIAL_RULES,
                ),
                system=_ADVISOR_SYSTEM if consult else _SYNTH_SYSTEM,
                temperature=0.3,
                max_tokens=550 if consult else 450,
            )
        except Exception as exc:
            logger.warning("search synthesis LLM failed: %s", exc)
            return deterministic
        answer = (raw or "").strip()
        if is_simulated_text(answer):
            return deterministic  # placeholder of the offline LLM: never shown
        return answer[:1800] if answer else deterministic

    def _product_line(self, outcomes: Sequence[TaskOutcome], product: str | None) -> str:
        key = next((o.product for o in outcomes if o.product), None) or product
        name = self._product_name(key)
        if name:
            return f"{name} (clave {key})"
        return "ninguna: recomienda la solución de mayor afinidad según los datos"

    def _explanation_answer(self, message: str, o: TaskOutcome) -> str:
        """Why a company has its affinity: the numbers come from the scoring
        engine; the LLM, when there is one, may only word them."""
        company = o.results[0] if o.results else None
        if o.resolution == "not_found":
            return (
                f"No encontré “{o.filter.q or 'esa empresa'}” en el registro, así que no puedo "
                "explicar su afinidad. Verifica el nombre o dame su RUC."
            )
        if o.resolution == "ambiguous":
            names = ", ".join(c.name for c in o.results[:3])
            return (
                f"Varias empresas coinciden con “{o.filter.q}” ({names}…). Dime cuál por su RUC "
                "y te explico su afinidad."
            )
        if o.explanation is None or company is None:
            return (
                "No pude calcular la puntuación de esa empresa en este momento"
                + (f" ({_clip(o.error, 120)})" if o.error else "")
                + "."
            )
        fallback = answers.explanation_text(company.name, company.ruc, o.explanation)
        try:
            raw = self._llm.complete(
                _EXPLAIN_PROMPT.format(message=message, facts=fallback),
                system=_ADVISOR_SYSTEM,
                temperature=0.2,
                max_tokens=500,
            )
        except Exception as exc:
            logger.warning("explanation LLM failed: %s", exc)
            return fallback
        text = (raw or "").strip()
        if not text or is_simulated_text(text):
            return fallback
        return text[:1800]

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

    def _deterministic_answer(self, outcomes: list[TaskOutcome]) -> str:
        if not outcomes:
            # A turn with nothing queried: never an empty bubble nor a bare
            # "no pude" — say what this chat can do and how to ask for it.
            return answers.fallback_answer(())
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
                "", o.filter, o.results, o.total, lookup=o.lookup,
                product_name=self._product_name(o.filter.product_key),
            )
            if o.coverage:
                # Fuente no disponible: no es "sin resultados".
                text = (
                    f"No puedo responder esto todavía: {o.coverage}"
                    if not o.total
                    else f"{text} Ojo: {o.coverage}"
                )
            ext = external_text(o)
            if ext:
                text = f"{text} {ext}"
            # Analysis tasks add their aggregates: without an LLM these
            # numbers ARE the informative part of the answer.
            extra = describe_insight(o.insight)
            if o.high_activity:
                extra = (
                    f"{extra} Entre las de afinidad alta, las actividades con más empresas son: "
                    + "; ".join(f"{name[:60]} ({n})" for name, n in o.high_activity)
                    + "."
                ).strip()
            tail = self._commercial_tail(o)
            text = " ".join(x for x in (text, extra, tail) if x)
            if o.notes:
                text += " Ojo: " + " ".join(o.notes)
            parts.append(text)
        if len(parts) == 1:
            return parts[0]
        return "\n".join(
            f"• {o.label}: {text}" for o, text in zip(outcomes, parts)
        )

    def _commercial_tail(self, o: TaskOutcome) -> str:
        """Brief commercial reading of a search (deterministic): who to look at
        first, with what affinity, which contact exists and what to validate."""
        sc = o.top_score
        if sc is None or not o.results:
            return ""
        company = next((c for c in o.results if c.ruc == o.top_ruc), None)
        if company is None:
            return ""
        phone = (
            f"su teléfono del registro es {company.phone}"
            if company.phone and company.phone.startswith("+")
            else "no tiene teléfono marcable en el registro"
        )
        text = (
            f"Empieza por {company.name}: afinidad estimada {sc['affinity']}/100 con "
            f"{sc['product_name']} (prioridad {sc['priority']}, confianza {sc['confidence']}); {phone}."
        )
        if sc.get("needs_validation"):
            text += " Falta validar: " + ", ".join(sc["needs_validation"][:2]) + "."
        text += " Es una estimación, no una probabilidad de cierre."
        return text

    def _outcomes_block(self, outcomes: list[TaskOutcome], plan_notes: Sequence[str] = ()) -> str:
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
            crit = describe_criteria(
                o.filter, product_name=self._product_name(o.filter.product_key)
            ) or "sin filtros"
            lines = [head, f"Criterios: {crit}. Total de coincidencias: {o.total}."]
            note = coverage_note(o.filter)
            if note:
                lines.append(f"Limitación del catálogo (dísela al usuario): {note}")
            if o.coverage:
                lines.append(f"Fuente no disponible (dísela al usuario): {o.coverage}")
            ext = external_text(o)
            if ext:
                lines.append(f"Fuera del registro (dilo tal cual, no son empresas verificadas): {ext}")
            discarded = [*plan_notes, *o.notes] if i == 1 else list(o.notes)
            if discarded:
                lines.append("Restricciones descartadas (explícaselas): " + " | ".join(discarded))
            if o.insight is not None:
                lines.append(insight_block(o.insight))
            if o.high_activity:
                lines.append(
                    "Actividades más frecuentes ENTRE las de afinidad alta: "
                    + ", ".join(f"{name[:60]} {n}" for name, n in o.high_activity)
                    + "."
                )
            if o.results:
                lines.append("Primeras filas:")
                for j, c in enumerate(o.results[:5]):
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
                    rs = o.row_scores[j] if j < len(o.row_scores) else None
                    sc = (rs.active or rs.best) if rs else None
                    aff = (
                        f", afinidad {sc['affinity']}/100 con {sc['product_name']} (prioridad "
                        f"{sc['priority']}, nivel {sc['tier']}, confianza {sc['confidence']})"
                        if sc
                        else ""
                    )
                    tel = f", tel. {c.phone}" if c.phone and c.phone.startswith("+") else ", sin teléfono marcable"
                    lines.append(f"- {c.name} (RUC {c.ruc}, {place}) — {rev}, {emp}{aff}{tel}")
                if o.top_score is not None:
                    top = o.top_score
                    lines.append(
                        f"Por la que conviene empezar: RUC {o.top_ruc}. Datos que faltan: "
                        f"{', '.join(top.get('missing') or []) or 'ninguno'}. Por validar: "
                        f"{', '.join(top.get('needs_validation') or []) or 'nada'}. "
                        f"{top.get('disclaimer', '')}"
                    )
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
_LOOKUP_COMMAND = re.compile(r"(?i)^\s*busca\s+la\s+empresa\s+(?P<t>.+?)" + _END)
# "Explica por qué X tiene afinidad alta" (the chip) and its natural phrasings.
_EXPLAIN_SUBJECT = (
    r"(?:una\s+|la\s+|su\s+)?(?:alta\s+|media\s+|baja\s+|buena\s+|mayor\s+)?"
    r"(?:afinidad|prioridad|puntuaci[oó]n|puntaje|score)"
)
_EXPLAIN_COMMANDS: list[re.Pattern] = [
    re.compile(
        r"(?i)^\s*[¿]?\s*(?:explica(?:me)?\s+(?:por\s+qu[eé]\s+)?|por\s+qu[eé]\s+)"
        r"(?P<t>.+?)\s+(?:tiene|obtiene|sale\s+con|tiene\s+tanta)\s+" + _EXPLAIN_SUBJECT + r".*$"
    ),
    re.compile(
        r"(?i)^\s*[¿]?\s*explica(?:me)?\s+(?:la\s+)?(?:afinidad|prioridad|puntuaci[oó]n|puntaje)"
        r"\s+(?:de|para)\s+(?P<t>.+?)" + _END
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


def _screen_payload(history: Sequence[SearchChatMessage]) -> dict | None:
    """The turn whose table is "on screen": the most recent assistant turn that
    ran at least one task. Turns answered without a task (an honest "not
    available", a recommendation from what was shown) add no table, so the
    previous one is still what the user is looking at."""
    for payload in _assistant_payloads(history):
        if payload.get("tasks"):
            return payload
    return None


def _history_ref(history: Sequence[SearchChatMessage], ref) -> str | None:
    """RUC of the company a reference points at, from the turn on screen:
    position ``ref`` (1-based) of its first task with rows, or — for ``ref``
    1/None — the company that turn investigated."""
    try:
        index = int(ref) if ref is not None else 1
    except (TypeError, ValueError):
        index = 1
    payload = _screen_payload(history)
    if payload is None:
        return None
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
    return None


def _last_rows(history: Sequence[SearchChatMessage]) -> list[dict]:
    """The rows on screen: the first task with rows of the turn on screen."""
    payload = _screen_payload(history)
    for t in (payload or {}).get("tasks") or []:
        rows = [r for r in (t.get("results") or []) if isinstance(r, dict)] if isinstance(t, dict) else []
        if rows:
            return rows
    return []


def _previous_suggestions(history: Sequence[SearchChatMessage]) -> set[str]:
    """Chips of the last assistant turn: not offered again right after."""
    for payload in _assistant_payloads(history):
        return {x for x in (payload.get("suggestions") or []) if isinstance(x, str)}
    return set()


def _best_row(
    companies: Sequence[EcCompany], rows: Sequence[RowScore]
) -> tuple[EcCompany, RowScore] | None:
    """The shown company to start with: highest priority of the active (or
    best) product, a dialable phone breaking ties."""
    best: tuple[tuple[int, int], EcCompany, RowScore] | None = None
    for c, rs in zip(companies, rows):
        sc = rs.active or rs.best
        if sc is None:
            continue
        key = (sc["priority"], 1 if (c.phone or "").startswith("+") else 0)
        if best is None or key > best[0]:
            best = (key, c, rs)
    return (best[1], best[2]) if best else None


def state_block(state: ConversationState | None) -> str:
    """The structured memory as planner text: filters with their origin."""
    if state is None or not state.filters:
        return "(sin búsqueda previa en este hilo)"
    filters = [
        {"campo": f.field, "valor": f.value, "origen": f.origin} for f in state.filters
    ]
    return json.dumps(
        {
            "objetivo": state.objective,
            "producto": state.product,
            "caso_de_uso": state.use_case,
            "paises": state.countries,
            "filtros": filters,
            "orden": state.order_by,
            "seleccionadas": len(state.selected),
        },
        ensure_ascii=False,
    )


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
        f"{ins.high_fit} de alta afinidad con contact center (Genesys)."
    ]
    if ins.high_affinity:
        bits.append(
            f"{ins.high_affinity} con nivel de afinidad ALTA para el producto activo "
            "(o Genesys si no hay ninguno)."
        )
    if ins.by_country:
        bits.append("Por país: " + ", ".join(f"{c} {n}" for c, n in ins.by_country) + ".")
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
    if ins.high_affinity:
        bits.append(f"{ins.high_affinity} son de afinidad alta")
    elif ins.high_fit:
        bits.append(f"{ins.high_fit} son de alta afinidad con contact center")
    if not bits:
        return ""
    return "; ".join(bits).capitalize() + "."


# --- sugerencias: qué preguntar después (determinista, sin LLM) ----------
def suggest_followups(
    outcomes: Sequence[TaskOutcome],
    *,
    state: ConversationState | None = None,
    product_names: dict[str, str] | None = None,
    previous: Sequence[str] | set[str] = (),
    compare_countries: bool = False,
) -> list[str]:
    """Next questions the user can click, derived from what just happened.

    Deliberately rule-based: every suggestion maps to something this chat can
    actually do (filter by province, require a phone, rank by the active
    product's fit, analyse the set, advise, explain a score, investigate one
    company), so no chip can promise a capability that does not exist — no
    "empresas parecidas" (no similarity model yet), no Ecuador-vs-Peru
    comparison while one of them has no catalogue. The chips that promise
    SALES judgement about one company are worded as the commands the
    orchestrator recognises deterministically, so clicking them really runs
    them — even offline. Chips already offered on the previous turn are not
    repeated.
    """
    out = _candidate_followups(
        outcomes,
        state=state,
        names=product_names or {},
        compare_countries=compare_countries,
    )
    seen = set(previous)
    fresh = [c for c in _dedupe(out) if c not in seen]
    return fresh[:4]


def _candidate_followups(
    outcomes: Sequence[TaskOutcome],
    *,
    state: ConversationState | None,
    names: dict[str, str],
    compare_countries: bool,
) -> list[str]:
    investigated = _investigation(outcomes)
    if investigated is not None:
        return _investigation_followups(investigated)
    if not outcomes:
        return [
            "¿Cómo se reparten por provincia?",
            "¿A cuáles llamo primero y por qué?",
            "¿Qué productos de SETEINFO podría ofrecer a estas empresas?",
        ]
    o = outcomes[0]
    if o.explanation is not None:
        return _explanation_followups(o)
    flt, ins = o.filter, o.insight
    out: list[str] = []
    if o.error is not None:
        return ["Vuelve a intentar esa búsqueda"]
    if o.total == 0:
        if o.coverage == EC_EMPTY_NOTE:
            return []  # nada que sugerir hasta que se cargue el catálogo
        if o.coverage:
            out.append("De esas, solo las de Ecuador")
        if flt.province:
            out.append(f"Búscalas en todo el país, no solo en {flt.province}")
        if flt.city:
            out.append(f"Búscalas fuera de {flt.city}")
        if flt.min_revenue is not None or flt.min_employees is not None:
            out.append("Quita los filtros de tamaño")
        if flt.min_tier:
            out.append("Quita el nivel mínimo de afinidad")
        out.append("¿Con qué otras palabras puedo buscar esto?")
        return out
    top = next((c for c in o.results if c.ruc == o.top_ruc), None) or (
        o.results[0] if o.results else None
    )
    if o.lookup:
        if top is not None:
            out.append(f"Investiga a {top.name} para venta")
            out.append(f"Explica la afinidad de {top.name}")
            out.append(f"Prepárame la llamada con {top.name}")
        return out
    active = flt.product_key
    # With an active product the commercial moves (phone, affinity, who first,
    # why) come before the geographic one; without it the legacy order stays.
    where: list[str] = []
    if ins is None:
        where.append("¿Cómo se reparten por provincia?")
    elif ins.by_province and not flt.province and not flt.city:
        name, n = ins.by_province[0]
        where.append(f"De esas, solo las de {name} ({n})")
    if not active:
        out.extend(where)
    if flt.has_phone is not True:
        out.append("Solo las que tengan teléfono")
    if active:
        if flt.min_tier != "alta" and ins is not None and ins.high_affinity:
            out.append(f"De esas, solo las de afinidad alta ({ins.high_affinity})")
        if flt.safe_order_by != "priority":
            out.append(f"Ordénalas por afinidad con {names.get(active, active)}")
    else:
        best = _most_common_product(o)
        if best is not None:
            out.append(f"De esas, ordénalas por afinidad con {best}")
        elif flt.safe_order_by not in ("genesys_score", "priority"):
            out.append("Ordénalas por afinidad con contact center")
    out.append("¿A cuáles llamo primero y por qué?")
    if top is not None:
        tier = (o.top_score or {}).get("tier")
        if tier in ("alta", "media"):
            out.append(f"Explica por qué {top.name} tiene afinidad {tier}")
        out.append(f"Investiga a {top.name} para venta")
    if active:
        out.extend(where)
    if compare_countries and len(flt.countries) != 2:
        out.append("Compara las oportunidades comerciales de Ecuador y Perú")
    return out


def _history_followups(
    intent_type: str | None, rows: Sequence[dict], names: dict[str, str]
) -> list[str]:
    """Chips after an answer built from the rows already on screen."""
    ranked = answers.rank_rows(rows)
    if not ranked:
        return ["¿Cómo se reparten por provincia?"]
    top = ranked[0]
    out: list[str] = []
    if intent_type == "recomendacion":
        tally: dict[str, int] = {}
        for r in ranked:
            sc = r.get("best_product")
            if sc:
                tally[sc["product_name"]] = tally.get(sc["product_name"], 0) + 1
        if tally:
            out.append(f"De esas, ordénalas por afinidad con {max(tally, key=lambda k: (tally[k], k))}")
        out.append("¿A cuáles llamo primero y por qué?")
    sc = answers.row_score(top)
    if sc and sc["tier"] in ("alta", "media"):
        out.append(f"Explica por qué {top.get('name')} tiene afinidad {sc['tier']}")
    out.append(f"Investiga a {top.get('name')} para venta")
    if not all(answers.has_dialable_phone(r) for r in ranked):
        out.append("Solo las que tengan teléfono")
    return out


def _most_common_product(o: TaskOutcome) -> str | None:
    """Name of the product most rows rank first for ("Agentes de IA")."""
    tally: dict[str, int] = {}
    names: dict[str, str] = {}
    for rs in o.row_scores:
        if rs.best:
            tally[rs.best["product_key"]] = tally.get(rs.best["product_key"], 0) + 1
            names[rs.best["product_key"]] = rs.best["product_name"]
    if not tally:
        return None
    return names[max(tally, key=lambda k: (tally[k], k))]


def _explanation_followups(o: TaskOutcome) -> list[str]:
    company = o.results[0] if o.results else None
    if company is None:
        return ["¿Con qué otras palabras puedo buscar esto?"]
    return [
        f"Investiga a {company.name} para venta",
        f"Prepárame la llamada con {company.name}",
    ]


def _investigation_followups(o: TaskOutcome) -> list[str]:
    """Next steps after an investigar turn — each one a real action."""
    company = o.results[0] if o.results else None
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
    explain = f"Explica la afinidad de {company.name}"
    if intel is not None and not intel.ok:  # needs_domain
        out = [f"Es {intel.suggested_domain}"] if intel.suggested_domain else []
        out.append(explain)
        return _dedupe(out)[:3]
    if intel is None:  # unavailable / failed: offer the retry
        return _dedupe([f"Investiga a {company.name} para venta", explain])[:3]
    return _dedupe(
        [
            f"Prepárame la llamada con {company.name}",
            explain,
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
                    "afinidad {score}, tel {phone}{product}".format(
                        name=c.get("name", "s/d"),
                        ruc=c.get("ruc", "s/d"),
                        place=c.get("city") or c.get("province") or "s/d",
                        rev=format_money(c.get("revenue")),
                        emp=c.get("employees") if c.get("employees") is not None else "s/d",
                        score=c.get("genesys_score", "s/d"),
                        phone=c.get("phone") or "s/d",
                        product=_product_trace(c),
                    )
                )
        if parts:
            lines.append("Asistente: " + " | ".join(parts))
            lines.extend(detail)
        else:
            lines.append(f"Asistente: {msg.content[:300]}")
    return "\n".join(lines)


def _product_trace(row: dict) -> str:
    sc = answers.row_score(row)
    if not sc:
        return ""
    return (
        f"; {sc['product_name']}: afinidad {sc['affinity']}/100, prioridad {sc['priority']}, "
        f"nivel {sc['tier']}"
    )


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


def _sector_retry(flt: EcCompanyFilter) -> tuple[EcCompanyFilter, str] | None:
    """A free-text search that came back empty but names a sector → the same
    filter by that sector's CIIU codes, or None.

    Safety net for turns with no LLM plan (or a plan that sent the sentence as
    ``q``): the registry's activity text never contains a seller's phrasing
    ("empresas de salud y atención médica"), so the literal LIKE finds nothing
    while the sector has thousands of companies. Only when the text search
    already failed, so a company typed by name keeps its literal match."""
    if not flt.q or flt.sector or flt.ciiu_prefixes or flt.ciiu or flt.offset:
        return None
    sector = match_sector(flt.q)
    if sector is None or not sector.ciiu:
        return None
    return replace(flt, q=None, ciiu_prefixes=sector.ciiu, sector=sector.key), sector.label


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


def filter_payload(flt: EcCompanyFilter, coverage: str | None = None) -> dict:
    """The applied_filter dict stored in the thread and sent to the UI.

    ``coverage`` is the country-coverage notice (Peru has no catalogue yet); it
    takes the place of the sector's note when both exist."""
    sector = get_sector(flt.sector) if flt.sector else None
    return {
        "q": flt.q,
        "sector": flt.sector,
        "sector_label": sector.label if sector is not None else None,
        "coverage_note": coverage or coverage_note(flt) or None,
        "countries": list(flt.countries),
        "product": flt.product_key,
        "min_tier": flt.min_tier,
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


def company_payload(c: EcCompany, scores: RowScore | None = None) -> dict:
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
        # --- iteración 1: multipaís y puntuación por producto ---
        "country": c.country or "EC",
        "currency": c.currency,
        "best_product": scores.best if scores else None,
        # Solo con producto activo.
        "product_score": scores.active if scores else None,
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
        "by_country": [[code, n] for code, n in ins.by_country],
        "high_affinity": ins.high_affinity,
        # Responsables identificados: aún no disponible (null, nunca 0).
        "with_people": None,
    }


def task_payload(o: TaskOutcome) -> dict:
    """One task as stored in the thread (and mirrored by ``ChatTaskResult``)."""
    rows = [
        company_payload(c, o.row_scores[i] if i < len(o.row_scores) else None)
        for i, c in enumerate(o.results)
    ]
    return {
        "label": o.label,
        "kind": o.kind,
        "lookup": o.lookup,
        "error": o.error,
        "applied_filter": filter_payload(o.filter, o.coverage),
        "total": o.total,
        "offset": o.offset,
        "limit": o.limit,
        "has_more": o.has_more,
        "notes": list(o.notes),
        "insight": insight_payload(o.insight),
        "results": rows,
        # La explicación de una puntuación (intención explicar_puntuacion).
        "score_explanation": o.explanation,
        # Respaldo fuera del registro (Apollo / web), solo si el catálogo no dio nada.
        "external_results": [c.as_dict() for c in o.external],
        "external_note": o.external_note,
        # The whole ficha, so reopening the thread replays it without
        # investigating again (same shape as SalesIntelOut).
        "sales_intel": (o.sales_intel.as_dict() if o.sales_intel is not None else None),
    }


def build_payload(search: OrchestratedSearch) -> dict:
    """Structured record of an assistant turn, stored with the message.

    Everything the UI draws lives here (including the insight and the
    suggestion chips), so reopening a thread replays the turn exactly as it
    was answered — without re-running a single query. ``state`` is the memory
    the NEXT turn starts from (see ``ConversationState``)."""
    payload = {
        "intent": search.intent,
        "intent_type": search.intent_type,
        "mode": search.mode,
        "suggestions": list(search.suggestions),
        "notes": list(search.notes),
        "tasks": [task_payload(o) for o in search.tasks],
    }
    if search.state is not None:
        payload["state"] = search.state.to_contract()
        payload["memory"] = search.state.memory()
    return payload



def group_external_hits(hits: Sequence, provider: str) -> list[ExternalCompany]:
    """Personas/dominios de Apollo y la web → una fila por empresa (por
    dominio, o por nombre si no hay dominio), en el orden en que llegaron."""
    by_key: dict[str, ExternalCompany] = {}
    for h in hits:
        name = (getattr(h, "company", None) or "").strip()
        domain = (getattr(h, "company_domain", None) or "").strip().lower() or None
        if not name and not domain:
            continue
        key = domain or name.lower()
        row = by_key.get(key)
        if row is None:
            row = by_key[key] = ExternalCompany(
                name=name or domain or "", domain=domain, location=getattr(h, "location", None)
            )
        src = ((getattr(h, "raw", None) or {}).get("provider")) or provider
        for part in (src or "").split("+"):
            if part and part not in row.providers:
                row.providers.append(part)
        if getattr(h, "title", None):  # una persona (Apollo), no solo un dominio
            row.contacts += 1
            if h.title not in row.titles and len(row.titles) < 3:
                row.titles.append(h.title)
    return list(by_key.values())[:20]


_PROVIDER_LABELS = {"apollo": "Apollo", "scraping": "web", "web": "web"}


def external_text(o: TaskOutcome) -> str:
    """Frase del respaldo externo para la respuesta ("" si no hubo)."""
    if o.external:
        provs = sorted({_PROVIDER_LABELS.get(p, p) for c in o.external for p in c.providers})
        names = ", ".join(c.name for c in o.external[:5])
        more = "…" if len(o.external) > 5 else ""
        return (
            f"Fuera del registro ({' + '.join(provs) or 'fuentes externas'}) encontré "
            f"{len(o.external)} empresa(s): {names}{more}. No están verificadas en "
            "SuperCías: revísalas antes de prospectarlas."
        )
    return o.external_note or ""
