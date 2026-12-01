"""Personas de LinkedIn de una empresa leídas de los resultados de buscadores.

La técnica de CrossLinked, sin su código: se pregunta a los buscadores (vía
``HttpWebIntel.profile_hits``: SearXNG, la API de búsqueda o el scraping)
``site:linkedin.com/in "Empresa" ("Cargo A" OR "Cargo B")`` y se lee el título
de cada resultado, que LinkedIn publica como
``Nombre Apellido - Cargo - Empresa | LinkedIn``. No se toca LinkedIn.

Sirve a lo mismo que :class:`ApifyLinkedInPeople` (rellenar los roles vacíos
del mapa de decisores) y con la misma firma, pero gratis y con menos certeza:

* No hay filtro exacto por página de empresa: se exige que el nombre de la
  empresa aparezca en el título o el extracto del resultado.
* El cargo es el del título que indexó el buscador: puede estar recortado o
  desactualizado. Se exige que coincida con alguno de los cargos buscados.
* Se descartan los perfiles de otro país (``pe.linkedin.com``...).

Nunca lanza: los errores vuelven en ``EmployeeDirectory.error``.
"""
from __future__ import annotations

import logging
import re
import unicodedata

from ...application.dto.external import EmployeeDirectory, EmployeeRecord
from ...application.web_scope import DEFAULT_COUNTRY, host_country, keep_local_hits

logger = logging.getLogger("prospeccion.enrichment")

SOURCE = "linkedin_web"
# Cargos por consulta: un OR largo lo ignoran los buscadores.
_TITLES_PER_QUERY = 3
# Consultas por búsqueda: cada una cuesta segundos (y cupo) en los buscadores.
_MAX_QUERIES = 3

