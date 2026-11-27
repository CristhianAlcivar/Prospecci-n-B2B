"""``patch`` determinista de la UI: cambia el estado de la última búsqueda sin
pasar por el planificador (set, remove, select, deselect y offset).

Los campos admitidos son los del contrato (más ``exclude_defunct``, la etiqueta
"Sin empresas en liquidación" que el propio estado publica como eliminable);
cualquier otro, o un valor inválido, es un ``ValidationError`` (422)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..errors import ValidationError
from ...domain.services.geography import COUNTRIES, normalize_country, normalize_province
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.sectors import get_sector, match_sector
from .conversation_state import PATCH_FIELDS, ConversationState, StateFilter, field_name
from .plan_validation import (
    MAX_EMPLOYEES,
    MAX_OFFSET,
    MAX_REVENUE_USD,
    ORDER_WHITELIST,
    TIERS,
    to_number,
)

_RUC_RE = re.compile(r"^\d{11}$|^\d{13}$")
_MAX_SELECTION = 500


@dataclass(frozen=True)
class StatePatch:
    set: dict[str, Any] = field(default_factory=dict)
    remove: tuple[str, ...] = ()
    select: tuple[str, ...] = ()
    deselect: tuple[str, ...] = ()
    offset: int | None = None

    @property
    def changes_filters(self) -> bool:
        return bool(self.set or self.remove)

    @property
    def empty(self) -> bool:
        return not (self.set or self.remove or self.select or self.deselect or self.offset is not None)


def parse_patch(raw: object) -> StatePatch:
    """Valida la forma del ``patch`` y los nombres de campo (422 si no cuadra)."""
    if raw is None:
        return StatePatch()
    if isinstance(raw, StatePatch):
        return raw
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump(exclude_none=True)
    if not isinstance(raw, dict):
        raise ValidationError("patch debe ser un objeto")
    unknown = sorted(set(raw) - {"set", "remove", "select", "deselect", "offset"})
    if unknown:
        raise ValidationError("patch con claves desconocidas: " + ", ".join(unknown))
    to_set = raw.get("set") or {}
    if not isinstance(to_set, dict):
        raise ValidationError("patch.set debe ser un objeto")
    remove = raw.get("remove") or []
    if not isinstance(remove, (list, tuple)):
        raise ValidationError("patch.remove debe ser una lista")
    bad = sorted({str(k) for k in to_set} - PATCH_FIELDS) + sorted(
        {str(k) for k in remove} - PATCH_FIELDS
    )
    if bad:
        raise ValidationError(
            "Campo no admitido en patch: " + ", ".join(dict.fromkeys(bad))
            + ". Admitidos: " + ", ".join(sorted(PATCH_FIELDS))
        )
    offset = raw.get("offset")
    if offset is not None:
        num = to_number(offset)
        if num is None or num < 0 or num > MAX_OFFSET or num != int(num):
            raise ValidationError("patch.offset debe ser un entero mayor o igual que 0")
        offset = int(num)
    return StatePatch(
        set=dict(to_set),
        remove=tuple(str(k) for k in remove),
        select=_rucs(raw.get("select"), "select"),
        deselect=_rucs(raw.get("deselect"), "deselect"),
        offset=offset,
    )


def _rucs(value: object, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValidationError(f"patch.{name} debe ser una lista de RUC")
    out = []
    for item in value[:_MAX_SELECTION]:
        text = str(item).strip()
        if not _RUC_RE.match(text):
            raise ValidationError(f"patch.{name}: «{text[:20]}» no es un RUC válido")
        out.append(text)
    return tuple(dict.fromkeys(out))


def describe_patch(patch: StatePatch, *, product_names: dict[str, str] | None = None) -> str:
    """Contenido legible del turno del usuario ("Quitar filtro: ventas mínimas")."""
    parts: list[str] = []
    for name in patch.remove:
        parts.append(f"Quitar filtro: {field_name(name).lower()}")
    for name, value in patch.set.items():
        shown = value
        if name == "product" and product_names:
            shown = product_names.get(str(value), value)
        if name == "has_phone" or name == "exclude_defunct":
            parts.append(f"Aplicar filtro: {field_name(name).lower()}")
        elif name == "order_by":
            parts.append(f"Ordenar por {shown}")
        else:
            parts.append(f"Cambiar filtro: {field_name(name).lower()} = {shown}")
    if patch.select:
        parts.append(f"Seleccionar {len(patch.select)} empresa(s)")
    if patch.deselect:
        parts.append(f"Quitar {len(patch.deselect)} empresa(s) de la selección")
    if patch.offset is not None and not (patch.set or patch.remove):
        parts.append(f"Ir a la página que empieza en el resultado {patch.offset + 1}")
    return "; ".join(parts) or "Actualizar búsqueda"


@dataclass
class PatchedTask:
    """Resultado de aplicar el parche: la tarea a ejecutar y qué quedó seleccionado."""

    task: dict
    origin_of: dict[str, str]
    selected: list[str]
    excluded: list[str]
    product: str | None
    use_case: str | None
    set_fields: frozenset[str]


def _value(name: str, raw: Any, catalog: ProductCatalog | None) -> Any:
    """Valor saneado de un campo de ``patch.set`` (422 si es inválido)."""

    def bad(why: str) -> ValidationError:
        return ValidationError(f"{field_name(name)}: {why}")

    if name in ("min_revenue", "max_revenue", "min_employees", "max_employees"):
        num = to_number(raw)
        cap = MAX_REVENUE_USD if "revenue" in name else MAX_EMPLOYEES
        if num is None or num < 0 or num > cap:
            raise bad("debe ser un número entre 0 y " + f"{cap:,.0f}")
        return int(round(num)) if "employees" in name else num
    if name in ("has_phone", "exclude_defunct"):
        if raw is True or str(raw).strip().lower() == "true":
            return True
        if raw is False or str(raw).strip().lower() == "false" or raw is None:
            return None
        raise bad("debe ser verdadero o falso")
    text = " ".join(str(raw).split()) if raw is not None and not isinstance(raw, (dict, list)) else ""
    if not text:
        return None  # vaciar un campo = quitarlo
    if name == "province":
        canon = normalize_province(text)
        if canon is None:
            raise bad("no es una de las 24 provincias de Ecuador")
        return canon
    if name == "country":
        codes = [normalize_country(p) for p in text.replace(";", ",").split(",") if p.strip()]
        if not codes or any(c is None for c in codes) or any(c not in COUNTRIES for c in codes):
            raise bad("debe ser EC, PE o EC,PE")
        return ",".join(dict.fromkeys(codes))
    if name == "product":
        if catalog is None or text not in catalog.products:
            raise bad("producto desconocido")
        return text
    if name == "min_tier":
        if text.lower() not in TIERS:
            raise bad("debe ser alta o media")
        return text.lower()
    if name == "order_by":
        if text.lower() not in ORDER_WHITELIST:
            raise bad("orden no admitido")
        return text.lower()
    if name == "sector":
        sector = get_sector(text) or match_sector(text)
        if sector is None:
            raise bad("sector desconocido (usa una clave del catálogo, p. ej. banca)")
        return sector.key
    if name == "legal_status":
        return text.upper()[:60]
    return text[:200]  # q, city


def apply_patch(
    state: ConversationState | None,
    patch: StatePatch,
    *,
    catalog: ProductCatalog | None,
    context: dict | None = None,
) -> PatchedTask:
    """Aplica ``set``/``remove``/``select``/``deselect`` al estado previo (o a
    uno vacío en un hilo nuevo) y devuelve la tarea a ejecutar. Lo que el parche
    no toca se conserva; lo tocado pasa a origen ``user``."""
    base = state or ConversationState()
    values = dict(base.values())
    origins = {f.field: ("default" if f.origin == "default" else "inherited") for f in base.filters}
    if state is None:
        # Hilo nuevo: parte de lo que toda búsqueda del chat aplica por defecto.
        values["exclude_defunct"] = True
        origins["exclude_defunct"] = "default"
    product = base.product
    use_case = base.use_case
    ctx = dict(context or {})
    if ctx.get("countries"):
        values["country"] = ",".join(ctx["countries"])
        origins["country"] = "user"
    if ctx.get("product") and ctx["product"] != values.get("product"):
        values["product"] = ctx["product"]
        origins["product"] = "user"

    touched: set[str] = set()
    for name in patch.remove:
        values.pop(name, None)
        origins.pop(name, None)
        touched.add(name)
    for name, raw in patch.set.items():
        val = _value(name, raw, catalog)
        touched.add(name)
        if val is None:
            values.pop(name, None)
            origins.pop(name, None)
            continue
        values[name] = val
        origins[name] = "user"
        if name == "legal_status":
            values.pop("exclude_defunct", None)
        if name == "exclude_defunct":
            values.pop("legal_status", None)
    if "legal_status" in touched and "legal_status" not in values and "exclude_defunct" not in touched:
        values["exclude_defunct"] = True  # sin situación concreta, vuelve el valor por defecto
        origins["exclude_defunct"] = "default"
    if "product" in touched:
        product = values.get("product")
        use_case = None
    elif values.get("product"):
        product = values["product"]
    else:
        product = None
    task = _task_from_values(values)
    selected = [r for r in base.selected if r not in patch.deselect]
    selected += [r for r in patch.select if r not in selected]
    return PatchedTask(
        task=task,
        origin_of=dict(origins),
        selected=selected[:_MAX_SELECTION],
        excluded=list(base.excluded),
        product=product,
        use_case=use_case,
        set_fields=frozenset(touched),
    )


def _task_from_values(values: dict) -> dict:
    """{campo del estado: valor} → dict de tarea (ver ``ConversationState.task_dict``)."""
    tmp = ConversationState()
    tmp.filters = [StateFilter(k, "", v) for k, v in values.items()]
    return tmp.task_dict()
