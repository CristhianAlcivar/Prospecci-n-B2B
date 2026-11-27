"""Conversational search over Ecuador's company registry (SuperCías).

The user asks in plain language ("BPOs en Pichincha con ventas sobre 1M y más
de 50 empleados"); the LLM turns that into an ``EcCompanyFilter``; we query the
catalogue and return a focused answer + the matching companies — instead of
scattering the data across pages. Offline-safe: with no/again non-JSON LLM the
whole message becomes the free-text query so it still returns something useful.

Two distinct intents are supported (the prompt makes the LLM pick one):
- "sector": the user wants a TYPE of company → translate to Spanish CIIU-style
  keywords ("call center" → "centros de llamadas").
- "empresa": the user names ONE specific company (proper name or 13-digit RUC)
  → the query must be kept VERBATIM. Early versions translated everything to
  sector keywords, so "TRANSFERUNION S.A." became activity words and the
  actual company never showed up.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from ..llm_json import extract_json_object
from ..ports.llm import LLMPort
from ...domain.entities.ec_company import EcCompany
from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ...domain.services.sectors import get_sector, match_sector

logger = logging.getLogger("prospeccion.company_chat")

_SYSTEM = (
    "Eres un asistente de prospección B2B en Ecuador. Respondes SIEMPRE con "
    "JSON válido y nada más."
)

_PROMPT = """Convierte la consulta del usuario en filtros de búsqueda sobre el \
registro oficial de compañías de Ecuador (SuperCías). Primero decide cuál de \
estas DOS intenciones tiene la consulta:

1. "sector": el usuario busca un TIPO de empresa (actividad o industria). La \
actividad económica y los nombres están EN ESPAÑOL (clasificación CIIU de \
Ecuador), así que el campo "q" debe ir en español, nunca en inglés. Traduce el \
sector a la(s) palabra(s) que aparecerían en el texto oficial, por ejemplo:
- call center / BPO / contact center → "centros de llamadas"
- software / IT / tecnología → "informática"
- fintech / financiera → "financieras"
- logística / courier → "transporte"
- agroindustria banano → "banano"
Usa 1-3 palabras clave (raíces singulares cuando puedas).

2. "empresa": el usuario busca UNA empresa concreta por su nombre propio o su \
RUC. En este caso "q" lleva el nombre o el RUC LITERAL, copiado tal cual de la \
consulta (NO lo traduzcas a palabras de sector, no quites sufijos como "S.A." \
o "CIA. LTDA.") y NO inventes filtros de actividad, ventas o empleados que el \
usuario no pidió. Un RUC de Ecuador son 13 dígitos y va en "q" tal cual.

Ejemplos:
- "call centers grandes en Guayas" → {{"kind":"sector","q":"centros de llamadas","province":"Guayas"}}
- "software en Quito con teléfono" → {{"kind":"sector","q":"informática","city":"Quito","has_phone":true}}
- "call centers, incluye las liquidadas" → {{"kind":"sector","q":"centros de llamadas","legal_status":null}}
- "empresas inactivas en Guayas" → {{"kind":"sector","q":null,"province":"Guayas","legal_status":"INACTIVA"}}
- "las empresas que más necesiten un contact center" → {{"kind":"sector","q":null,"order_by":"genesys_score"}}
- "busca TRANSFERUNION S.A." → {{"kind":"empresa","q":"TRANSFERUNION S.A.","legal_status":null}}
- "banco pichincha" → {{"kind":"empresa","q":"banco pichincha","legal_status":null}}
- "1790010937001" → {{"kind":"empresa","q":"1790010937001","legal_status":null}}

