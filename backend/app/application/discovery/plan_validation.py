"""Validación determinista entre el planificador (LLM) y los trabajadores.

El LLM propone; este módulo dispone. Un plan es DATO no confiable: puede traer
campos inventados, rangos al revés, un país que no atendemos, un ``order_by``
con SQL o un producto que no existe. Nada de eso llega a un trabajador:

1. ``parse_plan`` (esquema pydantic) limpia el plan ANTES de interpretar cada
   tarea: tipo de intención y de tarea permitidos, claves desconocidas
   descartadas y registradas, países ⊂ {EC, PE}, producto y caso de uso del
   catálogo, números no negativos y acotados, rangos min ≤ max, provincia
   normalizada a las 24 de Ecuador y presupuesto de tareas por turno.
2. ``check_filter`` revisa el ``EcCompanyFilter`` que devuelve
   ``interpret_task`` (defensa en profundidad: el mismo filtro también se
   construye desde el estado y desde un ``patch``).

Lo descartado nunca se pierde en silencio: queda como ``PlanNote`` en las notas
de la tarea para que el redactor se lo explique al usuario. Jamás se genera
SQL: lo único que sale de aquí es un ``EcCompanyFilter``.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field, replace

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationInfo, field_validator, model_validator

from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ...domain.services.geography import normalize_country, normalize_province
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_detection import resolve_product

logger = logging.getLogger("prospeccion.plan_validation")

INTENT_TYPES = (
    "busqueda_empresa",
    "busqueda_industria",
    "busqueda_producto",
    "oportunidades",
    "analisis_mercado",
    "comparar_sectores",
    "comparar_paises",
    "priorizacion",
    "contactos",
    "refinamiento",
    "explicar_puntuacion",
    "recomendacion",
    "investigar",
)
TASK_KINDS = ("sector", "empresa", "analisis", "investigar", "explicar")
MODES = ("buscar", "consultar")
ORDER_WHITELIST = frozenset(
    {"revenue", "employees", "net_profit", "assets", "name", "genesys_score", "priority"}
)
TIERS = ("alta", "media")

# Topes "razonables": un importe o una plantilla por encima de esto es un error
# de unidades (o una inyección), no un filtro.
MAX_REVENUE_USD = 1_000_000_000_000.0
MAX_EMPLOYEES = 1_000_000
MAX_LIMIT = 100
MAX_OFFSET = 1_000_000
MAX_TEXT = 200

# Todo lo que una tarea del plan puede traer.
TASK_FIELDS = frozenset(
    {
        "kind", "label", "sector", "q", "province", "city", "legal_status", "has_phone",
        "min_revenue", "max_revenue", "min_employees", "max_employees", "order_by",
        "product", "use_case", "countries", "country", "min_tier", "remove",
        "ref", "ruc", "domain", "refresh", "intent_type", "objective",
    }
)
PLAN_FIELDS = frozenset(
    {"mode", "intent", "title", "tasks", "intent_type", "product", "use_case",
     "countries", "country", "objective"}
)


@dataclass(frozen=True)
class PlanNote:
    """Una restricción descartada o corregida: ``field`` es el campo afectado."""

    field: str
    text: str

    def __str__(self) -> str:  # lo que ve el redactor y el usuario
        return self.text


@dataclass(frozen=True)
class PlanBudget:
    """Cuánto trabajo cabe en un turno (configurable en Settings)."""

    max_tasks: int = 3
    max_investigations: int = 1


def _notes(info: ValidationInfo | None) -> list[PlanNote]:
    ctx = info.context if info is not None else None
    return ctx["notes"] if ctx and "notes" in ctx else []


def _catalog(info: ValidationInfo | None) -> ProductCatalog | None:
    ctx = info.context if info is not None else None
    return ctx.get("catalog") if ctx else None


def to_number(value: object) -> float | None:
    """Número finito a partir de lo que mande el LLM; None si no lo es."""
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _clean_text(value: object, *, limit: int = MAX_TEXT) -> str | None:
    if value is None or isinstance(value, (dict, list, tuple, set, bool)):
        return None
    text = " ".join(str(value).split())
    return text[:limit] or None


class PlanTask(BaseModel):
    """Una tarea del plan, ya saneada. Los valores inválidos se descartan (None)
    y se anotan; nunca rompen el turno."""

    model_config = ConfigDict(extra="ignore")

    kind: str = "sector"
    label: str = ""
    sector: str | None = None
    q: str | None = None
    province: str | None = None
    city: str | None = None
    # Tres estados (ver interpret_task): ausente = excluir liquidadas; null
    # explícito = incluir todas; valor = situación exacta. ``model_fields_set``
    # distingue "ausente" de "null".
    legal_status: str | None = None
    has_phone: bool | None = None
    min_revenue: float | None = None
    max_revenue: float | None = None
    min_employees: int | None = None
    max_employees: int | None = None
    order_by: str | None = None
    product: str | None = None
    use_case: str | None = None
    countries: list[str] = Field(default_factory=list)
    min_tier: str | None = None
    remove: list[str] = Field(default_factory=list)
    # investigar / explicar
    ref: int | None = None
    ruc: str | None = None
    domain: str | None = None
    refresh: bool = False

    _notes: list[PlanNote] = PrivateAttr(default_factory=list)

    # ---- campos de texto ----
    @field_validator("label", mode="before")
    @classmethod
    def _label(cls, v: object) -> str:
        return (_clean_text(v, limit=80) or "")

    @field_validator("q", "city", "sector", "domain", "ruc", mode="before")
    @classmethod
    def _text(cls, v: object) -> str | None:
        return _clean_text(v)

    @field_validator("legal_status", mode="before")
    @classmethod
    def _legal(cls, v: object) -> str | None:
        text = _clean_text(v, limit=60)
        return text.upper() if text else None

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, v: object, info: ValidationInfo) -> str:
        text = str(v or "").strip().lower()
        if text in TASK_KINDS:
            return text
        if text:
            _notes(info).append(
                PlanNote("kind", f"Tipo de tarea no admitido («{_clean_text(v, limit=30)}»): la traté como búsqueda.")
            )
        return "sector"

    @field_validator("has_phone", mode="before")
    @classmethod
    def _phone(cls, v: object) -> bool | None:
        # Solo True significa algo: has_phone=False EXCLUIRÍA a las que tienen teléfono.
        if v is True or (isinstance(v, str) and v.strip().lower() == "true"):
            return True
        return None

    @field_validator("refresh", mode="before")
    @classmethod
    def _refresh(cls, v: object) -> bool:
        return v is True or str(v).strip().lower() == "true"

    @field_validator("ref", mode="before")
    @classmethod
    def _ref(cls, v: object) -> int | None:
        num = to_number(v)
        return int(num) if num is not None and 1 <= num <= 100 else None

    # ---- números ----
    @field_validator("min_revenue", "max_revenue", mode="before")
    @classmethod
    def _money(cls, v: object, info: ValidationInfo) -> float | None:
        return _bounded(v, info, upper=MAX_REVENUE_USD, label="Ventas")

    @field_validator("min_employees", "max_employees", mode="before")
    @classmethod
    def _headcount(cls, v: object, info: ValidationInfo) -> int | None:
        num = _bounded(v, info, upper=float(MAX_EMPLOYEES), label="Empleados")
        return int(round(num)) if num is not None else None

    # ---- orden, nivel, geografía ----
    @field_validator("order_by", mode="before")
    @classmethod
    def _order(cls, v: object, info: ValidationInfo) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        text = str(v).strip().lower()
        if text in ORDER_WHITELIST:
            return text
        _notes(info).append(
            PlanNote("order_by", f"Orden no admitido («{_clean_text(v, limit=30)}»): usé el orden por defecto.")
        )
        return None

    @field_validator("min_tier", mode="before")
    @classmethod
    def _tier(cls, v: object, info: ValidationInfo) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        text = str(v).strip().lower()
        if text in TIERS:
            return text
        _notes(info).append(
            PlanNote("min_tier", f"Nivel mínimo no admitido («{_clean_text(v, limit=30)}»): lo ignoré (solo alta o media).")
        )
        return None

    @field_validator("province", mode="before")
    @classmethod
    def _province(cls, v: object, info: ValidationInfo) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        canon = normalize_province(v) if not isinstance(v, (dict, list)) else None
        if canon is None:
            _notes(info).append(
                PlanNote(
                    "province",
                    f"«{_clean_text(v, limit=40)}» no es una provincia de Ecuador: no apliqué ese filtro.",
                )
            )
        return canon

    @field_validator("countries", mode="before")
    @classmethod
    def _countries(cls, v: object, info: ValidationInfo) -> list[str]:
        return _countries(v, _notes(info))

    @field_validator("remove", mode="before")
    @classmethod
    def _remove(cls, v: object) -> list[str]:
        if not isinstance(v, (list, tuple)):
            return []
        return [str(x).strip().lower() for x in v if isinstance(x, str) and x.strip()][:20]

    @field_validator("product", mode="before")
    @classmethod
    def _product(cls, v: object, info: ValidationInfo) -> str | None:
        if v is None or str(v).strip() == "":
            return None
        key = resolve_product(v, _catalog(info))
        if key is None:
            _notes(info).append(
                PlanNote("product", f"«{_clean_text(v, limit=40)}» no es un producto del catálogo: lo ignoré.")
            )
        return key

    @model_validator(mode="before")
    @classmethod
    def _singular_country(cls, data: object) -> object:
        # "country": "EC" (o "EC,PE") es otra forma de decir "countries".
        if isinstance(data, dict) and data.get("country") and not data.get("countries"):
            return {**data, "countries": data["country"]}
        return data

    @model_validator(mode="after")
    def _ranges(self, info: ValidationInfo) -> "PlanTask":
        notes = _notes(info)
        for lo, hi, what in (
            ("min_revenue", "max_revenue", "ventas"),
            ("min_employees", "max_employees", "empleados"),
        ):
            a, b = getattr(self, lo), getattr(self, hi)
            if a is not None and b is not None and a > b:
                setattr(self, lo, None)
                setattr(self, hi, None)
                notes.append(
                    PlanNote(lo, f"El rango de {what} venía al revés (mínimo mayor que máximo): descarté ambos límites.")
                )
        return self

    def task_dict(self) -> dict:
        """El dict que consume ``interpret_task``: solo lo que el plan dijo
        (y sobrevivió a la validación). ``legal_status`` ausente/None/valor se
        conserva tal cual."""
        out: dict = {"kind": self.kind}
        if self.label:
            out["label"] = self.label
        for name in (
            "sector", "q", "province", "city", "has_phone", "min_revenue", "max_revenue",
            "min_employees", "max_employees", "order_by", "product", "use_case", "min_tier",
        ):
            value = getattr(self, name)
            if value is not None:
                out[name] = value
        if "legal_status" in self.model_fields_set:
            out["legal_status"] = self.legal_status
        if self.countries:
            out["countries"] = list(self.countries)
        if self.remove:
            out["remove"] = list(self.remove)
        for name in ("ref", "ruc", "domain"):
            value = getattr(self, name)
            if value is not None:
                out[name] = value
        if self.refresh:
            out["refresh"] = True
        return out


def _bounded(value: object, info: ValidationInfo, *, upper: float, label: str) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    num = to_number(value)
    notes = _notes(info)
    if num is None:
        notes.append(PlanNote(str(info.field_name), f"{label}: valor no numérico descartado."))
        return None
    if num < 0:
        notes.append(PlanNote(str(info.field_name), f"{label}: descarté un valor negativo ({num:g})."))
        return None
    if num > upper:
        notes.append(PlanNote(str(info.field_name), f"{label}: descarté un valor fuera de rango ({num:g})."))
        return None
    return num


def _countries(value: object, notes: list[PlanNote]) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        items = [p for p in value.replace(";", ",").split(",")]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        notes.append(PlanNote("country", "Países con formato no válido: los ignoré."))
        return []
    out: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue
        code = normalize_country(item)
        if code is None:
            notes.append(
                PlanNote(
                    "country",
                    f"Solo cubro Ecuador y Perú: ignoré el país «{_clean_text(item, limit=20)}».",
                )
            )
        elif code not in out:
            out.append(code)
    return out


class TurnPlan(BaseModel):
    """El plan del turno, saneado."""

    model_config = ConfigDict(extra="ignore")

    mode: str = "buscar"
    intent: str = ""
    title: str = ""
    intent_type: str | None = None
    product: str | None = None
    use_case: str | None = None
    countries: list[str] = Field(default_factory=list)
    objective: str | None = None
    tasks: list[PlanTask] = Field(default_factory=list)
    # None = el plan no traía "tasks" (¿responde con el historial?).
    explicit_tasks: bool = True
    notes: list[PlanNote] = Field(default_factory=list)


def parse_plan(
    plan: object,
    *,
    catalog: ProductCatalog | None = None,
    budget: PlanBudget | None = None,
) -> TurnPlan | None:
    """Plan crudo del LLM → ``TurnPlan`` saneado, o None si no hay plan usable.

    Aplica el presupuesto: como máximo ``budget.max_tasks`` tareas y
    ``budget.max_investigations`` investigaciones por turno (las que sobren se
    descartan y se anotan, salvo la investigación sobrante, que degrada a
    búsqueda de empresa por nombre en el orquestador)."""
    if not isinstance(plan, dict) or not plan:
        return None
    budget = budget or PlanBudget()
    notes: list[PlanNote] = []
    unknown = sorted(str(k) for k in plan if k not in PLAN_FIELDS and k not in TASK_FIELDS)
    if unknown:
        logger.warning("plan con campos desconocidos descartados: %s", unknown)
        notes.append(PlanNote("plan", "Descarté campos desconocidos del plan: " + ", ".join(unknown[:6]) + "."))

    raw_tasks = plan.get("tasks")
    explicit = isinstance(raw_tasks, list)
    if not explicit:
        # Tolerancia: un modelo que ignoró "tasks" y respondió con UN filtro.
        raw_tasks = [plan] if any(k in plan for k in ("q", "kind", "sector", "product")) else []
    mode = str(plan.get("mode") or "").strip().lower()
    mode = mode if mode in MODES else "buscar"

    intent_type = None
    if plan.get("intent_type") not in (None, ""):
        candidate = str(plan.get("intent_type")).strip().lower()
        if candidate in INTENT_TYPES:
            intent_type = candidate
        else:
            notes.append(PlanNote("intent_type", f"Tipo de intención no reconocido («{_clean_text(candidate, limit=30)}»): lo ignoré."))

    tasks: list[PlanTask] = []
    investigations = 0
    dropped = 0
    for item in raw_tasks:
        if not isinstance(item, dict):
            continue
        if len(tasks) >= budget.max_tasks:
            dropped += 1
            continue
        task_notes: list[PlanNote] = []
        extra = sorted(str(k) for k in item if k not in TASK_FIELDS)
        if extra and item is not plan:
            logger.warning("tarea con campos desconocidos descartados: %s", extra)
            task_notes.append(PlanNote("task", "Descarté campos desconocidos: " + ", ".join(extra[:6]) + "."))
        task = PlanTask.model_validate(item, context={"notes": task_notes, "catalog": catalog})
        if task.kind == "investigar":
            if investigations >= budget.max_investigations:
                task_notes.append(
                    PlanNote("kind", "Solo investigo una empresa por turno: la otra la busqué en el registro sin investigarla.")
                )
                task = task.model_copy(update={"kind": "empresa"})
            investigations += 1
        task._notes = task_notes
        tasks.append(task)
    if dropped:
        notes.append(
            PlanNote("tasks", f"Solo hago {budget.max_tasks} consultas por turno: descarté {dropped} de las pedidas.")
        )

    head_notes: list[PlanNote] = []
    product = None
    if plan.get("product") not in (None, ""):
        product = resolve_product(plan.get("product"), catalog)
        if product is None:
            head_notes.append(PlanNote("product", f"«{_clean_text(plan.get('product'), limit=40)}» no es un producto del catálogo: lo ignoré."))
    use_case = None
    if product and plan.get("use_case"):
        spec = catalog.products.get(product) if catalog else None
        valid = {u.key for u in spec.use_cases} if spec else set()
        use_case = str(plan.get("use_case")).strip() if str(plan.get("use_case")).strip() in valid else None
        if use_case is None:
            head_notes.append(PlanNote("use_case", "Caso de uso desconocido para ese producto: lo ignoré."))
    countries = _countries(
        plan.get("countries") if plan.get("countries") else plan.get("country"), head_notes
    )
    notes.extend(head_notes)
    return TurnPlan(
        mode=mode,
        intent=_clean_text(plan.get("intent"), limit=200) or "",
        title=_clean_text(plan.get("title"), limit=120) or "",
        intent_type=intent_type,
        product=product,
        use_case=use_case,
        countries=countries,
        objective=_clean_text(plan.get("objective"), limit=160),
        tasks=tasks,
        explicit_tasks=explicit,
        notes=notes,
    )


def task_notes(task: PlanTask) -> list[PlanNote]:
    return list(task._notes)


def check_filter(
    flt: EcCompanyFilter,
    *,
    catalog: ProductCatalog | None = None,
    max_limit: int = MAX_LIMIT,
) -> tuple[EcCompanyFilter, list[PlanNote]]:
    """Revisa el filtro que salió de ``interpret_task`` y corrige lo que no
    cumple el contrato; devuelve el filtro seguro y lo que corrigió."""
    notes: list[PlanNote] = []
    changes: dict = {}

    countries = []
    for c in flt.countries:
        code = normalize_country(c)
        if code is None:
            notes.append(PlanNote("country", f"Solo cubro Ecuador y Perú: ignoré el país «{_clean_text(c, limit=20)}»."))
        elif code not in countries:
            countries.append(code)
    if tuple(countries) != tuple(flt.countries):
        changes["countries"] = tuple(countries)

    if flt.product_key is not None and (catalog is None or flt.product_key not in catalog.products):
        notes.append(PlanNote("product", f"«{_clean_text(flt.product_key, limit=40)}» no es un producto del catálogo: lo ignoré."))
        changes["product_key"] = None
        if flt.min_tier is not None:
            pass  # el nivel sigue valiendo para el producto por defecto
    if flt.min_tier is not None and flt.min_tier not in TIERS:
        notes.append(PlanNote("min_tier", "Nivel mínimo no admitido: lo ignoré (solo alta o media)."))
        changes["min_tier"] = None

    if flt.order_by not in ORDER_WHITELIST:
        notes.append(PlanNote("order_by", f"Orden no admitido («{_clean_text(flt.order_by, limit=30)}»): usé ventas."))
        changes["order_by"] = "revenue"
        changes["descending"] = True

    for name, upper in (
        ("min_revenue", MAX_REVENUE_USD), ("max_revenue", MAX_REVENUE_USD),
        ("min_employees", MAX_EMPLOYEES), ("max_employees", MAX_EMPLOYEES),
    ):
        value = getattr(flt, name)
        if value is None:
            continue
        if not math.isfinite(float(value)) or value < 0 or value > upper:
            notes.append(PlanNote(name, f"Descarté un límite fuera de rango en {name}."))
            changes[name] = None
    for lo, hi in (("min_revenue", "max_revenue"), ("min_employees", "max_employees")):
        a = changes.get(lo, getattr(flt, lo))
        b = changes.get(hi, getattr(flt, hi))
        if a is not None and b is not None and a > b:
            notes.append(PlanNote(lo, "El rango venía al revés (mínimo mayor que máximo): descarté ambos límites."))
            changes[lo] = changes[hi] = None

    if flt.province:
        canon = normalize_province(flt.province)
        if canon is None:
            notes.append(PlanNote("province", f"«{_clean_text(flt.province, limit=40)}» no es una provincia de Ecuador: no apliqué ese filtro."))
            changes["province"] = None
        elif canon != flt.province:
            changes["province"] = canon

    limit = min(max(int(flt.limit), 0), max_limit)
    if limit != flt.limit:
        changes["limit"] = limit
    offset = min(max(int(flt.offset), 0), MAX_OFFSET)
    if offset != flt.offset:
        changes["offset"] = offset
    if flt.q and len(flt.q) > MAX_TEXT:
        changes["q"] = flt.q[:MAX_TEXT]
    return (replace(flt, **changes) if changes else flt), notes
