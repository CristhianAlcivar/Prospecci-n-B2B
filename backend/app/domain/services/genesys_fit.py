"""Heurística "¿necesita Genesys?" para una empresa del registro (SuperCías).

Genesys vende contact center / experiencia del cliente (CCaaS). Las empresas
que más lo necesitan son las que operan centros de contacto de alto volumen:
banca, seguros, telecomunicaciones, BPO/call centers, salud (medicina
prepagada), servicios públicos (energía/agua), aerolíneas y retail masivo.
La necesidad escala con el número de empleados (más agentes) y con la
facturación (presupuesto disponible).

Esto se calcula SOLO con datos del registro (actividad CIIU + empleados +
ventas): es instantáneo, determinista y sin llamadas externas, así que sirve
para ordenar la lista de búsqueda por probabilidad de necesitar Genesys.
La detección real de tecnología (¿usa un competidor CCaaS?) ocurre después,
al promover la empresa a cuenta (ver CompanyQualificationPolicy).
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# Banda máxima del sector: se reutiliza cuando el código CIIU (N8220) ya
# identifica a la empresa como call center sin mirar el texto.
_CALL_CENTER_BAND: tuple[str, int, bool] = ("BPO / Call center", 60, True)

# (etiqueta legible, base 0-60, ¿es sector de contact center?, keywords sin acento)
_SECTORS: tuple[tuple[str, int, bool, tuple[str, ...]], ...] = (
    (*_CALL_CENTER_BAND, (
        "centro de llamada", "centros de llamada", "call center", "contact center",
        "centro de contacto", "telemercadeo", "telemarketing", "cobranza",
        "tercerizacion", "subcontratacion", "externalizacion", "bpo",
        # Textos CIIU oficiales de Ecuador (verificados en ec_companies): el
        # N8220.01 dice "centros que atienden a llamadas de clientes", el
        # N8220.02 (telemercadeo) "centros que realizan llamadas" y el
        # N8291.01 (cobranzas) "cobro de cantidades adeudadas" — ninguno
        # contiene "call center" ni "cobranza" en la actividad principal.
        "centros que atienden a llamadas", "atienden a llamadas de clientes",
        "centros que realizan llamadas", "cobro de cantidades adeudadas",
    )),
    ("Banca / Financiero", 58, True, (
        "banco", "banca", "intermediacion monetaria", "intermediacion financiera",
        "cooperativa de ahorro", "tarjeta de credito", "casa de valores",
        "fondos de inversion", "microfinanc", "instituciones financieras",
        "mutualista", "actividades financieras", "credito",
    )),
    ("Seguros", 55, True, (
        "seguro", "asegurad", "reasegur", "medicina prepagada", "prepagada",
    )),
    ("Telecomunicaciones", 55, True, (
        "telecomunicacion", "telefon", "television por suscripcion",
        "servicios de internet", "operador movil", "tv por cable", "celular",
    )),
    ("Servicios públicos", 48, True, (
        "energia electrica", "distribucion de energia", "agua potable",
        "alcantarillado", "suministro de electricidad", "suministro de agua",
        "distribucion de gas",
    )),
    ("Salud", 45, True, (
        "hospital", "clinica", "servicios de salud", "atencion medica",
        "laboratorio clinico", "centro medico",
    )),
    ("Aerolíneas / Pasajeros", 45, True, (
        "aerolinea", "transporte aereo", "lineas aereas",
        "transporte de pasajeros", "agencia de viajes", "operador turistico",
    )),
    ("Retail / Comercio masivo", 42, True, (
        "comercio al por menor", "venta al por menor", "supermercado",
        "comercio electronico", "grandes almacenes", "tiendas por departamento",
    )),
    ("Servicios al cliente", 36, True, (
        "courier", "mensajeria", "educacion a distancia", "casino", "apuestas",
        "hoteles", "hoteleria", "servicios de entrega",
    )),
)

_DEFAULT = ("Otro / general", 12, False)

# CIIU prefix -> band. The code is exact where the activity text is not: the
# registry describes Claro, Movistar and Telconet as "OPERACIÓN, MANTENIMIENTO
# O FACILITACIÓN DEL ACCESO A SERVICIOS DE TRANSMISIÓN…", which contains none
# of the telecom keywords, so the country's largest contact-center operators
# scored "bajo". Longest prefix first; text keywords stay as the fallback for
# rows without a code.
_CIIU_BANDS: tuple[tuple[str, tuple[str, int, bool]], ...] = (
    ("n8220", _CALL_CENTER_BAND),
    ("n8291", _CALL_CENTER_BAND),
    ("k6419", ("Banca / Financiero", 58, True)),
    ("k649", ("Banca / Financiero", 58, True)),
    ("k651", ("Seguros", 55, True)),
    ("k652", ("Seguros", 55, True)),
    ("j61", ("Telecomunicaciones", 55, True)),
    ("d351", ("Servicios públicos", 48, True)),
    ("e360", ("Servicios públicos", 48, True)),
    ("q861", ("Salud", 45, True)),
    ("h511", ("Aerolíneas / Pasajeros", 45, True)),
    ("g471", ("Retail / Comercio masivo", 42, True)),
    ("h53", ("Servicios al cliente", 36, True)),
)

# Umbrales de banda.
_ALTO = 65
_MEDIO = 40


@dataclass(frozen=True)
class GenesysFit:
    score: int   # 0-100
    tier: str    # alto | medio | bajo
    sector: str  # etiqueta legible del sector detectado
    reason: str  # frase corta en español


def _norm(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return stripped.lower()


def _primary_activity(activity: str | None) -> str:
    """Solo la actividad PRINCIPAL (la cabecera del CIIU). Las descripciones
    enumeran después clientes/ejemplos tras ":" o entre "(por ejemplo …)", y
    esas palabras sueltas ("hoteles", "hospitales") provocan falsos positivos
    (una fábrica de muebles "para hoteles" no es del sector hotelero)."""
    blob = _norm(activity)
    for cut in (":", "(", " por ejemplo", " excepto", " incluye", " tales como"):
        idx = blob.find(cut)
        if idx != -1:
            blob = blob[:idx]
    return blob.strip()[:160]


def _is_call_center_ciiu(ciiu: str | None) -> bool:
    """¿El código CIIU es de call centers? En la BD real el sector se guarda
    como "N8220.01" (atención de llamadas) y "N8220.02" (telemercadeo); se
    acepta también la forma sin letra de sección ("8220…")."""
    code = _norm(ciiu).replace(" ", "")
    return code.startswith("n8220") or code.startswith("8220")


def _ciiu_band(ciiu: str | None) -> tuple[str, int, bool] | None:
    code = _norm(ciiu).replace(" ", "")
    if not code:
        return None
    for prefix, band in _CIIU_BANDS:
        if code.startswith(prefix):
            return band
    return None


def _sector(activity: str | None) -> tuple[str, int, bool]:
    blob = _primary_activity(activity)
    if blob:
        for label, base, cx, keys in _SECTORS:
            if any(k in blob for k in keys):
                return label, base, cx
    return _DEFAULT


def _employee_points(employees: int | None) -> int:
    if not employees or employees <= 0:
        return 0
    if employees >= 1000:
        return 25
    if employees >= 500:
        return 20
    if employees >= 200:
        return 15
    if employees >= 50:
        return 10
    if employees >= 10:
        return 5
    return 2


def _revenue_points(revenue: float | None) -> int:
    if not revenue or revenue <= 0:
        return 0
    if revenue >= 50_000_000:
        return 15
    if revenue >= 10_000_000:
        return 12
    if revenue >= 5_000_000:
        return 8
    if revenue >= 1_000_000:
        return 5
    return 2


def _money(value: float | None) -> str:
    if not value:
        return ""
    if value >= 1_000_000:
        return f"US$ {value / 1_000_000:.0f}M"
    if value >= 1_000:
        return f"US$ {value / 1_000:.0f}K"
    return f"US$ {value:.0f}"


def score_genesys_fit(
    *,
    activity: str | None,
    employees: int | None,
    revenue: float | None,
    ciiu: str | None = None,
) -> GenesysFit:
    """Probabilidad (0-100) de que la empresa necesite un contact center
    tipo Genesys, estimada con los datos del registro.

    ``ciiu`` es opcional: cuando la fila trae el código oficial (N8220.xx)
    es señal exacta e independiente del texto, así que manda sobre las
    keywords. Los callers sin código siguen funcionando solo con el texto.
    """
    if _is_call_center_ciiu(ciiu):
        sector, base, cx = _CALL_CENTER_BAND
    else:
        sector, base, cx = _ciiu_band(ciiu) or _sector(activity)
    emp = _employee_points(employees)
    rev = _revenue_points(revenue)

    if cx:
        score = base + emp + rev
    else:
        # Fuera de un sector de atención al cliente, el tamaño cuenta a la
        # mitad y el total se topa: una minera grande no es comprador CCaaS.
        score = min(base + emp // 2 + rev // 2, 35)
    score = max(0, min(100, score))

    if score >= _ALTO:
        tier = "alto"
    elif score >= _MEDIO:
        tier = "medio"
    else:
        tier = "bajo"

    parts = [sector]
    if employees:
        parts.append(f"~{employees:,} empleados".replace(",", "."))
    money = _money(revenue)
    if money:
        parts.append(f"ventas {money}")
    tail = {
        "alto": "alto volumen de atención al cliente → buen prospecto Genesys",
        "medio": "posible operación de atención al cliente",
        "bajo": "poca señal de contact center",
    }[tier]
    reason = " · ".join(parts) + f" — {tail}"

    return GenesysFit(score=score, tier=tier, sector=sector, reason=reason)
