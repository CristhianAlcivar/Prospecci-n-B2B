"""De la tarea del plan al filtro que ejecuta un trabajador.

Orden de precedencia de cada campo, de mayor a menor:
  lo que el mensaje/plan dice  >  el ``context`` de la UI  >  lo heredado.

El resultado pasa SIEMPRE por ``interpret_task`` (las salvaguardas de la
interpretación) y después por ``check_filter`` (las del esquema del plan), de
modo que un plan del LLM, un patch y el modo sin LLM comparten un único camino.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..errors import ValidationError
from ..use_cases.company_chat import interpret_task
from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ...domain.services.geography import COUNTRIES, normalize_country
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_detection import resolve_product
from .conversation_state import ConversationState
from .plan_validation import PlanNote, check_filter

# Campos del dict de tarea que describen la búsqueda (el resto es control).
SEARCH_KEYS = (
    "sector", "q", "province", "city", "legal_status", "has_phone", "min_revenue",
    "max_revenue", "min_employees", "max_employees", "order_by", "min_tier",
)
# clave del dict de tarea -> campo del estado/patch
_STATE_FIELD = {"countries": "country", "product": "product"}


@dataclass(frozen=True)
class TurnContext:
    """El ``context`` de la UI: país(es) y producto elegidos en pantalla."""

    countries: tuple[str, ...] = ()
    product: str | None = None

    @classmethod
    def parse(cls, raw: object, catalog: ProductCatalog | None) -> "TurnContext":
        if raw is None:
            return cls()
        if hasattr(raw, "model_dump"):
            raw = raw.model_dump()
        if not isinstance(raw, dict):
            raise ValidationError("context debe ser un objeto")
        unknown = sorted(set(raw) - {"countries", "product"})
        if unknown:
            raise ValidationError("context con claves desconocidas: " + ", ".join(unknown))
        countries: list[str] = []
        for item in raw.get("countries") or []:
            code = normalize_country(item) if isinstance(item, str) else None
            if code not in COUNTRIES:
                raise ValidationError(f"context.countries: «{str(item)[:20]}» no es EC ni PE")
            if code not in countries:
                countries.append(code)
        product = raw.get("product")
        if product in (None, ""):
            return cls(tuple(countries), None)
        key = resolve_product(product, catalog) if isinstance(product, str) else None
        if key is None:
            raise ValidationError(f"context.product: producto desconocido «{str(product)[:40]}»")
        return cls(tuple(countries), key)

    def as_task(self) -> dict:
        out: dict = {}
        if self.countries:
            out["countries"] = list(self.countries)
        if self.product:
            out["product"] = self.product
        return out


@dataclass
class ResolvedTask:
    """Tarea lista para ejecutar, con el origen de cada campo y las notas."""

    flt: EcCompanyFilter
    lookup: bool
    notes: list[PlanNote] = field(default_factory=list)
    # campo del estado -> "user" | "inherited"
    origin_of: dict[str, str] = field(default_factory=dict)
    product: str | None = None
    use_case: str | None = None


def resolve_task(
    item: dict,
    *,
    message: str,
    prior: ConversationState | None,
    ctx: TurnContext,
    refine: bool,
    catalog: ProductCatalog | None,
    max_results: int,
    offset: int = 0,
    detected: dict | None = None,
    plan_defaults: dict | None = None,
    notes: list[PlanNote] | None = None,
) -> ResolvedTask:
    """Combina lo dicho en el turno con el contexto y el estado previo.

    ``detected`` son los países/producto que el mensaje nombra de forma
    determinista (solo rellenan lo que el plan omitió); ``plan_defaults`` son
    el producto/países que el plan trae a nivel de plan, no de tarea."""
    notes = list(notes or [])
    lookup_kind = item.get("kind") in ("empresa", "investigar", "explicar")
    explicit = {k: item[k] for k in (*SEARCH_KEYS, "countries", "product") if k in item}
    for source in (plan_defaults or {}, detected or {}):
        for key, value in source.items():
            if value and key in ("countries", "product") and key not in explicit:
                explicit[key] = value

    base: dict = {}
    carried_keys: set[str] = set()
    if prior is not None and not lookup_kind:
        base = prior.task_dict()
        base.pop("kind", None)
        # El orden por defecto no se hereda: lo decide el producto activo.
        order = prior.get("order_by")
        if order is not None and order.origin == "default":
            base.pop("order_by", None)
        if not refine:
            # Tema nuevo: solo el objetivo comercial (producto y países) sigue.
            base = {k: v for k, v in base.items() if k in ("countries", "product")}
        for name in item.get("remove") or []:
            key = {"country": "countries"}.get(name, name)
            base.pop(key, None)
            if name == "product":
                base.pop("product", None)
            if name == "exclude_defunct":
                base["legal_status"] = None  # incluir todas las situaciones
            if name == "legal_status":
                base.pop("legal_status", None)
        carried_keys = set(base)
    ctx_task = ctx.as_task() if not lookup_kind or ctx.countries else {}
    if lookup_kind:
        ctx_task.pop("product", None)

    merged = {"kind": item.get("kind") or "sector"}
    merged.update(base)
    merged.update({k: v for k, v in ctx_task.items() if k not in explicit})
    merged.update(explicit)
    if "label" in item:
        merged["label"] = item["label"]

    origin_of: dict[str, str] = {}
    for key in merged:
        if key in ("kind", "label"):
            continue
        name = _STATE_FIELD.get(key, key)
        if key in explicit:
            origin_of[name] = "user"
        elif key in ctx_task:
            origin_of[name] = "user"
        elif key in carried_keys:
            origin_of[name] = "inherited"

    flt, lookup = interpret_task(merged, message, max_results=max_results, offset=offset)
    flt, extra = check_filter(flt, catalog=catalog)
    notes.extend(extra)
    return ResolvedTask(
        flt=flt,
        lookup=lookup,
        notes=notes,
        origin_of=origin_of,
        product=flt.product_key,
        use_case=_use_case(item, plan_defaults, detected, prior, flt, lookup, catalog),
    )


def _use_case(item, plan_defaults, detected, prior, flt, lookup, catalog) -> str | None:
    if lookup or not flt.product_key or catalog is None or flt.product_key not in catalog.products:
        return None
    valid = {u.key for u in catalog.products[flt.product_key].use_cases}
    for source in (item, plan_defaults or {}, detected or {}):
        if source.get("use_case") in valid:
            return source["use_case"]
    if prior is not None and prior.product == flt.product_key and prior.use_case in valid:
        return prior.use_case
    return None