Devuelve SOLO este JSON:
{{
  "kind": "empresa si busca una compañía concreta por nombre o RUC; sector en caso contrario",
  "q": "sector: palabra(s) clave EN ESPAÑOL de la actividad. empresa: el nombre o RUC copiado tal cual. null si no aplica",
  "province": "provincia de Ecuador (Pichincha, Guayas, Azuay, Manabí…) SOLO si el usuario la dice, o null",
  "city": "ciudad o cantón SOLO si el usuario lo nombra ('en Quito' => Quito). NO deduzcas la provincia a partir de la ciudad: province va aparte y solo si la dice. null si no aplica",
  "legal_status": "NO incluyas este campo salvo que el usuario nombre la situación legal: por defecto la búsqueda ya excluye a las empresas disueltas/liquidadas/inactivas conocidas sin ocultar a las de situación desconocida. Si el usuario nombra una situación concreta ('inactivas' => 'INACTIVA'), ponla tal cual (filtro exacto). Pon null explícito SOLO si pide incluir todas las situaciones ('incluye las liquidadas'). En empresa: SIEMPRE null (una compañía concreta debe aparecer aunque esté liquidada)",
  "has_phone": "true SOLO si el usuario pide empresas con teléfono; null en caso contrario",
  "min_revenue": "facturación anual mínima en USD como número entero, o null (p.ej. 'más de 1 millón' => 1000000)",
  "max_revenue": "facturación anual máxima en USD o null",
  "min_employees": "número mínimo de empleados o null",
  "max_employees": "número máximo de empleados o null",
  "order_by": "uno de: revenue | employees | net_profit | assets | name | genesys_score (por defecto revenue; usa genesys_score cuando pida las que más necesiten o mejor encajen con un contact center)",
  "intent": "una frase corta en español de lo que entendiste"
}}

