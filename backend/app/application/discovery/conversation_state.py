"""Memoria estructurada de la conversación de descubrimiento.

El estado de la ÚLTIMA búsqueda vive en el payload de cada turno del asistente
y se reconstruye desde el último turno del hilo: así "de esas…", un
refinamiento o un ``patch`` de la UI parten de los filtros reales (con su
origen) y no de reinterpretar texto. Cambiar un filtro conserva los demás.

Orígenes de un filtro:
- ``user``: lo pidió el usuario en este turno (mensaje, contexto de la UI o patch);
- ``inherited``: viene de un turno anterior;
- ``default``: lo aplicó el sistema (``exclude_defunct``, el orden por defecto).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ...domain.services.geography import COUNTRIES
from ...domain.services.sectors import get_sector

ORIGINS = ("user", "inherited", "default")

# Campos que una etiqueta puede representar, en el orden en que se muestran.
FILTER_FIELDS = (
    "q", "sector", "country", "province", "city", "legal_status", "exclude_defunct",
    "has_phone", "min_revenue", "max_revenue", "min_employees", "max_employees",
    "product", "min_tier", "order_by",
)
# Lo que ``patch.set`` / ``patch.remove`` admiten (contrato) + exclude_defunct,
# que el estado publica como etiqueta eliminable (ver docs: desviación).
PATCH_FIELDS = frozenset(
    {
        "q", "sector", "country", "province", "city", "legal_status", "has_phone",
        "min_revenue", "max_revenue", "min_employees", "max_employees", "product",
        "min_tier", "order_by", "exclude_defunct",
    }
)
DEFAULT_ORDER = "revenue"
PREVIOUS_QUERIES_KEPT = 5

_FIELD_NAMES = {
    "q": "Texto", "sector": "Sector", "country": "País", "province": "Provincia",
    "city": "Ciudad", "legal_status": "Situación legal", "has_phone": "Con teléfono",
    "min_revenue": "Ventas mínimas", "max_revenue": "Ventas máximas",
    "min_employees": "Empleados mínimos", "max_employees": "Empleados máximos",
    "product": "Solución", "min_tier": "Afinidad mínima", "order_by": "Orden",
    "exclude_defunct": "Sin empresas en liquidación",
}
_ORDER_NAMES = {
    "revenue": "ventas", "employees": "empleados", "net_profit": "utilidad",
    "assets": "activos", "name": "nombre", "genesys_score": "afinidad Genesys",
    "priority": "prioridad",
}
_COUNTRY_NAMES = {"EC": "Ecuador", "PE": "Perú"}


def field_name(field_: str) -> str:
    """Nombre legible de un campo ("Ventas mínimas")."""
    return _FIELD_NAMES.get(field_, field_)


def _money(value: float) -> str:
    if value >= 1_000_000:
        return f"US$ {value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"US$ {value / 1_000:.0f}K"
    return f"US$ {value:.0f}"


def filter_label(field_: str, value: Any, *, product_name: str | None = None) -> str:
    """Etiqueta de un filtro tal como la ve el vendedor ("Provincia: PICHINCHA")."""
    if field_ == "exclude_defunct":
        return "Sin empresas en liquidación"
    if field_ == "has_phone":
        return "Con teléfono corporativo"
    if field_ == "country":
        names = [_COUNTRY_NAMES.get(c, c) for c in str(value).split(",") if c]
        return "País: " + " y ".join(names)
    if field_ == "product":
        return f"Solución: {product_name or value}"
    if field_ == "sector":
        sector = get_sector(value)
        return f"Sector: {sector.label if sector else value}"
    if field_ == "order_by":
        return f"Orden: {_ORDER_NAMES.get(str(value), value)}"
    if field_ in ("min_revenue", "max_revenue"):
        return f"{field_name(field_)}: {_money(float(value))}"
    if field_ == "min_tier":
        return f"Afinidad mínima: {value}"
    return f"{field_name(field_)}: {value}"


@dataclass
class StateFilter:
    field: str
    label: str
    value: Any
    origin: str = "user"
    removable: bool = True

    def to_dict(self) -> dict:
        return {
            "field": self.field, "label": self.label, "value": self.value,
            "origin": self.origin, "removable": self.removable,
        }

    @classmethod
    def from_dict(cls, raw: object) -> "StateFilter | None":
        if not isinstance(raw, dict) or raw.get("field") not in FILTER_FIELDS:
            return None
        origin = raw.get("origin") if raw.get("origin") in ORIGINS else "inherited"
        return cls(
            field=str(raw["field"]),
            label=str(raw.get("label") or ""),
            value=raw.get("value"),
            origin=origin,
            removable=raw.get("removable") is not False,
        )


@dataclass
class ConversationState:
    """Lo que el asistente recuerda de la última búsqueda del hilo."""

    objective: str | None = None
    product: str | None = None
    use_case: str | None = None
    countries: list[str] = field(default_factory=list)
    filters: list[StateFilter] = field(default_factory=list)
    order_by: str | None = None
    result_set_id: str | None = None
    selected: list[str] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)
    # Memoria extra (no forma parte de la salida ``state`` del contrato).
    previous_queries: list[str] = field(default_factory=list)
    preferences: dict = field(default_factory=dict)

    # ---- serialización ----
    def to_contract(self) -> dict:
        """La forma EXACTA de ``state`` en el contrato de la API."""
        return {
            "objective": self.objective,
            "product": self.product,
            "use_case": self.use_case,
            "countries": list(self.countries),
            "filters": [f.to_dict() for f in self.filters],
            "order_by": self.order_by,
            "result_set_id": self.result_set_id,
            "selected": list(self.selected),
            "excluded": list(self.excluded),
        }

    def memory(self) -> dict:
        return {
            "previous_queries": list(self.previous_queries),
            "preferences": dict(self.preferences),
        }

    @classmethod
    def from_payload(cls, payload: object) -> "ConversationState | None":
        """Estado guardado en el payload de un turno del asistente (o None)."""
        if not isinstance(payload, dict) or not isinstance(payload.get("state"), dict):
            return None
        raw = payload["state"]
        memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
        filters = [f for f in (StateFilter.from_dict(x) for x in raw.get("filters") or []) if f]
        return cls(
            objective=_str(raw.get("objective")),
            product=_str(raw.get("product")),
            use_case=_str(raw.get("use_case")),
            countries=[c for c in raw.get("countries") or [] if c in COUNTRIES],
            filters=filters,
            order_by=_str(raw.get("order_by")),
            result_set_id=_str(raw.get("result_set_id")),
            selected=_strs(raw.get("selected")),
            excluded=_strs(raw.get("excluded")),
            previous_queries=_strs(memory.get("previous_queries"))[-PREVIOUS_QUERIES_KEPT:],
            preferences=dict(memory.get("preferences") or {})
            if isinstance(memory.get("preferences"), dict)
            else {},
        )

    # ---- consulta ----
    def values(self) -> dict[str, Any]:
        """{campo: valor} de los filtros vigentes."""
        return {f.field: f.value for f in self.filters}

    def get(self, name: str) -> StateFilter | None:
        return next((f for f in self.filters if f.field == name), None)

    def carried(self) -> "ConversationState":
        """Copia para un turno que NO cambia la búsqueda (responde con lo ya
        mostrado): todo lo del usuario pasa a heredado; lo del sistema sigue
        siendo del sistema."""
        out = ConversationState(**{**self.__dict__})
        out.filters = [
            StateFilter(f.field, f.label, f.value, "default" if f.origin == "default" else "inherited", f.removable)
            for f in self.filters
        ]
        out.countries = list(self.countries)
        out.selected = list(self.selected)
        out.excluded = list(self.excluded)
        out.previous_queries = list(self.previous_queries)
        out.preferences = dict(self.preferences)
        return out

    def remember_query(self, text: str) -> None:
        text = " ".join((text or "").split())[:200]
        if text:
            self.previous_queries = [q for q in self.previous_queries if q != text]
            self.previous_queries.append(text)
            self.previous_queries = self.previous_queries[-PREVIOUS_QUERIES_KEPT:]

    # ---- conversión a tarea ----
    def task_dict(self) -> dict:
        """El dict que ``interpret_task`` entiende, reconstruido desde los filtros.

        ``legal_status`` cumple los tres estados: con ``exclude_defunct`` vigente
        NO se envía (el intérprete aplica su valor por defecto); sin él y sin
        situación concreta se envía ``None`` explícito (incluir todas)."""
        v = self.values()
        out: dict[str, Any] = {"kind": "sector"}
        for name in (
            "q", "sector", "province", "city", "has_phone", "min_revenue", "max_revenue",
            "min_employees", "max_employees", "min_tier", "order_by",
        ):
            if v.get(name) not in (None, ""):
                out[name] = v[name]
        if v.get("country"):
            out["countries"] = [c for c in str(v["country"]).split(",") if c]
        if v.get("product"):
            out["product"] = v["product"]
        if v.get("legal_status"):
            out["legal_status"] = v["legal_status"]
        elif not v.get("exclude_defunct"):
            out["legal_status"] = None
        return out


def _str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _strs(value: object) -> list[str]:
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []


def state_from_history(history) -> ConversationState | None:
    """Estado del último turno del asistente que lo guardó (o None)."""
    for msg in reversed(list(history or ())):
        if getattr(msg, "role", None) != "assistant":
            continue
        state = ConversationState.from_payload(getattr(msg, "payload", None))
        # Solo el ÚLTIMO turno del asistente es "lo que hay en pantalla".
        return state
    return None


def result_set_id(values: dict[str, Any]) -> str:
    """Hash estable del conjunto de resultados: mismos filtros, mismo id.
    Ignora la paginación y el origen de cada etiqueta."""
    canon = json.dumps(
        {k: values[k] for k in sorted(values)}, sort_keys=True, ensure_ascii=False, default=str
    )
    return hashlib.sha1(canon.encode("utf-8")).hexdigest()[:12]


def filters_from_filter(
    flt: EcCompanyFilter,
    *,
    origin_of: dict[str, str] | None = None,
    product_name: str | None = None,
) -> list[StateFilter]:
    """Filtros visibles del estado a partir del ``EcCompanyFilter`` ya validado.

    ``origin_of`` dice de dónde vino cada campo (user | inherited); lo que no
    figure y lo aplique el sistema (``exclude_defunct``, el orden por defecto)
    es ``default``."""
    origin_of = origin_of or {}

    def make(name: str, value: Any, *, system: bool = False) -> StateFilter:
        origin = "default" if system else origin_of.get(name, "user")
        return StateFilter(name, filter_label(name, value, product_name=product_name), value, origin, True)

    out: list[StateFilter] = []
    if flt.q:
        out.append(make("q", flt.q))
    if flt.sector:
        out.append(make("sector", flt.sector))
    if flt.countries:
        out.append(make("country", ",".join(flt.countries)))
    if flt.province:
        out.append(make("province", flt.province))
    if flt.city:
        out.append(make("city", flt.city))
    if flt.legal_status:
        out.append(make("legal_status", flt.legal_status))
    if flt.exclude_defunct:
        out.append(make("exclude_defunct", True, system=True))
    if flt.has_phone:
        out.append(make("has_phone", True))
    for name in ("min_revenue", "max_revenue", "min_employees", "max_employees"):
        value = getattr(flt, name)
        if value is not None:
            out.append(make(name, value))
    if flt.product_key:
        out.append(make("product", flt.product_key))
    if flt.min_tier:
        out.append(make("min_tier", flt.min_tier))
    out.append(
        StateFilter(
            "order_by",
            filter_label("order_by", flt.safe_order_by),
            flt.safe_order_by,
            origin_of.get("order_by", "default"),
            True,
        )
    )
    return out