# «| LinkedIn», «- LinkedIn», «· LinkedIn» al final del título.
_SUFFIX_RE = re.compile(r"\s*[|·\-–—]\s*linkedin\b.*$", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s+[-–—|·]\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")
_AT_RE = re.compile(r"\s+(?:en|at|@)\s+", re.IGNORECASE)
_NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '.\-][^\W\d_]+\.?)*$", re.UNICODE)

# Palabras que no dicen de QUÉ área es un cargo.
_GENERIC = frozenset({
    "gerente", "gerenta", "director", "directora", "jefe", "jefa", "head", "manager",
    "subgerente", "coordinador", "coordinadora", "responsable", "lider", "vicepresidente",
    "vp", "senior", "de", "del", "la", "el", "los", "las", "y", "e", "en", "a", "al",
    "of", "and", "the", "nacional", "regional", "corporativo", "corporativa",
})
# Cómo se escribe la misma área en un perfil (inglés, siglas).
_SYNONYMS = {
    "tecnologia": ("technology", "ti", "it", "sistemas", "cio", "cto", "tecnologias"),
    "operaciones": ("operations", "coo", "operation"),
    "comercial": ("sales", "ventas", "cco", "commercial", "negocios"),
    "ventas": ("sales", "comercial"),
    "marketing": ("mercadeo", "cmo", "mercadotecnia"),
    "experiencia": ("cx", "experience", "customer"),
    "cliente": ("customer", "clientes", "cx"),
    "cx": ("experiencia", "customer", "experience"),
    "contact": ("call", "contactcenter", "callcenter"),
    "cobranzas": ("cobranza", "collections", "recuperacion", "cartera"),
    "cartera": ("cobranzas", "collections"),
    "general": ("ceo", "presidente", "country"),
    "financiero": ("cfo", "finanzas", "finance", "financial"),
    "soporte": ("support", "servicio"),
    "atencion": ("servicio", "service", "customer"),
}
# Lo que sobra en un nombre de empresa para buscarlo en un texto.
_LEGAL = frozenset({
    "sa", "s", "a", "c", "ca", "cia", "ltda", "cltda", "sas", "inc", "corp", "llc",
    "ecuador", "del", "de", "la", "el", "y", "the",
})


def _fold(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _words(text: str | None) -> list[str]:
    return _WORD_RE.findall(_fold(text))


def company_words(name: str) -> list[str]:
    """Palabras que identifican a la empresa en un texto («Banco Pichincha
    C.A.» -> banco, pichincha)."""
    words = _words(name)
    strong = [w for w in words if w not in _LEGAL and len(w) > 1]
    return strong or words


def mentions_company(text: str, name: str) -> bool:
    wanted = company_words(name)
    if not wanted:
        return False
    have = set(_words(text))
    return all(w in have for w in wanted)


def _area(title: str) -> set[str]:
    """Las palabras de área de un cargo buscado, con sus sinónimos."""
    out: set[str] = set()
    for w in _words(title):
        if w in _GENERIC:
            continue
        out.add(w)
        out.update(_SYNONYMS.get(w, ()))
    return out


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    return len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]


def matches_title(person_title: str | None, wanted: str) -> bool:
    """¿El cargo de un perfil es del área de ``wanted``? «Gerente de TI»
    cubre «Gerente de tecnología»; «Gerente de ventas» no."""
    area = _area(wanted)
    have = _words(person_title)
    if not area or not have:
        return False
    return any(_same(a, h) for a in area for h in have)


def parse_profile_title(title: str | None) -> tuple[str | None, str | None, str | None]:
    """(nombre, cargo, empresa) del título de un resultado de LinkedIn."""
    raw = _SUFFIX_RE.sub("", (title or "").strip()).strip(" -–—|·")
    raw = raw.replace("...", "").replace("…", "").strip()
    if not raw:
        return None, None, None
    parts = [p.strip() for p in _SPLIT_RE.split(raw) if p.strip()]
    if not parts:
        return None, None, None
    name = parts[0]
    words = name.split()
    if not (2 <= len(words) <= 6) or not _NAME_RE.match(name):
        return None, None, None
    if len(parts) == 1:
        return name, None, None
    if len(parts) == 2:
        return name, parts[1], None
    return name, parts[1], " - ".join(parts[2:])


class SearchLinkedInPeople:
    def __init__(self, web_intel, *, max_profiles: int = 10) -> None:
        # ``HttpWebIntel`` (o cualquier objeto con ``profile_hits``).
        self._web = web_intel
        self._max = max(1, int(max_profiles or 1))

    def find_people(
        self,
        *,
        linkedin_url: str | None = None,
        name: str,
        titles: list[str],
        limit: int = 10,
        domain: str = "",
    ) -> EmployeeDirectory:
        company = (name or "").strip()
        if not company:
            return EmployeeDirectory(provider=SOURCE, error="la empresa no tiene nombre")
        clean = list(dict.fromkeys(t.strip() for t in (titles or []) if (t or "").strip()))
        if not clean:
            return EmployeeDirectory(provider=SOURCE, error="no hay cargos que buscar")
        cap = min(max(limit, 1), self._max)
        queries = [
            f'site:linkedin.com/in "{company}" ('
            + " OR ".join(f'"{t}"' for t in clean[i : i + _TITLES_PER_QUERY])
            + ")"
            for i in range(0, len(clean), _TITLES_PER_QUERY)
        ][:_MAX_QUERIES]
        try:
            hits = self._web.profile_hits(queries, limit=cap * 3)
        except Exception as exc:  # nunca hunde la búsqueda
            logger.warning("LinkedIn web search failed for %s: %s", company, exc)
            return EmployeeDirectory(provider=SOURCE, error=f"buscadores: {type(exc).__name__}")
        country = host_country(domain or "") or DEFAULT_COUNTRY
        hits = keep_local_hits(hits or [], country)

        employees: list[EmployeeRecord] = []
        seen: set[str] = set()
        for hit in hits:
            person, role, org = parse_profile_title(hit.title)
            if not person:
                continue
            text = " ".join(filter(None, (org, hit.title, hit.snippet)))
            if not mentions_company(text, company):
                continue  # homónimo o persona de otra empresa
            # «Nombre - Empresa | LinkedIn» no dice el cargo: sin cargo la
            # persona no cubre ningún rol, y suponerlo sería inventarlo.
            # «Gerente de TI en Banco X» -> «Gerente de TI».
            role_text = _AT_RE.split(role or "", maxsplit=1)[0].strip() or None
            if role_text and mentions_company(role_text, company) and not org:
                role_text = None  # «Nombre - Banco X»: el segundo trozo era la empresa
            if not role_text or not any(matches_title(role_text, t) for t in clean):
                continue  # sin cargo, o trabaja allí en otro cargo
            key = _fold(person)
            if key in seen:
                continue
            seen.add(key)
            employees.append(
                EmployeeRecord(
                    name=person,
                    title=role_text,
                    linkedin_url=hit.url,
                    headline=(hit.snippet or None),
                    source=SOURCE,
                    raw={"search_title": hit.title, "query": hit.query},
                )
            )
            if len(employees) >= cap:
                break
        if not employees and not hits:
            return EmployeeDirectory(
                provider=SOURCE, error="los buscadores no devolvieron perfiles de LinkedIn"
            )
        return EmployeeDirectory(employees=employees, total=len(employees), provider=SOURCE)