Consulta del usuario:
{message}"""

# Mirror of the repository's _ORDERABLE set: genesys_score lets the chat rank
# by contact-center fit ("las que más necesiten contact center") and assets
# ranks banks/insurers whose size lives in the balance sheet, not in revenue.
# "priority" ranks by the active product's score (iteración 1).
_VALID_ORDER = {
    "revenue", "employees", "net_profit", "assets", "name", "genesys_score", "priority",
}

# An Ecuadorian RUC is exactly 13 digits. \b keeps us from matching a slice of
# a longer number (e.g. a phone with country code pasted in).
_RUC_RE = re.compile(r"\b(\d{13})\b")

# Filler words that commonly wrap a bare RUC ("busca el ruc 1790010937001").
# If after removing the RUC and these words nothing meaningful remains, the
# message IS the RUC — see extract_lone_ruc.
_RUC_FILLER_RE = re.compile(
    r"(?i)\b(ruc|busca(?:r|me)?|encuentra|dame|muestra(?:me)?|la|el|de|del|"
    r"con|por|numero|número|empresa|compania|companía|compañia|compañía)\b"
)


def extract_lone_ruc(message: str) -> str | None:
    """Return the RUC when the message is (almost) nothing but a 13-digit RUC.

    Deterministic guard that runs BEFORE the LLM: an exact identifier cannot
    be improved by a language model, and in practice the model sometimes
    rewrote it into sector keywords, making the company unfindable. Tolerates
    filler like "busca el ruc …" but bails out if any other substantive text
    remains (then the LLM should interpret the whole sentence).
    """
    m = _RUC_RE.search(message)
    if not m:
        return None
    leftover = _RUC_FILLER_RE.sub(" ", _RUC_RE.sub(" ", message, count=1))
    # Strip punctuation/whitespace; whatever survives is substantive text.
    leftover = re.sub(r"[\W_]+", "", leftover, flags=re.UNICODE)
    return m.group(1) if len(leftover) <= 2 else None


@dataclass
class ChatSearchResult:
    answer: str
    intent: str
    filter: EcCompanyFilter
    results: list[EcCompany]
    total: int
    # True when the user asked for ONE specific company (name or RUC) instead
    # of a sector — lets the answer read "Encontré ACME S.A. …" naturally.
    lookup: bool = False


def _num(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def format_money(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 1_000_000:
        return f"US$ {value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"US$ {value / 1_000:.0f}K"
    return f"US$ {value:.0f}"


class CompanySearchChat:
    def __init__(self, llm: LLMPort, repo, *, max_results: int = 20) -> None:
        self._llm = llm
        self._repo = repo
        self._max = max_results

    def execute(self, message: str) -> ChatSearchResult:
        message = (message or "").strip()
        # Deterministic shortcut: a bare 13-digit RUC needs no interpretation,
        # so we never risk the LLM mangling it (offline mode also benefits).
        ruc = extract_lone_ruc(message)
        if ruc is not None:
            # Exact-identifier lookup: deliberately NO legal_status filter —
            # whoever pastes a RUC wants THAT company found even if it is
            # already in dissolution/liquidation (the UI shows its situation).
            flt = EcCompanyFilter(q=ruc, limit=self._max)
            return self._run(flt, intent=f"Buscar la empresa con RUC {ruc}", lookup=True)
        data = self._ask_llm(message)
        flt, lookup = interpret_task(data, message, max_results=self._max)
        intent = ""
        if data:
            intent = str(data.get("intent") or "").strip()[:200]
        return self._run(flt, intent=intent, lookup=lookup)

    def _run(self, flt: EcCompanyFilter, *, intent: str, lookup: bool) -> ChatSearchResult:
        results = self._repo.list(flt)
        total = self._repo.count(flt)
        answer = summarize_results(intent, flt, results, total, lookup=lookup)
        return ChatSearchResult(
            answer=answer,
            intent=intent,
            filter=flt,
            results=results,
            total=total,
            lookup=lookup,
        )

    def _ask_llm(self, message: str) -> dict | None:
        if not message:
            return None
        try:
            raw = self._llm.complete(
                _PROMPT.format(message=message),
                system=_SYSTEM,
                temperature=0.1,
                max_tokens=400,
            )
        except Exception as exc:  # provider/network failure -> keyword fallback
            logger.warning("company chat LLM failed: %s", exc)
            return None
        return extract_json_object(raw)


def interpret_task(
    data: dict | None, message: str, *, max_results: int = 20, offset: int = 0
) -> tuple[EcCompanyFilter, bool]:
    """Turn one LLM-produced task object (or None when offline) into a safe
    ``EcCompanyFilter``. Shared by the single-shot chat and by every task the
    search orchestrator plans — the guardrails live HERE, not in prompts."""
    if not data:
        # Offline / non-JSON: use the message as a free-text query. The
        # repo already matches q against name/activity/RUC, so a company
        # name typed verbatim still works without any LLM. exclude_defunct
        # on purpose: with no LLM around to interpret "incluye las
        # liquidadas", the 18.8% of the registry in dissolution/
        # liquidation would silently pollute every keyword search — but
        # NOT legal_status="ACTIVA", because exact equality never matches
        # NULL and would erase the ~112k catalogue companies whose
        # situation is simply unknown (no directory coverage). Exact
        # lookups keep an offline escape hatch: a bare RUC takes the
        # deterministic shortcut before the LLM, which never filters by
        # status.
        return (
            EcCompanyFilter(
                q=message[:200] or None,
                exclude_defunct=True,
                limit=max_results,
            ),
            False,
        )
    # Lookup mode requires an actual name/RUC to look up: the prompt allows
    # q=null, and a lookup with no query would return the whole catalogue
    # revenue-first and confidently present its top row as "the" company.
    has_q = bool(str(data.get("q") or "").strip())
    lookup = str(data.get("kind") or "").strip().lower() == "empresa" and has_q
    order = str(data.get("order_by") or "").strip().lower()
    # Producto activo (clave ya validada por el plan/estado): sin orden pedido,
    # lo natural es ordenar por la prioridad de ese producto.
    product_key = str(data.get("product") or data.get("product_key") or "").strip() or None
    countries = tuple(
        str(c).strip().upper()
        for c in (data.get("countries") or ())
        if isinstance(c, str) and c.strip()
    )
    min_tier = str(data.get("min_tier") or "").strip().lower() or None
    if order not in _VALID_ORDER:
        order = "priority" if product_key else "revenue"
    min_rev = _num(data.get("min_revenue"))
    max_rev = _num(data.get("max_revenue"))
    min_emp = _num(data.get("min_employees"))
    max_emp = _num(data.get("max_employees"))
    # SITUACIÓN LEGAL, three cases:
    # - explicit value → the user named a concrete situation ("busca las
    #   inactivas") → exact filter, nothing else.
    # - explicit null → the user asked to include every situation
    #   ("incluye las liquidadas") — respect it, no filter at all.
    # - MISSING key → sector default: exclude only the KNOWN-dead rows
    #   (disolución/liquidación/cancelación/inactiva). Deliberately NOT
    #   legal_status="ACTIVA": exact equality never matches NULL, so the
    #   ~112k catalogue companies without directory coverage (situation
    #   unknown, not dead) would vanish from every sector search.
    exclude_defunct = False
    if "legal_status" in data:
        legal_status = str(data.get("legal_status") or "").strip().upper() or None
    else:
        legal_status = None
        exclude_defunct = True
    raw_phone = data.get("has_phone")
    # Only True is meaningful: has_phone=False would EXCLUDE companies
    # that have a phone, which nobody asks a prospecting tool for.
    has_phone = (
        True
        if raw_phone is True
        or (isinstance(raw_phone, str) and raw_phone.strip().lower() == "true")
        else None
    )
    if lookup:
        # Named-company lookup: any revenue/employee bounds here are LLM
        # inventions (the user named ONE company, not a segment) and they
        # would hide the target if it filed no financials — drop them.
        # Province/city are kept: the prompt only fills them when the
        # user says them.
        min_rev = max_rev = None
        min_emp = max_emp = None
        # Same logic for status and phone: a concrete company must be
        # findable even if it is liquidated or has no phone on file (the
        # UI shows its legal situation), so these filters only hide it.
        legal_status = None
        exclude_defunct = False
        has_phone = None
        # The repo can only sort by columns (no name-relevance ranking),
        # so keep revenue-desc: among same-named entities the flagship —
        # almost always the one the user means — files the most revenue.
        order = "revenue"
        # Same for the product: it only joins/filters by score, and a named
        # company must appear whatever its tier (the row still shows its
        # best product).
        product_key = None
        min_tier = None
    q = (str(data.get("q")).strip()[:200] or None) if data.get("q") else None
    # Sector searches filter by CIIU CODE, not by guessing the registry's
    # wording: "aseguradoras" matches no activity text, K651/K652 match them
    # all. The planner names the sector; if it forgot and sent the words as
    # q, recognise them here. Never for a named-company lookup — "Seguros
    # Sucre" is a company, not the insurance sector.
    sector = None
    if not lookup:
        sector = get_sector(data.get("sector")) or match_sector(q)
    ciiu_prefixes: tuple[str, ...] = ()
    if sector is not None:
        if sector.ciiu:
            ciiu_prefixes = sector.ciiu
            q = None  # the codes ARE the sector; leftover words only narrow to 0
        else:
            # No code identifies it in this catalogue (cooperativas): keep a
            # text search and let the coverage note explain the thin result.
            q = q or sector.synonyms[0]
    return (
        EcCompanyFilter(
            q=q,
            ciiu_prefixes=ciiu_prefixes,
            sector=sector.key if sector is not None else None,
            province=(str(data.get("province")).strip()[:120] or None)
            if data.get("province")
            else None,
            city=(str(data.get("city")).strip()[:120] or None)
            if data.get("city")
            else None,
            legal_status=legal_status,
            exclude_defunct=exclude_defunct,
            has_phone=has_phone,
            min_revenue=min_rev,
            max_revenue=max_rev,
            min_employees=int(min_emp) if min_emp is not None else None,
            max_employees=int(max_emp) if max_emp is not None else None,
            countries=countries,
            product_key=product_key,
            min_tier=min_tier,
            order_by=order,
            descending=order != "name",
            limit=max_results,
            offset=max(0, int(offset or 0)),
        ),
        lookup,
    )

def coverage_note(flt: EcCompanyFilter) -> str:
    """Why this sector is thin or absent in the SuperCías catalogue ("" when
    the catalogue covers it)."""
    sector = get_sector(flt.sector) if flt.sector else None
    return sector.coverage_note if sector is not None else ""


_COUNTRY_NAME = {"EC": "Ecuador", "PE": "Perú"}


def country_names(countries: tuple[str, ...]) -> str:
    """"Ecuador", "Perú" or "Ecuador y Perú" ("" when no country is chosen)."""
    return " y ".join(_COUNTRY_NAME.get(c, c) for c in countries)


def describe_criteria(
    flt: EcCompanyFilter, *, product_name: str | None = None, with_country: bool = True
) -> str:
    """Human-readable rendering of a filter ("“informática”, en Quito, con
    teléfono") — used in answers and in the history shown to the planner."""
    parts: list[str] = []
    if flt.product_key:
        parts.append(f"afinidad con {product_name or flt.product_key}")
    if flt.min_tier:
        parts.append(f"nivel de afinidad {flt.min_tier} o mejor")
    sector = get_sector(flt.sector) if flt.sector else None
    if sector is not None and flt.ciiu_prefixes:
        parts.append(f"actividad de {sector.label}")
    if flt.q:
        parts.append(f"“{flt.q}”")
    if flt.legal_status:
        # ACTIVA is the overwhelmingly common case — read it as plain
        # Spanish instead of echoing the registry's column value.
        parts.append(
            "activas"
            if flt.legal_status.upper() == "ACTIVA"
            else f"situación {flt.legal_status}"
        )
    if flt.city:
        parts.append(f"en {flt.city}")
    if flt.province:
        parts.append(f"en {flt.province}")
    if flt.countries and with_country:
        parts.append(f"país: {country_names(flt.countries)}")
    if flt.has_phone:
        parts.append("con teléfono")
    if flt.min_revenue is not None:
        parts.append(f"ventas ≥ {format_money(flt.min_revenue)}")
    if flt.max_revenue is not None:
        parts.append(f"ventas ≤ {format_money(flt.max_revenue)}")
    if flt.min_employees is not None:
        parts.append(f"≥ {flt.min_employees} empleados")
    if flt.max_employees is not None:
        parts.append(f"≤ {flt.max_employees} empleados")
    return ", ".join(parts)


def summarize_results(
    intent: str,
    flt: EcCompanyFilter,
    results: list[EcCompany],
    total: int,
    *,
    lookup: bool = False,
    product_name: str | None = None,
) -> str:
    """Deterministic answer for one executed search — the offline fallback of
    the orchestrator's synthesis and the single-shot chat's whole answer."""
    text = _summarize(intent, flt, results, total, lookup=lookup, product_name=product_name)
    # What the catalogue cannot contain matters more than the count: a seller
    # reading "0 bancos" must not conclude there are none to call.
    note = coverage_note(flt)
    return f"{text} Ojo: {note}" if note else text


def _summarize(
    intent: str,
    flt: EcCompanyFilter,
    results: list[EcCompany],
    total: int,
    *,
    lookup: bool = False,
    product_name: str | None = None,
) -> str:
    criteria = describe_criteria(flt, product_name=product_name, with_country=False)
    where = country_names(flt.countries) or "Ecuador"
    # The default exclusion reads as its own clause appended AFTER the
    # criteria ("…, sin las empresas en liquidación"): folding it into
    # the list would produce "con sin las empresas…", which is not
    # Spanish, whenever it is the only active filter.
    defunct = ", sin las empresas en liquidación" if flt.exclude_defunct else ""
    if total == 0:
        if flt.offset and not lookup:
            return "No hay más compañías en esta página: vuelve a la anterior."
        if lookup:
            # A specific company was asked for — say WHAT wasn't found and
            # hint at the usual causes (typo / legal name differs).
            base = (
                f"No encontré “{flt.q}”" if flt.q else "No encontré esa compañía"
            )
            return (
                base
                + f" en el registro de {where}. Verifica el nombre (a veces la "
                "razón social legal difiere del nombre comercial) o el RUC "
                "de 13 dígitos."
            )
        base = f"No encontré compañías en el registro de {where}"
        if criteria:
            base += f" con {criteria}"
        base += defunct
        return base + ". Prueba con menos filtros o términos más generales."
    if lookup:
        # Single-company answer: lead with the company itself instead of
        # the clunky "Encontré 1 compañías con …" counter phrasing.
        top = results[0] if results else None
        if top is not None:
            detail = [p for p in (f"RUC {top.ruc}" if top.ruc else None, top.province) if p]
            msg = f"Encontré {top.name}"
            if detail:
                msg += f" ({', '.join(detail)})"
            msg += f" en el registro de {where}."
            if top.revenue is not None:
                msg += f" Ventas: {format_money(top.revenue)}."
            elif not top.has_financials:
                msg += " No tiene estados financieros presentados."
            if total > 1:
                extra = total - 1
                plural = "s" if extra != 1 else ""
                msg += f" Hay {extra} coincidencia{plural} más con ese nombre."
            return msg
    orden = {
        "revenue": "facturación",
        "employees": "número de empleados",
        "net_profit": "utilidad",
        "assets": "activos",
        "name": "nombre",
        # genesys_score ranks by contact-center fit (the Seteinfo use
        # case) — say it in those words, not with the internal name.
        "genesys_score": "afinidad con contact center",
        "priority": (
            f"prioridad comercial para {product_name}"
            if product_name
            else "prioridad comercial"
        ),
    }[flt.safe_order_by]
    shown = min(len(results), flt.limit)
    msg = f"Encontré {total} compañías en {where}"
    if criteria:
        msg += f" con {criteria}"
    msg += defunct
    if flt.offset:
        msg += f". Te muestro de la {flt.offset + 1} a la {flt.offset + shown} por {orden}."
    else:
        msg += f". Te muestro las {shown} principales por {orden}."
    with_fin = sum(1 for c in results if c.has_financials)
    if with_fin < shown:
        msg += " (Algunas no tienen estados financieros presentados.)"
    return msg
