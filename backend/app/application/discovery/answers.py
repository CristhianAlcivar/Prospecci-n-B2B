"""Textos deterministas del chat de descubrimiento (sin LLM).

Todo sale de datos ya calculados: filas guardadas del turno anterior,
``ProductScore`` y el catálogo de productos. Son el respaldo cuando no hay LLM
o este falla, y la base factual (``facts``) desde la que el redactor puede
escribir cuando sí lo hay."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from ...domain.services.product_catalog import ProductCatalog
from .intents import Unsupported

PHONE_ONLY_NOTE = "teléfono corporativo del registro"


def row_score(row: dict) -> dict | None:
    """Puntuación con la que se ordena una fila guardada: la del producto activo
    si la hay y, si no, la de su mejor producto."""
    return row.get("product_score") or row.get("best_product")


def has_dialable_phone(row: dict) -> bool:
    phone = row.get("phone")
    return isinstance(phone, str) and phone.startswith("+")


def rank_rows(rows: Sequence[dict]) -> list[dict]:
    """Filas por prioridad descendente (a igual prioridad, primero la que tiene
    teléfono marcable); las que no tienen puntuación van al final."""
    def key(r: dict):
        sc = row_score(r)
        return (-(sc["priority"] if sc else -1), 0 if has_dialable_phone(r) else 1, str(r.get("name")))

    return sorted((r for r in rows if isinstance(r, dict)), key=key)


def company_line(row: dict) -> str:
    sc = row_score(row)
    bits = []
    if sc:
        bits.append(
            f"prioridad {sc['priority']}, afinidad {sc['affinity']}/100 con {sc['product_name']} "
            f"(nivel {sc['tier']}, confianza {sc['confidence']})"
        )
    else:
        bits.append("sin puntuación calculada")
    bits.append(f"tel. {row['phone']}" if has_dialable_phone(row) else "sin teléfono marcable")
    return f"{row.get('name', 's/d')} (RUC {row.get('ruc', 's/d')}): " + "; ".join(bits)


def prioritize_answer(rows: Sequence[dict]) -> str:
    ranked = rank_rows(rows)
    if not ranked:
        return (
            "Todavía no hay empresas en pantalla para priorizar. Pídeme una búsqueda "
            "(por ejemplo «¿a qué empresas de Ecuador puedo vender agentes de IA?») y "
            "te digo a cuáles investigar primero."
        )
    top = ranked[:3]
    text = "Empieza por: " + " · ".join(f"{i}) {company_line(r)}" for i, r in enumerate(top, start=1)) + "."
    if not any(row_score(r) for r in top):
        return text + " Aún no tengo puntuación para estas empresas; ordénalas por ventas o empleados."
    text += (
        " La afinidad es una estimación a partir de datos del registro, no una probabilidad de cierre."
    )
    if not any(has_dialable_phone(r) for r in top):
        text += " Ninguna tiene teléfono marcable en el registro: habrá que conseguir el contacto."
    return text


def recommend_answer(rows: Sequence[dict], catalog: ProductCatalog | None) -> str:
    rows = [r for r in rows if isinstance(r, dict)]
    scored = [r["best_product"] for r in rows if r.get("best_product")]
    if not rows or not scored:
        return (
            "Aún no hay empresas con puntuación en pantalla para recomendar una solución. "
            "Haz una búsqueda y te digo cuál de las soluciones de SETEINFO encaja mejor."
        )
    tally = Counter(b["product_key"] for b in scored)
    names = {b["product_key"]: b["product_name"] for b in scored}
    avg = {
        k: round(sum(b["affinity"] for b in scored if b["product_key"] == k) / n)
        for k, n in tally.items()
    }
    ordered = sorted(tally, key=lambda k: (-tally[k], -avg[k], k))
    first = ordered[0]
    text = (
        f"De las {len(rows)} empresas que ves, la solución con mayor afinidad es {names[first]} "
        f"(la mejor opción en {tally[first]}; afinidad media {avg[first]}/100)."
    )
    if len(ordered) > 1:
        second = ordered[1]
        text += f" Le sigue {names[second]} (en {tally[second]})."
    spec = catalog.products.get(first) if catalog else None
    if spec is not None and spec.use_cases:
        text += " Casos de uso para abrir la conversación: " + ", ".join(u.name for u in spec.use_cases[:3]) + "."
    text += " Es afinidad estimada con datos del registro, no probabilidad de cierre; falta validar la necesidad real con cada empresa."
    return text


def explanation_text(name: str, ruc: str, sc: dict) -> str:
    """Por qué una empresa tiene esa afinidad: factores, datos disponibles y
    faltantes, confianza y el descargo de responsabilidad del modelo."""
    parts = [
        f"{name} (RUC {ruc}) tiene afinidad {sc['affinity']}/100 con {sc['product_name']} "
        f"y prioridad {sc['priority']} (nivel {sc['tier']}, confianza {sc['confidence']})."
    ]
    if sc.get("factors"):
        parts.append(
            "Por qué: "
            + "; ".join(f"{f['label']}: {f['detail']} ({f['points']:+d} pts)" for f in sc["factors"][:6])
            + "."
        )
    cap = sc.get("economic_capacity")
    parts.append(
        "Componentes: capacidad económica "
        + (f"{cap}/100" if cap is not None else "desconocida")
        + f", contactabilidad {sc['contactability']}/100, calidad de datos {sc['data_quality']}/100."
    )
    if sc.get("available"):
        parts.append("Datos disponibles: " + ", ".join(sc["available"]) + ".")
    if sc.get("missing"):
        parts.append("Datos que faltan: " + ", ".join(sc["missing"]) + ".")
    if sc.get("needs_validation"):
        parts.append("Por validar con la empresa: " + ", ".join(sc["needs_validation"]) + ".")
    if sc.get("disclaimer"):
        parts.append(sc["disclaimer"])
    return " ".join(parts)


def unsupported_answer(
    u: Unsupported, *, catalog: ProductCatalog | None, product: str | None
) -> tuple[str, list[str]]:
    """Qué falta, dicho sin rodeos, y acciones que SÍ se pueden ejecutar."""
    spec = catalog.products.get(product) if catalog and product else None
    if u.kind == "similares":
        who = f" a {u.target}" if u.target else ""
        text = (
            f"Todavía no puedo buscar empresas similares{who}: en esta versión no hay un modelo de "
            "similitud entre empresas, y prefiero no inventar un parecido. Lo que sí puedo hacer es "
            + (f"buscar la empresa {u.target} en el registro, " if u.target else "buscarla por nombre o RUC en el registro, ")
            + "filtrar por su sector, su provincia o su tamaño, o priorizar por afinidad con una solución."
        )
        chips = []
        if u.target:
            chips.append(f"Busca la empresa {u.target}")
        chips.append(
            f"¿A qué empresas puedo vender {spec.name}?" if spec else "¿A qué empresas de Ecuador puedo vender agentes de IA?"
        )
        return text, chips
    titles = ", ".join((spec.titles if spec else [])[:4])
    text = (
        "Todavía no identifico responsables ni contactos de nivel 2 (nombres y cargos de personas): "
        "el catálogo solo trae el teléfono corporativo de la empresa, y no invento personas."
    )
    if titles:
        text += f" Para {spec.name} los cargos que suele convenir buscar son: {titles}."
    text += (
        " Lo que sí puedo hacer es filtrar las empresas que tengan teléfono corporativo, "
        "o investigar una empresa concreta para preparar su ficha de venta."
    )
    return text, ["Solo las que tengan teléfono", "¿A cuáles llamo primero y por qué?"]


# Chips del respaldo: acciones que siempre se pueden ejecutar.
FALLBACK_SUGGESTIONS = [
    "¿A qué empresas de Ecuador puedo vender agentes de IA?",
    "¿A cuáles llamo primero y por qué?",
]


def fallback_answer(rows: Sequence[dict]) -> str:
    """Respuesta de último recurso: nunca una burbuja vacía ni un «no pude».

    Si hay empresas en pantalla responde con ellas (lo más útil que se sabe
    con certeza); si no, dice qué puede hacer el chat y cómo pedirlo."""
    ranked = rank_rows(rows)
    if ranked:
        top = ranked[:3]
        return (
            f"Con lo que tienes en pantalla ({len(ranked)} empresa(s)), lo más relevante es: "
            + " · ".join(f"{i}) {company_line(r)}" for i, r in enumerate(top, start=1))
            + ". Si tu pregunta era otra, reformúlala con el sector, la provincia, el tamaño "
            "o el nombre/RUC de la empresa y la consulto en el registro."
        )
    return (
        "Puedo ayudarte a encontrar y priorizar empresas del registro: buscar por sector, "
        "provincia, tamaño o ventas; buscar una empresa por nombre o RUC; explicar su afinidad "
        "con una solución; o investigarla para preparar la llamada de venta. Por ejemplo: "
        "«¿A qué empresas de Ecuador puedo vender agentes de IA?» o «Investiga a <empresa> para venta»."
    )
