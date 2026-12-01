"""Sector catalogue for the Ecuador registry search: sector -> CIIU codes.

The chat used to translate "aseguradoras" or "bancos" into free-text keywords
and LIKE-match them against the official CIIU activity text. That text is
written in registry prose ("SERVICIOS DE SEGURO DE MEDICINA PRE PAGADA",
"ACTIVIDADES DE OPERACIÓN, MANTENIMIENTO O FACILITACIÓN DEL ACCESO A SERVICIOS
DE TRANSMISIÓN…"), so whether a search found anything depended on the LLM
guessing the exact wording: "aseguradoras" returned 0 rows and "bancos" (sent
as "bancarias") returned circuit-board manufacturers.

The CIIU CODE is the exact signal. Each sector here names the code prefixes
that define it (verified against the ingested catalogue), plus the words a
seller would actually type, so a sector search is a code filter and no longer
a vocabulary lottery.

``coverage_note`` is the honest part: SuperCías only registers the companies
it supervises. Banks (Superintendencia de Bancos) and savings cooperatives
(SEPS) are simply not in this catalogue, and neither are the large insurers —
the answer must say so instead of presenting "0 results" as "there are none".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Sector:
    key: str
    label: str
    # CIIU code prefixes ("N8220", "J61"). Empty = no code identifies the
    # sector in this catalogue; the search then falls back to free text.
    ciiu: tuple[str, ...]
    # Accent-free lowercase words/phrases a user would type for this sector.
    synonyms: tuple[str, ...]
    coverage_note: str = ""


SECTORS: tuple[Sector, ...] = (
    Sector(
        "call_center",
        "Call centers / BPO",
        ("N8220",),
        (
            "call center", "call centers", "contact center", "contact centers",
            "centro de llamadas", "centros de llamadas", "centro de contacto",
            "centros de contacto", "bpo", "bpos", "telemercadeo", "telemarketing",
        ),
    ),
    Sector(
        "cobranza",
        "Cobranza",
        ("N8291",),
        ("cobranza", "cobranzas", "recuperacion de cartera", "gestion de cobro"),
    ),
    Sector(
        "medicina_prepagada",
        "Medicina prepagada",
        ("K6512",),
        ("medicina prepagada", "prepagada", "prepagadas", "seguros de salud"),
    ),
    Sector(
        "seguros",
        "Seguros",
        ("K651", "K652", "K662"),
        ("seguros", "aseguradora", "aseguradoras", "corredores de seguros", "reaseguros"),
        coverage_note=(
            "Las grandes aseguradoras casi no constan en este catálogo: lo que "
            "aparece es sobre todo medicina prepagada y corredores o agencias "
            "de seguros."
        ),
    ),
    Sector(
        "banca",
        "Banca",
        ("K6419",),
        ("banco", "bancos", "banca", "bancaria", "bancarias", "entidades bancarias"),
        coverage_note=(
            "Los bancos los supervisa la Superintendencia de Bancos y no constan "
            "en el registro de SuperCías: aquí solo aparecen otras entidades de "
            "depósito y crédito."
        ),
    ),
    Sector(
        "cooperativas",
        "Cooperativas de ahorro y crédito",
        (),
        ("cooperativa", "cooperativas", "cooperativas de ahorro", "coac"),
        coverage_note=(
            "Las cooperativas de ahorro y crédito las supervisa la SEPS y no "
            "constan en el registro de SuperCías."
        ),
    ),
    Sector(
        "financiero",
        "Servicios financieros",
        ("K649", "K661", "K663"),
        (
            "financiera", "financieras", "fintech", "fintechs", "servicios financieros",
            "casa de valores", "casas de valores", "tarjetas de credito", "microcredito",
        ),
    ),
    Sector(
        "telecomunicaciones",
        "Telecomunicaciones",
        ("J61",),
        (
            "telecomunicaciones", "telecomunicacion", "telecom", "telefonia",
            "operadoras moviles", "proveedores de internet", "isp", "internet",
            "tv por cable",
        ),
    ),
    Sector(
        "salud",
        "Salud",
        # Q862 = consultas de médicos y odontólogos (el grupo más grande del
        # sector en el registro, ~2.9k compañías).
        ("Q861", "Q862", "Q869"),
        (
            "salud", "hospital", "hospitales", "clinica", "clinicas",
            "centros medicos", "centro medico", "laboratorios clinicos",
            "atencion medica", "servicios medicos", "servicios de salud",
            "consultorios medicos", "odontologia", "odontologicas",
        ),
    ),
    Sector(
        "retail",
        "Retail / Comercio minorista",
        ("G47",),
        (
            "retail", "supermercado", "supermercados", "comercio minorista",
            "tiendas", "almacenes", "ecommerce", "comercio electronico",
            "tiendas por departamento",
        ),
    ),
    Sector(
        "servicios_publicos",
        "Servicios públicos",
        ("D351", "D352", "E360"),
        (
            "servicios publicos", "energia electrica", "electricas",
            "empresas electricas", "agua potable", "distribuidoras de energia",
        ),
    ),
    Sector(
        "aerolineas_turismo",
        "Aerolíneas y agencias de viajes",
        ("H511", "N791"),
        (
            "aerolinea", "aerolineas", "lineas aereas", "agencias de viajes",
            "agencia de viajes", "turismo", "operadores turisticos",
        ),
    ),
    Sector(
        "courier",
        "Courier y mensajería",
        ("H53",),
        ("courier", "couriers", "mensajeria", "encomiendas", "paqueteria"),
    ),
    Sector(
        "educacion",
        "Educación",
        ("P85",),
        ("educacion", "universidad", "universidades", "colegios", "institutos"),
    ),
    Sector(
        "software",
        "Software y tecnología",
        ("J62", "J631"),
        ("software", "tecnologia", "informatica", "desarrollo de software", "empresas de ti"),
    ),
    Sector(
        "hoteles",
        "Hoteles",
        ("I55",),
        ("hotel", "hoteles", "hoteleria", "alojamiento"),
    ),
)

_BY_KEY = {s.key: s for s in SECTORS}


def _norm(text: object) -> str:
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.lower().split())


def get_sector(key: object) -> Sector | None:
    """The sector for a catalogue key, tolerant of case/spacing ("Call Center")."""
    return _BY_KEY.get(_norm(key).replace(" ", "_").replace("-", "_"))


def match_sector(text: object) -> Sector | None:
    """The sector a free-text query names, or None.

    Whole-word matching on the accent-free text ("seguridad" must not match
    "seguros"), longest synonym first so "medicina prepagada" wins over the
    "seguros" it may sit next to. This is the safety net for a planner that
    forgot the ``sector`` field and sent the words as ``q`` instead.
    """
    blob = _norm(text)
    if not blob:
        return None
    best: tuple[int, Sector] | None = None
    for sector in SECTORS:
        for syn in sector.synonyms:
            if re.search(rf"(?<![a-z0-9]){re.escape(syn)}(?![a-z0-9])", blob):
                if best is None or len(syn) > best[0]:
                    best = (len(syn), sector)
    return best[1] if best else None


def planner_catalogue() -> str:
    """The sector keys as prompt text, one per line."""
    return "\n".join(f'- "{s.key}": {s.label}' for s in SECTORS)
