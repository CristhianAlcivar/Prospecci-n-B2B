"""PeopleScrapeAgent — pull a company's officials/team from PUBLIC web pages.

Three public channels feed one extraction: the company's own site (team /
"quiénes somos" / leadership pages), public web mentions of its executives, and
the public LinkedIn profiles a search engine lists for the company. The LLM
extracts the named people and their roles WITH the source URL.

LinkedIn itself is never visited (ToS): for that channel the evidence is only
what the search engine shows about each profile (title + snippet). Apollo
remains the licensed source for the full employee roster.

Nothing the model returns is trusted blindly: a person is kept only when the
name literally appears in the evidence it was given (see ``_grounded``).

Best-effort and offline-safe: with no WebIntel / FakeLLM it returns nothing.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote
from dataclasses import dataclass

from ...domain.entities.target_company import TargetCompany
from ..llm_json import extract_json_object
from ..passages import select_passages
from ..ports.llm import LLMPort
from ..ports.web_intel import SearchHit, WebIntel, WebIntelPort
from ..web_scope import DEFAULT_COUNTRY, home_country, keep_local_hits, scope_to_country

from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.people_scrape")

_SYSTEM = (
    "Eres un analista que extrae personas (funcionarios, directivos, ejecutivos, "
    "equipo) mencionadas EXPLÍCITAMENTE en páginas web públicas. Respondes SIEMPRE "
    "con JSON válido y nada más. NUNCA inventes nombres: solo los que aparezcan "
    "literalmente en la evidencia."
)

_PAGE_CHARS = 3000
_MAX_PAGES = 8
_MAX_SNIPPETS = 10
_MAX_PROFILES = 10
# People looked up one by one when their role is unknown (a search each).
_MAX_DETAILS = 8
_DETAIL_HITS = 5

_DETAIL_SYSTEM = (
    "Eres un analista que completa la ficha de contactos de una empresa SOLO con "
    "lo que la evidencia dice explícitamente de cada persona. Respondes SIEMPRE "
    "con JSON válido y nada más. Lo que la evidencia no dice va como null."
)
# Names sit next to their role: pick the passages that mention roles.
_ROLE_KEYWORDS = (
    "gerente", "director", "directora", "presidente", "presidenta", "ceo", "cfo",
    "cio", "cto", "coo", "fundador", "fundadora", "jefe", "jefa", "vicepresidente",
    "vicepresidenta", "ejecutivo", "ejecutiva", "coordinador", "coordinadora",
    "head", "lider", "equipo directivo", "directorio", "nuestro equipo", "socio",
    "representante legal", "experiencia del cliente", "servicio al cliente",
)


# URL/title markers of the page that lists a company's management. On a real
# site it sits two menus deep ("conoce tu banco > alta dirección"), so the
# homepage crawl rarely reaches it and it has to be searched for.
_LEADERSHIP_MARKERS = (
    "alta-direccion", "alta direccion", "directorio", "gobierno-corporativo",
    "gobierno corporativo", "equipo-directivo", "equipo directivo", "equipo-gerencial",
    "equipo gerencial", "nuestro-equipo", "nuestro equipo", "gerencia", "autoridades",
    "leadership", "management", "/equipo", "/team",
)


# Seconds a company's extraction is reused (see ``_recent``). Process-wide on
# purpose: the roster and the investigation hold different agent instances.
_CACHE_TTL = 600.0
_CACHE: dict[tuple[str, str], tuple[float, list]] = {}
_CACHE_LOCK = threading.Lock()
# One extraction per company at a time: the roster and the investigation run
# side by side and ask for the same people — the second waits and reuses.
_IN_FLIGHT: dict[tuple[str, str], threading.Lock] = {}


@dataclass
class ScrapedPerson:
    name: str
    title: str | None = None
    source_url: str | None = None
    # Set when the person came from a public LinkedIn profile result.
    linkedin_url: str | None = None
    department: str | None = None
    location: str | None = None


def _fold(text: str) -> str:
    """Lowercase, accent-free form for comparing names against evidence."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def profile_queries(company_name: str) -> list[str]:
    """Búsquedas de perfiles de LinkedIn de una empresa, SIN operadores.

    Probado en vivo (dic. 2026): DuckDuckGo pide captcha en cuanto la consulta
    lleva ``site:`` y Bing ignora ``site:`` y devuelve resultados al azar; la
    consulta llana la responden los dos, y ``profile_hits`` ya se queda solo
    con las URLs ``linkedin.com/in/...``. Dos consultas por mando (gerencia y
    dirección): son los perfiles que alimentan el mapa de decisores."""
    name = (company_name or "").strip()
    return [f"{name} gerente linkedin", f"{name} director linkedin"] if name else []


