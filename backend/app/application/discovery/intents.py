"""Intenciones del chat que se reconocen SIN LLM.

Sirven a tres cosas: (1) el modo sin LLM, que arma un plan con la misma forma
que el del planificador a partir de sinónimos del catálogo y de palabras como
Perú o Ecuador; (2) las intenciones que esta iteración NO soporta (empresas
similares, responsables o contactos de nivel 2), que se reconocen antes del
LLM para responder con honestidad en vez de fingir resultados; y (3) las
preguntas que se contestan con lo ya mostrado (a quién llamar primero, qué
producto ofrecer)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ...domain.services.geography import (
    detect_cities,
    detect_countries,
    detect_provinces,
    fold,
)
from ...domain.services.product_catalog import ProductCatalog
from ...domain.services.product_detection import detect_product
from ...domain.services.sectors import match_sector
from .plan_validation import PlanNote

# --- intenciones sin soporte en la iteración 1 --------------------------------
_SIMILAR_RE = re.compile(
    r"\b(?:empresas?|compan\w+)\s+(?:similares?|parecid\w+|semejantes?)\b"
    r"|\b(?:similares?|parecid[oa]s?)\s+a\b",
)
_CONTACTS_RE = re.compile(
    r"\b(?:responsables?|decisor(?:es)?|encargad[oa]s?|contactos?\s+de\s+nivel|nivel\s*2)\b"
    r"|\b(?:identifica|encuentra|busca|dame|muestra)\w*\s+(?:a\s+los\s+|los\s+|las\s+)?"
    r"(?:gerentes?|directores?|jefes?|personas|ejecutivos)\b"
    r"|\bqui[eé]n\s+(?:es|decide|compra|toma)\b"
    r"|\bcorreo\s+de\s+(?:la|el)\s+(?:gerente|director|jefe)\b",
)

# --- preguntas que se responden con lo ya mostrado -------------------------------
_PRIORITIZE_RE = re.compile(
    r"\ba\s+cu[aá]l(?:es)?\s+(?:de\s+\w+\s+)?(?:deber[ií]a|debo|llamo|llamar|contacto|contactar|visito|ataco)"
    r"|\b(?:llamar|contactar|empezar|empiezo|comenzar)\w*\s+primero\b"
    r"|\bpor\s+cu[aá]l\w*\s+(?:empiezo|comienzo|empezar)\b"
    r"|\bprioriza\w*\b|\bpriorizaci[oó]n\b"
    r"|\bcu[aá]l(?:es)?\s+(?:es|son)\s+(?:la|las)?\s*(?:mejor|mejores|m[aá]s\s+prometedor)",
)
_RECOMMEND_RE = re.compile(
    r"\bqu[eé]\s+(?:productos?|soluci[oó]n(?:es)?|servicios?)\b.*\b(?:ofrec\w+|vend\w+|ofrezco|vendo|proponer|proponerle)\b"
    r"|\bqu[eé]\s+(?:le|les)\s+(?:ofrezco|puedo\s+ofrecer|vendo|puedo\s+vender)\b"
    r"|\bqu[eé]\s+(?:producto|soluci[oó]n)\s+(?:le|les)?\s*(?:encaja|conviene|recomiendas)\b",
)
# Vocabulario de refinamiento: arranca de los filtros del último resultado.
_REFINE_RE = re.compile(
    r"^\s*(?:de\s+(?:esas|esos|ellas|ellos|estas|estos)\b|s[oó]lo\b|solo\b|[uú]nicamente\b|"
    r"mu[eé]stra(?:me)?\s+(?:s[oó]lo|solo|[uú]nicamente)\b|filtra\w*\b|quita\w*\b|"
    r"ord[eé]na(?:las|los)?\b|ordena\b|y\s+con\b|con\s+tel[eé]fono\b|sin\s+el\s+filtro\b|"
    r"b[uú]scalas\s+(?:en\s+todo\s+el\s+pa[ií]s|fuera\s+de)\b)"
)
# "Quita el filtro de provincia", "Quita los filtros de tamaño": qué campos
# del estado quita cada frase (solo se aplican en un refinamiento).
_REMOVE_CUES: tuple[tuple[re.Pattern, tuple[str, ...]], ...] = (
    (re.compile(r"\bprovincia\b|\btodo\s+el\s+pa[ií]s\b"), ("province", "city")),
    (re.compile(r"\bciudad\b|\bfuera\s+de\b"), ("city",)),
    (re.compile(r"\btama[nñ]o\b"), ("min_revenue", "max_revenue", "min_employees", "max_employees")),
    (re.compile(r"\bnivel\b|\bafinidad\s+m[ií]nima\b"), ("min_tier",)),
    (re.compile(r"\btel[eé]fono\b"), ("has_phone",)),
    (re.compile(r"\bliquidaci[oó]n\b|\bliquidadas\b"), ("exclude_defunct",)),
    (re.compile(r"\b(?:soluci[oó]n|producto)\b"), ("product",)),
    (re.compile(r"\bsector\b"), ("sector", "q")),
)
_REMOVE_VERB = re.compile(r"^\s*(?:quita\w*|elimina\w*|borra\w*|sin\s+el\s+filtro|b[uú]scalas)\b")
_EMAIL_RE = re.compile(r"\b(?:correo|correos|email|e-mail|mail)\b")
_ANALYSIS_RE = re.compile(
    r"\bqu[eé]\s+sectores?\b|\bsectores?\s+(?:con|de)\s+(?:mayor|mejor|m[aá]s)\b|"
    r"\bc[oó]mo\s+se\s+reparten\b|\ben\s+qu[eé]\s+(?:provincia|ciudad|sector)\b|"
    r"\bcu[aá]ntas?\b.*\b(?:hay|son|tienen)\b|\bpanorama\b|\bresumen\b"
)
_COMPARE_RE = re.compile(r"\bcompar\w+\b|\bversus\b|\bvs\.?\b|\bfrente\s+a\b")
_HIGH_TIER_RE = re.compile(
    r"\balta\s+afinidad\b|\bafinidad\s+alta\b|\bmayor\s+afinidad\b|\bm[aá]s\s+afinidad\b|\bmejores?\s+candidat\w+|"
    r"\bmejores?\s+oportunidades\b|\blas\s+mejores\b|\bmayor\s+prioridad\b"
)
_MID_TIER_RE = re.compile(r"\bpotencial\b|\bcon\s+oportunidad\b")
_ORDER_CUES = (
    (re.compile(r"\bpor\s+(?:afinidad|prioridad)\b|\bm[aá]s\s+prioridad\b"), "priority"),
    (re.compile(r"\bpor\s+empleados\b|\bm[aá]s\s+empleados\b|\bpor\s+n[uú]mero\s+de\s+empleados\b"), "employees"),
    (re.compile(r"\bpor\s+(?:ventas|facturaci[oó]n|ingresos)\b"), "revenue"),
    (re.compile(r"\bpor\s+(?:nombre|orden\s+alfab[eé]tico)\b"), "name"),
)
_MIN_EMP_RE = re.compile(r"\bm[aá]s\s+de\s+(\d[\d.,]*)\s+empleados\b")
_MAX_EMP_RE = re.compile(r"\bmenos\s+de\s+(\d[\d.,]*)\s+empleados\b")
_MIN_REV_RE = re.compile(
    r"\b(?:ventas|facturaci[oó]n|ingresos)\s+(?:mayores?\s+a|de\s+m[aá]s\s+de|sobre|superiores?\s+a)\s+"
    r"(\d[\d.,]*)\s*(millones|millon|mil|k|m)?\b"
)


@dataclass(frozen=True)
class Unsupported:
    """Una intención que esta iteración no cubre, con lo que falta."""

    kind: str  # "similares" | "contactos"
    target: str | None = None  # empresa de referencia ("ETAFASHION"), si hay


def detect_unsupported(message: str) -> Unsupported | None:
    """Empresas similares y responsables/contactos de nivel 2: se reconocen
    antes del planificador para no fingir resultados que no existen."""
    text = fold(message)
    if not text:
        return None
    if _SIMILAR_RE.search(text):
        raw = re.search(
            r"(?i)(?:similares?|parecid[oa]s?|semejantes?)\s+(?:a\s+|al\s+)?(?P<t>.+?)\s*[?.!]*\s*$",
            message.strip(),
        )
        target = raw.group("t").strip(" «»\"'“”") if raw else None
        return Unsupported("similares", target[:120] if target else None)
    if _CONTACTS_RE.search(text):
        return Unsupported("contactos")
    return None


def is_prioritization(message: str) -> bool:
    return bool(_PRIORITIZE_RE.search(fold(message)))


def is_recommendation(message: str) -> bool:
    return bool(_RECOMMEND_RE.search(fold(message)))


def mentions_email(message: str) -> bool:
    return bool(_EMAIL_RE.search(fold(message)))


EMAIL_GAP_NOTE = PlanNote(
    "email",
    "El catálogo aún no trae correo corporativo, así que no puedo filtrar por correo: apliqué solo el resto.",
)


def _number(text: str, unit: str | None) -> float | None:
    try:
        n = float(text.replace(".", "").replace(",", ".")) if text.count(".") > 1 or "," in text else float(text)
    except ValueError:
        return None
    mult = {"millones": 1e6, "millon": 1e6, "m": 1e6, "mil": 1e3, "k": 1e3}.get(unit or "", 1)
    return n * mult


def heuristic_plan(
    message: str,
    *,
    has_prior_results: bool,
    catalog: ProductCatalog | None,
    max_tasks: int = 3,
) -> dict | None:
    """Plan con la forma del planificador, armado sin LLM; None si el mensaje
    no dice nada que sepamos leer (entonces rige el comportamiento clásico: el
    mensaje entero es la búsqueda)."""
    raw = " ".join((message or "").split())
    text = fold(raw)
    if not text:
        return None
    mention = detect_product(raw, catalog)
    countries = detect_countries(raw)
    cities = detect_cities(raw)
    provinces = detect_provinces(raw)
    refine = has_prior_results and bool(_REFINE_RE.search(text))
    analysis = bool(_ANALYSIS_RE.search(text))
    compare = bool(_COMPARE_RE.search(text))
    # Qué dispara el plan sin LLM. Una ciudad o una provincia SOLAS no lo
    # disparan (el texto entero sigue siendo la búsqueda, como siempre): sí
    # cuando hay producto, país, ciudades de AMBOS países, un refinamiento o
    # una pregunta de análisis.
    two_countries = len({c for _, c in cities}) > 1
    if not (mention or countries or two_countries or refine or analysis):
        return None

    # El sector se busca en lo que NO es el producto/caso de uso ("cobranzas"
    # de "automatizar cobranzas" no es el sector Cobranza).
    sector_text = text
    if mention:
        for phrase in sorted(mention.matched, key=len, reverse=True):
            sector_text = sector_text.replace(phrase, " ")
    sector = match_sector(sector_text)

    base: dict = {"kind": "sector"}
    if sector is not None:
        base["sector"] = sector.key
    if mention:
        base["product"] = mention.product_key
    if provinces:
        base["province"] = provinces[0]
    for pattern, order in _ORDER_CUES:
        if pattern.search(text):
            base["order_by"] = order
            break
    if _HIGH_TIER_RE.search(text):
        base["min_tier"] = "alta"
    elif mention and _MID_TIER_RE.search(text):
        base["min_tier"] = "media"
    if re.search(r"\btel[eé]fono\b|\btelefonic", text) and not re.search(r"\bsin\s+tel[eé]fono\b", text):
        base["has_phone"] = True
    if (m := _MIN_EMP_RE.search(text)) and (n := _number(m.group(1), None)) is not None:
        base["min_employees"] = int(n)
    if (m := _MAX_EMP_RE.search(text)) and (n := _number(m.group(1), None)) is not None:
        base["max_employees"] = int(n)
    if (m := _MIN_REV_RE.search(text)) and (n := _number(m.group(1), m.group(2))) is not None:
        base["min_revenue"] = n
    searching = not (analysis or (compare and len(countries) > 1))
    if base.get("sector") is None and not mention and not refine and searching:
        # Sin sector ni producto el texto es la búsqueda, pero sin las palabras
        # de lugar ni el relleno ("empresas en Perú" no busca esa frase).
        residual = _residual(text, [*countries_words(raw), *[c for c, _ in cities], *provinces])
        if residual:
            base["q"] = raw[:200]

    if refine and _REMOVE_VERB.search(text):
        remove: list[str] = []
        for pattern, fields in _REMOVE_CUES:
            if pattern.search(text):
                remove.extend(f for f in fields if f not in remove)
        if remove:
            base["remove"] = remove
            # "Quita el filtro de provincia" no pide filtrar por ninguna: lo que
            # el mensaje nombra entre paréntesis es el valor que se quita.
            for name in remove:
                base.pop(name, None)

    # --- países / ciudades -> tareas ---
    pairs = [(c, country) for c, country in cities]
    by_country: dict[str, list[str]] = {}
    for city, country in pairs:
        by_country.setdefault(country, []).append(city)
    for code in countries:
        by_country.setdefault(code, [])

    tasks: list[dict] = []
    plan_type = "refinamiento" if refine else "busqueda_producto" if mention else (
        "busqueda_industria" if sector else "busqueda_empresa"
    )
    mode = "buscar"
    if analysis and not refine:
        plan_type = "analisis_mercado"
        mode = "consultar"
    if compare and len(by_country) > 1:
        plan_type = "comparar_paises"
        mode = "consultar"
    if len(by_country) > 1:
        for code, city_list in list(by_country.items())[:max_tasks]:
            task = {**base, "countries": [code]}
            if len(city_list) == 1 and not provinces:
                task["city"] = city_list[0].title()
            if mode == "consultar":
                task["kind"] = "analisis"
            task["label"] = _label(task, code)
            tasks.append(task)
    else:
        task = dict(base)
        if by_country:
            code, city_list = next(iter(by_country.items()))
            task["countries"] = [code]
            if len(city_list) == 1 and not provinces:
                task["city"] = city_list[0].title()
        if mode == "consultar":
            task["kind"] = "analisis"
        if task.get("kind") == "analisis" or task.get("sector") or task.get("product") or refine:
            task["label"] = _label(task, (task.get("countries") or [""])[0])
        tasks.append(task)
    plan: dict = {
        "mode": mode,
        "intent": raw[:200],
        "title": raw[:60],
        "intent_type": plan_type,
        "tasks": tasks,
    }
    if mention:
        plan["product"] = mention.product_key
        if mention.use_case:
            plan["use_case"] = mention.use_case
    return plan


_FILLER = frozenset(
    "busca buscar encuentra encuentrame dame muestra muestrame quiero necesito empresas empresa "
    "compañias companias compania de del la las el los en y o a con para que me un una por "
    "ecuador peru lima quito todas todos".split()
)


def countries_words(text: str) -> list[str]:
    return ["ecuador", "peru"]


def _residual(text: str, geo: list[str]) -> list[str]:
    drop = set(_FILLER)
    for g in geo:
        drop.update(fold(g).split())
    return [t for t in re.findall(r"[a-z0-9]+", text) if t not in drop]


def _label(task: dict, country: str) -> str:
    bits = []
    if task.get("product"):
        bits.append(task["product"].replace("_", " "))
    if task.get("sector"):
        bits.append(str(task["sector"]).replace("_", " "))
    if task.get("city"):
        bits.append(str(task["city"]))
    if country:
        bits.append(country)
    return (" · ".join(bits) or "búsqueda")[:80]
