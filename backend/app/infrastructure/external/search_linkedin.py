"""Personas de LinkedIn de una empresa leídas de los resultados de buscadores.

La técnica de CrossLinked, sin su código: se pregunta a los buscadores (vía
``HttpWebIntel.profile_hits``: SearXNG, OpenSERP, la API de búsqueda o el
scraping) ``Empresa cargo linkedin``, se quedan solo los resultados
``linkedin.com/in/...`` y se lee su título, que LinkedIn publica como
``Nombre Apellido - Cargo - Empresa | LinkedIn`` (o ``Cargo en Empresa -
LinkedIn``, y entonces el nombre sale de la URL). No se toca LinkedIn.

Sin operadores a propósito (probado en vivo, dic. 2026): DuckDuckGo pide
captcha en cuanto la consulta lleva ``site:``, y Bing ignora ``site:`` y
``OR`` y devuelve resultados al azar; la consulta llana la responden los dos.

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
from urllib.parse import unquote, urlparse

from ...application.dto.external import EmployeeDirectory, EmployeeRecord
from ...application.web_scope import DEFAULT_COUNTRY, host_country, keep_local_hits

logger = logging.getLogger("prospeccion.enrichment")

SOURCE = "linkedin_web"
# Consultas por búsqueda (una por cargo): cada una cuesta segundos y cupo en
# los buscadores, que bloquean la IP si se les pregunta en ráfaga.
_MAX_QUERIES = 4

# «| LinkedIn», «- LinkedIn», «· LinkedIn» al final del título.
_SUFFIX_RE = re.compile(r"\s*[|·\-–—]\s*linkedin\b.*$", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s+[-–—|·]\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")
_AT_RE = re.compile(r"\s+(?:en|at|@)\s+", re.IGNORECASE)
# Palabras de un cargo de mando (ya sin tildes y en minúscula).
_LEADER = frozenset({
    "gerente", "gerenta", "subgerente", "director", "directora", "jefe", "jefa", "head",
    "manager", "vicepresidente", "vicepresidenta", "vp", "presidente", "presidenta", "chief",
    "lider", "superintendente", "coordinador", "coordinadora", "responsable", "owner",
    "ceo", "cto", "cio", "coo", "cfo", "cmo", "cco", "cdo", "cxo", "ciso",
})
# Lo que LinkedIn pone del empleo ACTUAL en el extracto.
# El segmento acaba en «·», «|» o en la elipsis del buscador: «Experiencia:
# Banco ... Banco Pichincha. 15 años» junta DOS empleos distintos.
_CURRENT_RE = re.compile(r"experiencia\s*:\s*((?:(?!\.\.\.)[^·|])+)")
_BEFORE_EDU_RE = re.compile(r"([^·|.…]+)·\s*educacion")
_PARTICLES = frozenset({"de", "del", "la", "las", "los", "y", "da", "dos", "van", "von"})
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


def name_from_url(url: str | None) -> str | None:
    """«…/in/ximena-lara-495a04183» -> «Ximena Lara». None si la URL no
    separa el nombre en palabras («/in/franklinnaranjo»)."""
    path = urlparse(unquote(url or "")).path.rstrip("/")
    if "/in/" not in path:
        return None
    slug = path.rsplit("/in/", 1)[1]
    words = [w for w in slug.split("-") if w and not any(c.isdigit() for c in w)]
    if not 2 <= len(words) <= 5 or not all(w.isalpha() for w in words):
        return None
    return " ".join(w if w.lower() in _PARTICLES else w.capitalize() for w in words)


def parse_profile_title(
    title: str | None, url: str | None = None
) -> tuple[str | None, str | None, str | None]:
    """(nombre, cargo, empresa) del título de un resultado de LinkedIn.

    Dos formatos: «Nombre - Cargo - Empresa | LinkedIn» y, en Bing/DuckDuckGo,
    «Cargo en Empresa - LinkedIn» sin nombre: entonces el nombre sale de la
    URL del perfil."""
    raw = _SUFFIX_RE.sub("", (title or "").strip()).strip(" -–—|·")
    raw = raw.replace("...", "").replace("…", "").strip()
    if not raw:
        return None, None, None
    parts = [p.strip() for p in _SPLIT_RE.split(raw) if p.strip()]
    if not parts:
        return None, None, None
    name = parts[0]
    if not _looks_like_name(name):
        # «GERENTE DE OPERACIONES en Banco X»: el título empieza por el cargo.
        from_url = name_from_url(url) if is_leader(name) else None
        if from_url is None:
            return None, None, None
        return from_url, name, (" - ".join(parts[1:]) or None)
    if len(parts) == 1:
        return name, None, None
    if len(parts) == 2:
        return name, parts[1], None
    return name, parts[1], " - ".join(parts[2:])


def is_leader(role: str | None) -> bool:
    """¿Es un cargo de mando? Los roles del comité lo son todos; «Apasionado
    por la tecnología» no cubre la gerencia de tecnología."""
    return any(w in _LEADER for w in _words(role))


def works_there(title: str | None, org: str | None, snippet: str | None, company: str) -> bool:
    """¿Trabaja AHORA en la empresa? El extracto lista también empleos
    pasados («Banco X · ene 1999 - ene 2007»), así que no basta con que la
    empresa aparezca en él: tiene que estar en el título o en la parte del
    extracto que LinkedIn reserva al empleo actual («Experiencia: X»,
    «X · Educación: …»)."""
    truncated = "..." in (title or "") or "…" in (title or "")
    if org and mentions_company(org, company):
        return True  # «Nombre - Cargo - Empresa»
    if org and not truncated:
        return False  # el título nombra OTRA empresa como la actual
    # Título recortado: su tercer trozo puede ser el resto del titular.
    if mentions_company(title or "", company):
        return True  # «Nombre - Cargo en Empresa»
    folded = _fold(snippet)
    for pattern in (_CURRENT_RE, _BEFORE_EDU_RE):
        for segment in pattern.findall(folded):
            if mentions_company(segment, company):
                return True
    return False


def _looks_like_name(text: str) -> bool:
    """«Ana María de la Paz» sí; «Ofertas de empleo en Acme» no: en un nombre
    solo las partículas van en minúscula."""
    words = text.split()
    if not (2 <= len(words) <= 6) or not _NAME_RE.match(text):
        return False
    if is_leader(text):
        return False  # «Gerente General» no es un nombre
    if not (words[0][:1].isupper() and words[-1][:1].isupper()):
        return False
    return all(w[:1].isupper() or w.lower() in _PARTICLES for w in words)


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
        queries = [f"{company} {t} linkedin" for t in clean[:_MAX_QUERIES]]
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
            person, role, org = parse_profile_title(hit.title, hit.url)
            if not person:
                continue
            if not works_there(hit.title, org, hit.snippet, company):
                continue  # homónimo, ex-empleado o persona de otra empresa
            # «Nombre - Empresa | LinkedIn» no dice el cargo: sin cargo la
            # persona no cubre ningún rol, y suponerlo sería inventarlo.
            # «Gerente de TI en Banco X» -> «Gerente de TI».
            role_text = _AT_RE.split(role or "", maxsplit=1)[0].strip() or None
            if role_text and mentions_company(role_text, company) and not org:
                role_text = None  # «Nombre - Banco X»: el segundo trozo era la empresa
            if not role_text or not is_leader(role_text):
                continue  # sin cargo, o no es un cargo de mando
            if not any(matches_title(role_text, t) for t in clean):
                continue  # trabaja allí, pero en otra área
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