class PeopleScrapeAgent:
    def __init__(self, llm: LLMPort, web_intel: WebIntelPort | None = None) -> None:
        self._llm = llm
        self._web = web_intel

    def extract(
        self,
        company: TargetCompany,
        *,
        limit: int = 25,
        dossier: WebIntel | None = None,
    ) -> list[ScrapedPerson]:
        """``dossier``: pages another pass of the same investigation already
        read (its site crawl + decision-maker search). Reused when it has
        pages, so the site is not crawled twice in one click."""
        cache_key = (_fold(company.domain or ""), _fold(company.name or ""))
        cached = self._recent(cache_key)
        if cached is not None:
            return cached[:limit]
        with _CACHE_LOCK:
            flight = _IN_FLIGHT.setdefault(cache_key, threading.Lock())
        with flight:
            cached = self._recent(cache_key)  # another pass just finished it
            if cached is not None:
                return cached[:limit]
            return self._extract(company, cache_key, limit=limit, dossier=dossier)

    def _extract(
        self,
        company: TargetCompany,
        cache_key: tuple[str, str],
        *,
        limit: int,
        dossier: WebIntel | None,
    ) -> list[ScrapedPerson]:
        # The site/web dossier and the profile search do not depend on each
        # other and are both mostly waiting: gather them side by side.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="people") as pool:
            profiles_job = pool.submit(self._profiles, company)
            if dossier is None or not dossier.pages:
                dossier = self._collect(company)
            elif not any(self._is_leadership(p) for p in dossier.pages):
                # A reused dossier was gathered for the SALES topics: it
                # rarely holds the page that names the management team.
                dossier = self._with_leadership_page(company, dossier)
            profiles = profiles_job.result()
        if dossier is None:
            dossier = WebIntel()
        if not (dossier.pages or dossier.hits or profiles):
            return []
        evidence = self._evidence(dossier, profiles)
        data = self._ask(company, evidence)
        if not data:
            return []
        haystack = _fold(evidence)
        profile_urls = {h.url.lower(): h.url for h in profiles}
        out: list[ScrapedPerson] = []
        seen: set[str] = set()
        for raw in data.get("personas") or []:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("nombre") or "").strip()
            key = name.lower()
            # Guard against the model echoing the company name or junk.
            if not name or len(name) < 4 or key in seen or " " not in name:
                continue
            if company.name.strip().lower() in key:
                continue
            if not self._grounded(name, haystack):
                logger.info("people scrape dropped ungrounded name %r", name)
                continue
            seen.add(key)
            source_url = (
                (str(raw.get("fuente")).strip()[:500] or None) if raw.get("fuente") else None
            )
            out.append(
                ScrapedPerson(
                    name=name[:160],
                    title=(str(raw.get("cargo")).strip()[:160] or None)
                    if raw.get("cargo")
                    else None,
                    source_url=source_url,
                    linkedin_url=self._own_profile(name, source_url, profile_urls),
                )
            )
            if len(out) >= limit:
                break
        self._fill_details(company.name, out, home_country(company))
        if out:  # an empty pass may be a search that failed: let it retry
            with _CACHE_LOCK:
                _CACHE[cache_key] = (time.monotonic(), list(out))
        return out

    # --- per-person detail ------------------------------------------------
    def detail(
        self, company_name: str, names: list[str], country: str = DEFAULT_COUNTRY
    ) -> dict[str, ScrapedPerson]:
        """Role, area and city of each named person at the company, from what
        the web says about them: one search per person, side by side, then one
        extraction. A field is kept only when its words are in THAT person's
        results — and never from another country's site (a namesake at the
        company's foreign homonym). Keyed by the name as given; unknown
        people are absent."""
        names = [n for n in dict.fromkeys(n.strip() for n in names) if n][:_MAX_DETAILS]
        if self._web is None or not names or not (company_name or "").strip():
            return {}
        queries = [f'"{n}" "{company_name}" cargo LinkedIn' for n in names]
        try:
            per_person = self._web.person_hits(queries, limit=_DETAIL_HITS)
        except Exception as exc:  # best-effort
            logger.warning("person detail search failed for %s: %s", company_name, exc)
            return {}
        evidence = {
            name: [h for h in keep_local_hits(hits, country) if h.title or h.snippet]
            for name, hits in zip(names, per_person)
        }
        evidence = {name: hits for name, hits in evidence.items() if hits}
        if not evidence:
            return {}
        blocks = [
            f"### {name}\n"
            + wrap_untrusted("\n".join(
                f"- {h.url} — " + " — ".join(filter(None, (h.title, h.snippet))) for h in hits
            ))
            for name, hits in evidence.items()
        ]
        prompt = (
            f"## EMPRESA\n{company_name}\n\n## RESULTADOS POR PERSONA\n"
            + "\n\n".join(blocks)
            + "\n\n## TAREA\nPara cada persona indica su cargo ACTUAL en "
            f"{company_name}, su área y su ciudad, copiados de sus resultados. Usa null "
            "cuando el resultado no lo diga de ESA persona: no deduzcas el cargo de una "
            "vacante que publicó, de un homónimo ni de otra persona mencionada. "
            "Devuelve SOLO este JSON:\n"
            '{ "personas": [{"nombre": "...", "cargo": "... o null", "area": "... o null", '
            '"ubicacion": "... o null", "fuente": "url o null"}] }'
        )
        try:
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_DETAIL_SYSTEM), temperature=0.1, max_tokens=900
            )
        except Exception as exc:
            logger.warning("person detail LLM failed for %s: %s", company_name, exc)
            return {}
        by_fold = {_fold(n): n for n in evidence}
        out: dict[str, ScrapedPerson] = {}
        for row in (extract_json_object(raw) or {}).get("personas") or []:
            if not isinstance(row, dict):
                continue
            name = by_fold.get(_fold(str(row.get("nombre") or "").strip()))
            if name is None:
                continue
            hits = evidence[name]
            haystack = _fold(" ".join(f"{h.title or ''} {h.snippet or ''}" for h in hits))

            def said(key: str) -> str | None:
                value = str(row.get(key) or "").strip()
                if not value or value.lower() in ("null", "none"):
                    return None
                return value[:160] if self._grounded(value, haystack) else None

            person = ScrapedPerson(
                name=name,
                title=said("cargo"),
                department=said("area"),
                location=said("ubicacion"),
            )
            if not (person.title or person.department or person.location):
                continue
            urls = {h.url.rstrip("/").lower(): h.url for h in hits}
            person.source_url = urls.get(str(row.get("fuente") or "").strip().rstrip("/").lower())
            person.linkedin_url = self._own_profile(
                name, person.source_url, {u: v for u, v in urls.items() if "/in/" in u}
            )
            out[name] = person
        return out

    def _fill_details(
        self, company_name: str, people: list[ScrapedPerson], country: str = DEFAULT_COUNTRY
    ) -> None:
        """Look up the people the extraction named but could not place: a
        public profile result gives a name and little else."""
        missing = [p for p in people if not p.title][:_MAX_DETAILS]
        if not missing:
            return
        found = self.detail(company_name, [p.name for p in missing], country)
        for p in missing:
            extra = found.get(p.name)
            if extra is None:
                continue
            p.title = extra.title
            p.department = extra.department
            p.location = extra.location
            p.source_url = p.source_url or extra.source_url
            p.linkedin_url = p.linkedin_url or extra.linkedin_url

    @staticmethod
    def _recent(key: tuple[str, str]) -> list[ScrapedPerson] | None:
        """What a pass moments ago already found for this company. Promoting
        an account and investigating it both ask for its people within the
        same click; the second answer would cost the same searches again."""
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
            if hit is None or time.monotonic() - hit[0] > _CACHE_TTL:
                _CACHE.pop(key, None)
                return None
            return list(hit[1])

    @staticmethod
    def _grounded(name: str, haystack: str) -> bool:
        """Every word of the name appears in the evidence. A model told not to
        invent still does, and an invented person is worse than a missing one."""
        words = [w for w in re.sub(r"[^\w\s]", " ", _fold(name)).split() if len(w) > 2]
        return bool(words) and all(w in haystack for w in words)

    @staticmethod
    def _own_profile(name: str, source_url: str | None, profiles: dict[str, str]) -> str | None:
        """The profile URL only when it is this person's. A profile's snippet
        often quotes a post about somebody else (the new CEO), and that person
        must not inherit the poster's LinkedIn link."""
        url = profiles.get((source_url or "").rstrip("/").lower())
        if url is None:
            return None
        slug = _fold(unquote(url.rsplit("/in/", 1)[-1]))
        return url if any(len(w) > 2 and w in slug for w in _fold(name).split()) else None

    @staticmethod
    def _is_leadership(page) -> bool:
        if page.source == "web":
            return False
        text = _fold(f"{page.url} {page.title or ''}")
        return any(m in text for m in _LEADERSHIP_MARKERS)

    @staticmethod
    def _leadership_query(company: TargetCompany) -> str:
        return f"site:{company.domain} alta dirección equipo gerencial gerente general directorio"

    def _with_leadership_page(self, company: TargetCompany, dossier: WebIntel) -> WebIntel:
        """``dossier`` plus the company's own management page, searched on its
        site (one query). Best-effort: the dossier comes back as it was when
        nothing new is found."""
        if self._web is None or not company.domain:
            return dossier
        try:
            found = self._web.collect(
                company.domain, search_queries=[self._leadership_query(company)], max_pages=1
            )
        except Exception as exc:  # best-effort
            logger.warning("leadership page search failed for %s: %s", company.domain, exc)
            return dossier
        found = scope_to_country(found, home_country(company))
        known = {p.url.rstrip("/") for p in dossier.pages}
        found.pages = [p for p in found.pages if p.url.rstrip("/") not in known]
        return dossier.merged(found)

    def _collect(self, company: TargetCompany) -> WebIntel | None:
        if self._web is None or not company.domain:
            return None
        # Plain-language queries on purpose: long boolean OR chains come back
        # with annual-report PDFs, while "who runs X" surfaces the management
        # page and the press notes that name people WITH their role.
        queries = [
            f"{company.name} Ecuador equipo gerencial: gerente general, gerentes y "
            "directores (nombres y cargos)",
            self._leadership_query(company),
            f"{company.name} Ecuador gerente de servicio al cliente, experiencia del "
            "cliente o tecnología (nombre)",
        ]
        try:
            intel = self._web.collect(
                company.domain, search_queries=queries, max_pages=_MAX_PAGES
            )
        except Exception as exc:  # best-effort
            logger.warning("people scrape web intel failed for %s: %s", company.domain, exc)
            return None
        return scope_to_country(intel, home_country(company))

    def _profiles(self, company: TargetCompany) -> list[SearchHit]:
        """Public LinkedIn profiles a search engine lists for the company."""
        if self._web is None or not (company.name or "").strip():
            return []
        try:
            hits = self._web.profile_hits(profile_queries(company.name), limit=_MAX_PROFILES)
        except Exception as exc:  # best-effort
            logger.warning("people scrape profile search failed for %s: %s", company.name, exc)
            return []
        # pe.linkedin.com/in/... is the homonym company's staff.
        local = keep_local_hits(hits, home_country(company))
        return [h for h in local if h.title or h.snippet]

    @classmethod
    def _evidence(cls, dossier: WebIntel, profiles: list[SearchHit]) -> str:
        blocks: list[str] = []
        pages = []
        # The management page first: a reused dossier holds more pages than
        # are read here, and the one that names the people must not be cut.
        ordered = sorted(dossier.pages, key=lambda p: 0 if cls._is_leadership(p) else 1)
        for p in ordered[:_MAX_PAGES]:
            head = f"### {p.url}" + (f" — {p.title}" if p.title else "")
            pages.append(f"{head}\n{wrap_untrusted(select_passages(p.text, _ROLE_KEYWORDS, _PAGE_CHARS))}")
        if pages:
            blocks.append("## PÁGINAS LEÍDAS (evidencia)\n" + "\n\n".join(pages))
        snippets = [
            f"- {h.url} — " + " — ".join(filter(None, (h.title, h.snippet)))
            for h in dossier.hits[:_MAX_SNIPPETS]
            if h.title or h.snippet
        ]
        if snippets:
            blocks.append(
                "## RESULTADOS DE BÚSQUEDA (evidencia)\n" + wrap_untrusted("\n".join(snippets))
            )
        social = [
            f"- {h.url} — " + " — ".join(filter(None, (h.title, h.snippet)))
            for h in profiles[:_MAX_PROFILES]
        ]
        if social:
            blocks.append(
                "## PERFILES PÚBLICOS DE LINKEDIN (título y extracto del buscador)\n"
                + wrap_untrusted("\n".join(social))
            )
        return "\n\n".join(blocks)

    def _ask(self, company: TargetCompany, evidence: str) -> dict | None:
        prompt = (
            f"## EMPRESA\n{company.name} ({company.domain})\n\n"
            + evidence
            + "\n\n## TAREA\nExtrae las PERSONAS (funcionarios/directivos/ejecutivos/equipo) "
            "mencionadas con nombre y apellido en la evidencia, con su cargo y la URL "
            "donde aparecen. SOLO nombres reales presentes en el texto; NO inventes. "
            f"De los perfiles de LinkedIn incluye SOLO a quienes el título o el extracto "
            f"indique que trabajan ACTUALMENTE en {company.name}; descarta homónimos, "
            "ex-empleados y personas de otras empresas, y usa como fuente la URL del perfil. "
            "Devuelve SOLO este JSON:\n"
            '{ "personas": [{"nombre": "Nombre Apellido", "cargo": "cargo o null", '
            '"fuente": "url o null"}] }\n'
            "Si no hay personas, devuelve personas: []."
        )
        try:
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.1, max_tokens=1800
            )
        except Exception as exc:
            logger.warning("people scrape LLM failed for %s: %s", company.domain, exc)
            return None
        return extract_json_object(raw)
