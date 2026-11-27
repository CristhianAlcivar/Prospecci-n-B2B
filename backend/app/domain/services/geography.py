"""Geografía mínima del descubrimiento: provincias de Ecuador, países y
ciudades conocidas. Puro y sin IO.

Las provincias se normalizan SIN acentos y en MAYÚSCULAS, tal como vienen en el
registro de la SuperCías ("MANABI", "SANTO DOMINGO DE LOS TSACHILAS"): un valor
que el planificador (LLM) invente y que no sea una de las 24 se descarta en vez
de convertirse en un filtro que no devuelve nada.
"""
from __future__ import annotations

import re
import unicodedata

COUNTRIES = ("EC", "PE")

PROVINCES_EC: tuple[str, ...] = (
    "AZUAY", "BOLIVAR", "CANAR", "CARCHI", "CHIMBORAZO", "COTOPAXI", "EL ORO",
    "ESMERALDAS", "GALAPAGOS", "GUAYAS", "IMBABURA", "LOJA", "LOS RIOS", "MANABI",
    "MORONA SANTIAGO", "NAPO", "ORELLANA", "PASTAZA", "PICHINCHA", "SANTA ELENA",
    "SANTO DOMINGO DE LOS TSACHILAS", "SUCUMBIOS", "TUNGURAHUA", "ZAMORA CHINCHIPE",
)

_PROVINCE_ALIASES = {
    "SANTO DOMINGO": "SANTO DOMINGO DE LOS TSACHILAS",
    "STO DOMINGO": "SANTO DOMINGO DE LOS TSACHILAS",
    "TSACHILAS": "SANTO DOMINGO DE LOS TSACHILAS",
    "SANTO DOMINGO DE LOS COLORADOS": "SANTO DOMINGO DE LOS TSACHILAS",
    "STA ELENA": "SANTA ELENA",
    "ZAMORA": "ZAMORA CHINCHIPE",
    "MORONA": "MORONA SANTIAGO",
    "ARCHIPIELAGO DE COLON": "GALAPAGOS",
}

# Ciudad -> país, en minúsculas y sin acentos. Solo las que el chat reconoce
# sin LLM ("retail en Quito y Lima").
CITY_COUNTRY: dict[str, str] = {
    "quito": "EC", "guayaquil": "EC", "cuenca": "EC", "ambato": "EC", "manta": "EC",
    "portoviejo": "EC", "machala": "EC", "ibarra": "EC", "riobamba": "EC",
    "esmeraldas": "EC", "latacunga": "EC", "loja": "EC", "durán": "EC", "duran": "EC",
    "lima": "PE", "arequipa": "PE", "trujillo": "PE", "cusco": "PE", "callao": "PE",
    "piura": "PE", "chiclayo": "PE",
}

_COUNTRY_WORDS = {
    "ecuador": "EC", "ecuatoriano": "EC", "ecuatorianas": "EC", "ecuatorianos": "EC",
    "ecuatoriana": "EC",
    "peru": "PE", "peruano": "PE", "peruanos": "PE", "peruana": "PE", "peruanas": "PE",
}


def fold(text: object) -> str:
    """Minúsculas, sin acentos y con espacios colapsados."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(plain.lower().split())


def normalize_province(value: object) -> str | None:
    """Provincia canónica (sin acentos, mayúsculas) o None si no es una de las 24."""
    text = fold(value).upper().replace(".", " ")
    text = " ".join(text.split())
    text = re.sub(r"^(PROVINCIA|PROV)\s+(DE\s+|DEL\s+)?", "", text).strip()
    if not text:
        return None
    if text in PROVINCES_EC:
        return text
    return _PROVINCE_ALIASES.get(text)


def normalize_country(value: object) -> str | None:
    """'EC' | 'PE' a partir de un código o del nombre del país; None si no es uno."""
    text = fold(value)
    if text.upper() in COUNTRIES:
        return text.upper()
    return _COUNTRY_WORDS.get(text) or {"ecuador": "EC", "peru": "PE"}.get(text)


def _has_word(blob: str, word: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", blob) is not None


def detect_provinces(text: object) -> list[str]:
    """Provincias que el texto nombra (canónicas), la más específica primero."""
    blob = fold(text)
    found: list[str] = []
    names = sorted(
        [(p.lower(), p) for p in PROVINCES_EC]
        + [(a.lower(), c) for a, c in _PROVINCE_ALIASES.items()],
        key=lambda t: -len(t[0]),
    )
    for word, canon in names:
        if canon not in found and _has_word(blob, word):
            # "el oro" se escribe así; "oro" suelto no es provincia.
            found.append(canon)
    return found


def detect_cities(text: object) -> list[tuple[str, str]]:
    """(ciudad en minúsculas, país) de las ciudades conocidas que nombra el texto."""
    blob = fold(text)
    out = []
    for city, country in CITY_COUNTRY.items():
        if _has_word(blob, fold(city)) and (fold(city), country) not in out:
            out.append((fold(city), country))
    return out


def detect_countries(text: object) -> list[str]:
    """Países que el texto nombra por su nombre ("Ecuador", "Perú")."""
    blob = fold(text)
    out: list[str] = []
    for word, code in _COUNTRY_WORDS.items():
        if code not in out and _has_word(blob, word):
            out.append(code)
    return out
