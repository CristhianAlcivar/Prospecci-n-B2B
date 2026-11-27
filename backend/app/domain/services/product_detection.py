"""Detección determinista (sin LLM) del producto y del caso de uso que nombra
un mensaje, a partir de los nombres y sinónimos del catálogo (products.yaml).

Es lo que mantiene vivo el chat sin LLM ("¿a qué empresas de Ecuador puedo
vender agentes de IA?") y el respaldo de un planificador que olvidó el
producto. Las reglas comerciales (pesos, sectores) NO viven aquí: solo se
reconocen palabras.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .geography import fold
from .product_catalog import ProductCatalog


@dataclass(frozen=True)
class ProductMention:
    product_key: str
    use_case: str | None
    # Frases del mensaje que provocaron la detección (para quitarlas del texto
    # antes de buscar un sector en lo que queda).
    matched: tuple[str, ...]


def _phrases(catalog: ProductCatalog) -> list[tuple[str, str, str | None]]:
    """(frase normalizada, clave de producto, caso de uso|None), larga primero."""
    out: list[tuple[str, str, str | None]] = []
    for key, spec in catalog.products.items():
        names = {fold(spec.name), fold(key.replace("_", " "))}
        names.update(fold(s) for s in spec.synonyms)
        out.extend((n, key, None) for n in names if n)
        for uc in spec.use_cases:
            out.extend((fold(s), key, uc.key) for s in uc.synonyms if fold(s))
    return sorted(out, key=lambda t: -len(t[0]))


def detect_product(text: object, catalog: ProductCatalog | None) -> ProductMention | None:
    """El producto (y caso de uso) que el texto pide, o None.

    Gana la frase más larga; un caso de uso ("automatizar cobranzas") implica
    su producto. Un nombre de producto solo cuenta como palabra completa."""
    if catalog is None:
        return None
    blob = fold(text)
    if not blob:
        return None
    best: tuple[str, str | None, str] | None = None
    matched: list[str] = []
    for phrase, key, uc in _phrases(catalog):
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", blob):
            matched.append(phrase)
            if best is None:
                best = (key, uc, phrase)
            elif best[0] == key and best[1] is None and uc is not None:
                best = (key, uc, best[2])  # el mismo producto con su caso de uso
    if best is None:
        return None
    return ProductMention(product_key=best[0], use_case=best[1], matched=tuple(matched))


def resolve_product(value: object, catalog: ProductCatalog | None) -> str | None:
    """Clave de producto válida a partir de una clave o de su nombre; None si no es."""
    if catalog is None or value is None:
        return None
    raw = str(value).strip()
    if raw in catalog.products:
        return raw
    mention = detect_product(raw, catalog)
    return mention.product_key if mention else None


def product_prompt_catalogue(catalog: ProductCatalog | None) -> str:
    """Los productos como texto de prompt: clave, nombre y casos de uso. Las
    reglas comerciales (sectores, pesos) no se escriben aquí."""
    if catalog is None:
        return "(sin catálogo de productos)"
    lines = []
    for key, spec in catalog.products.items():
        ucs = ", ".join(f"{u.key} ({u.name})" for u in spec.use_cases) or "—"
        lines.append(f'- "{key}": {spec.name}. Casos de uso: {ucs}')
    return "\n".join(lines)
