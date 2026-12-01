"""No-API prospect discovery via web scraping (fallback when Apollo is off).

Turns the interest filter's keywords + locations into a list of candidate
**company domains**. It returns companies (not people) — the pipeline then
tech-detects each and scrapes the homepage for a public contact. Best-effort
and brittle vs. a real data provider, and it cannot produce a verified
people/decision-maker database (that needs Apollo).

Two things make this adapter subtle:

* **"Blocked", "nothing usable" and "found it" are THREE outcomes, not two.**
  DuckDuckGo answers its bot challenge with HTTP *202*, a success code, so
  ``raise_for_status()`` waves it through and the extractor returns an empty
  list — callers then report a confident "no encontré el dominio" when we never
  got to search at all. But the mirror-image mistake is just as wrong: an
  Ecuadorian PyME whose only hits are Facebook / LinkedIn / páginas amarillas
  (all dropped by ``_DENY`` **on purpose**) also yields an empty list, and that
  is not a block — it means the company has no website of its own. Only a real
  turn-away may abort the remaining queries. See :class:`_Status`.
* **We do not own a search-engine ladder.** :class:`HttpWebIntel` already has
  one (DuckDuckGo -> Startpage -> Mojeek -> Brave, per-engine cooldown, optional
  Serper API). It is injected here rather than re-implemented, so both adapters
  share one rate-limit budget against the same IP instead of fighting over it.
  ``container.py`` builds that ladder before the searchers and passes the same
  instance to both; without it this adapter is DuckDuckGo-only, and on a network
  where DDG challenges us that means no domains at all.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import unquote, urlparse

import httpx

from ...application.dto.external import ProspectFilters, ProspectHit, ProspectSearchResult
from ...application.ports.prospect_search import ProspectSearchPort
from ..tech_detection.signatures import extract_emails, extract_linkedin
from .safe_http import safe_get

logger = logging.getLogger("prospeccion.scraping")

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Platforms / aggregators / directories that are never the target company.
_DENY = (
    "duckduckgo.com", "google.", "bing.com", "youtube.com", "facebook.com",
    "linkedin.com", "twitter.com", "x.com", "instagram.com", "tiktok.com",
    "wikipedia.org", "wordpress.org", "wordpress.com", "amazon.", "yelp.",
    "glassdoor.", "indeed.", "crunchbase.com", "zoominfo.com", "pinterest.",
    "reddit.com", "medium.com", "github.com", "play.google.com",
    "apps.apple.com", "booking.com", ".gov", "t.co",
    # B2B review/listing directories (lists OF companies, not a company)
    "clutch.co", "g2.com", "capterra.", "trustpilot.", "sortlist.",
    "goodfirms.", "designrush.", "yellowpages.", "paginasamarillas.",
    "themanifest.com", "upcity.com", "expertise.com",
    # News/media: they WRITE about companies in a sector ("las 10 prepagadas
    # del país"), so they rank for sector queries but are not prospects.
    "forbes.", "bloomberg.", "reuters.com", "infobae.com", "cnn.", "bbc.",
    "elpais.com", "primicias.ec", "elcomercio.com", "eluniverso.com",
    "expreso.ec", "eltelegrafo.com.ec", "lahora.com.ec", "extra.ec",
    "vistazo.com", "ekosnegocios.com", "edicionmedica.ec", "revistalideres.ec",
    "gestion.pe", "elcomercio.pe", "larepublica.pe", "semana.com",
)

# The one engine this adapter drives itself; anything beyond it comes from the
# injected ladder (see the module docstring) so the engine list lives in ONE
# place instead of drifting between two adapters.
_DDG_ENDPOINT = "https://html.duckduckgo.com/html/"
_DDG_HOST = "html.duckduckgo.com"

# Codes that mean "we were turned away", not "nothing matched":
#   202 -> DuckDuckGo's bot challenge (a *success* code — the silent killer)
#   403 -> engine refuses this client/IP outright (Mojeek does this here)
#   429 -> explicit rate limit
_BLOCK_STATUSES = (202, 403, 429)

# Every results page links to the engine's own chrome (nav/help/settings) — and
# a captcha page links to little else. So the engine's own hosts can never count
# as evidence that it returned real hits, or every challenge page would read as
# "answered fine, everything was just filtered out".
_ENGINE_HOSTS = (
    "duckduckgo.com", "startpage.com", "mojeek.com", "brave.com", "google.com",
)


class _Status(str, Enum):
    """Why a search's domain list looks the way it does.

    THREE states, because ``[]`` has three very different causes and they need
    opposite reactions:

    * ``BLOCKED`` -> retry later / configure SEARCH_API_KEY; stop querying now.
    * ``NO_MATCH`` -> the engine answered; this company has no site of its own.
      Keep going: the next query (RUC, province) may still find one.
    * ``FAILED``   -> our network/the engine broke. Not a bot challenge.

    Collapsing NO_MATCH into BLOCKED is a real bug, not a nuance: it made
    ``find_candidates`` abort after ONE of its three queries, killing exactly
    the RUC and province queries most likely to surface a .ec domain.
    """

    OK = "ok"
    NO_MATCH = "no_match"
    BLOCKED = "blocked"
    FAILED = "failed"


class _SearchLadder:  # structural typing for HttpWebIntel
    """The single capability we borrow from the web-intel adapter: a query ->
    result URLs walk across several engines. Declared here so the dependency
    is visible and the real adapter stays untouched."""

    def _search_urls(self, query: str, dom: str) -> list[str]: ...


@dataclass(frozen=True)
class _SearchOutcome:
    """One search's domains *plus why the list looks the way it does*.

    ``status`` is the whole point of this type: without it "the engine
    challenged us", "the engine answered and this company has no site" and
    "the network broke" all collapse into ``[]``, and callers guess.
    """

    domains: list[str] = field(default_factory=list)
    status: _Status = _Status.NO_MATCH
    detail: str = ""  # already operator-readable (engine + status / exception)
    # Result hosts the engine DID return that `_DENY` dropped (facebook,
    # linkedin, páginas amarillas...). This is the evidence that proves the
    # engine answered: a captcha page has none.
    denied: tuple[str, ...] = ()

    @property
    def blocked(self) -> bool:
        """True ONLY for a real turn-away — the one case worth aborting for.

        Callers use this to stop firing queries, so widening it costs real
        results: anything else here silently deletes the searches that would
        have found the domain.
        """
        return self.status is _Status.BLOCKED

    def message(self) -> str:
        """Operator-facing explanation for an empty search — one per state,
        because "espera unos minutos" is useless advice for a company that
        simply has no website."""
        if self.status is _Status.BLOCKED:
            return (
                f"el buscador no devolvió resultados ({self.detail}): posible "
                "límite temporal o captcha del motor tras varias corridas "
                "seguidas — espera unos minutos y reintenta, o configura "
                "SEARCH_API_KEY para no depender del scraping"
            )
        if self.denied:
            return (
                "el buscador respondió correctamente, pero todos los resultados "
                f"son directorios o redes sociales ({', '.join(self.denied)}): "
                "esta empresa probablemente no tiene web propia"
            )
        if self.detail:
            return self.detail
        return "la búsqueda no encontró empresas — ajusta las palabras clave"


class WebScrapingProspectSearch(ProspectSearchPort):
    # Seconds between consecutive search-engine requests (be a polite client;
    # bursts get the whole pipeline rate-limited and every search returns
    # empty). A class attribute so tests can zero it, like HttpWebIntel's.
    _MIN_SEARCH_INTERVAL = 2.0

    def __init__(
        self,
        max_results: int = 15,
        timeout: float = 15.0,
        web_intel: _SearchLadder | None = None,
    ) -> None:
        self._max = max_results
        self._timeout = timeout
        self._last_search = 0.0
        # Multi-engine fallback (an HttpWebIntel), injected by `container.py`,
        # which passes the SAME instance it gives the research agent: building
        # one here instead would hand this adapter a second, private cooldown
        # table and no Serper key, so the two adapters would burn each other's
        # engines. Still defaulted to None because tests construct this adapter
        # bare — but a None ladder means DuckDuckGo-only, which on this network
        # means no results at all, so production must never leave it unset.
        self._web_intel = web_intel

    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        # Specific domains requested = "employees of this company" (the
        # /companies/discover flow). There is NO public employee database
        # without Apollo, so the honest best effort is the public contact
        # (email / LinkedIn) published on each company's own website.
        if filters.org_domains:
            return self._employee_fallback([d for d in filters.org_domains if d.strip()])

        query = self._build_query(filters)
        if not query:
            return ProspectSearchResult(
                provider="scraping",
                error=(
                    "Configura palabras clave (o industrias/ubicaciones) en el "
                    "filtro de interés para que el buscador encuentre empresas."
                ),
            )

        limit = min(max(filters.per_page, 1), self._max)
        outcome = self._search_domains(query, limit)
        if not outcome.domains:
            # Never a silent 0: say whether we were blocked or really found
            # nothing, because the two need opposite reactions.
            return ProspectSearchResult(provider="scraping", error=outcome.message())
        hits = [self._hit(d) for d in outcome.domains]
        return ProspectSearchResult(hits=hits, total=len(hits), provider="scraping")

    # --- find one company's website by name --------------------------
    def find_domain(self, name: str, hint: str = "") -> str | None:
        """Best-effort: web-search a company name and return its likely
        website domain (skips social/directory hosts). None if not found."""
        query = " ".join(p for p in (name, hint, "sitio web oficial") if p).strip()
        if not query:
            return None
        outcome = self._search_domains(query, 1)
        if not outcome.domains:
            # The port's contract is str | None, so a block and a genuine miss
            # look identical to the caller. This WARNING is the only place the
            # difference survives — without it the whole resolver route can be
            # dead for hours and nobody finds out.
            logger.warning(
                "domain search for %r returned nothing (%s)",
                name,
                outcome.detail or "sin resultados",
            )
            return None
        return outcome.domains[0]

    def find_candidates(
        self, name: str, ruc: str = "", province: str = "", limit: int = 6
    ) -> list[str]:
        """Several candidate website domains for a company, from Ecuador-biased
        queries (province, RUC, "Ecuador"). Returning a SHORTLIST — instead of
        the single first hit ``find_domain`` gives — lets a verifier (the LLM)
        pick the right one and avoid locking onto a foreign namesake."""
        queries = [
            " ".join(p for p in (name, "Ecuador", "sitio web oficial") if p),
            " ".join(p for p in (name, province, "Ecuador") if p),
        ]
        if ruc:
            queries.append(f"{name} RUC {ruc}")
        out: list[str] = []
        seen: set[str] = set()
        for query in queries:
            if not query.strip():
                continue
            outcome = self._search_domains(query, limit)
            for dom in outcome.domains:
                if dom not in seen:
                    seen.add(dom)
                    out.append(dom)
            if outcome.blocked:
                # Every engine is turning us away right now. Firing the
                # remaining queries would only dig the rate-limit hole deeper
                # and still return nothing, so stop early.
                logger.warning(
                    "candidate search for %r stopped: blocked (%s)", name, outcome.detail
                )
                break
            if len(out) >= limit:
                break
        return out[:limit]

    # --- search orchestration -----------------------------------------
    def _search_domains(self, query: str, limit: int) -> _SearchOutcome:
        """DuckDuckGo first, then the injected ladder as a second chance.

        DDG is tried first only because it costs nothing extra; on networks
        where it challenges us the ladder's other engines are what actually
        keeps this route alive.
        """
        primary = self._duckduckgo_domains(query, limit)
        if primary.domains:
            return primary

        fallback = self._ladder_domains(query, limit)
        if fallback is None:
            # No ladder to second-guess DuckDuckGo with, so its verdict is all
            # we know — block included. This is the only case where a DDG block
            # may abort the caller's remaining queries.
            return primary
        if fallback.domains:
            return fallback
        if fallback.status is _Status.FAILED:
            # The ladder crashed, so it has no verdict to offer. Fall back to
            # DuckDuckGo's, which is still the most useful thing we know.
            return _SearchOutcome(
                status=_Status.BLOCKED if primary.blocked else _Status.FAILED,
                detail=primary.detail or fallback.detail,
                denied=primary.denied,
            )
        # The ladder RAN and found no usable domain. That is a real answer about
        # this company, and it outranks a DuckDuckGo block: DDG answers 202 to
        # every request from some networks, so letting that abort the caller
        # would kill the remaining queries on every single lookup — the exact
        # bug this type exists to prevent. We are not blind, so do not cry
        # "blocked": the ladder parks its own rate-limited engines, which makes
        # those extra queries cheap. DDG's block is still logged as a WARNING by
        # `_duckduckgo_domains`, so the operator keeps that signal.
        return _SearchOutcome(
            status=_Status.NO_MATCH, denied=primary.denied or fallback.denied
        )

    def _duckduckgo_domains(self, query: str, limit: int) -> _SearchOutcome:
        self._throttle()
        try:
            resp = httpx.post(
                _DDG_ENDPOINT,
                data={"q": query},
                headers={"User-Agent": _UA, "Accept-Language": "es,en;q=0.8"},
                timeout=self._timeout,
                follow_redirects=True,
            )
        except Exception as exc:  # DNS/TLS/timeout: a transport fault, not a block
            logger.warning("web search failed at %s (%r): %s", _DDG_HOST, query, exc)
            return _SearchOutcome(
                status=_Status.FAILED, detail=f"búsqueda web falló: {exc}"
            )

        if resp.status_code in _BLOCK_STATUSES:
            # 202 is the poisonous one: httpx sees a 2xx, raise_for_status()
            # passes, and the empty body reads as "no results found".
            logger.warning(
                "web search BLOCKED at %s: HTTP %s (bot challenge / rate limit) for %r",
                _DDG_HOST,
                resp.status_code,
                query,
            )
            return _SearchOutcome(
                status=_Status.BLOCKED,
                detail=f"{_DDG_HOST} respondió HTTP {resp.status_code}",
            )
        try:
            resp.raise_for_status()
        except Exception as exc:  # real 4xx/5xx
            logger.warning("web search failed at %s (%r): %s", _DDG_HOST, query, exc)
            return _SearchOutcome(
                status=_Status.FAILED, detail=f"búsqueda web falló: {exc}"
            )

        domains, denied = self._split_domains(
            re.findall(r'href="([^"]+)"', resp.text), limit
        )
        if domains:
            return _SearchOutcome(domains=domains, status=_Status.OK)
        if denied:
            # The engine ANSWERED — these hosts prove it. `_DENY` dropped them
            # because they are directories/social, which is the whole point of
            # that list. Calling this a block would be a lie, and an expensive
            # one: it aborts the caller's remaining queries. This is the normal
            # shape of an Ecuadorian PyME with no site of its own.
            logger.info(
                "web search at %s answered for %r but every hit is a directory/"
                "social host (%s) — company likely has no website of its own",
                _DDG_HOST,
                query,
                ", ".join(denied),
            )
            return _SearchOutcome(status=_Status.NO_MATCH, denied=denied)
        # Zero result links of ANY kind (not even a denied one) on a 200 is a
        # captcha/interstitial in practice — a real "no matches" page still
        # ships result markup.
        logger.warning(
            "web search BLOCKED at %s: HTTP 200 with zero parseable results "
            "(captcha/challenge page) for %r",
            _DDG_HOST,
            query,
        )
        return _SearchOutcome(
            status=_Status.BLOCKED,
            detail=f"{_DDG_HOST} respondió HTTP 200 sin resultados",
        )

    def _ladder_domains(self, query: str, limit: int) -> _SearchOutcome | None:
        """Retry through HttpWebIntel's multi-engine ladder, if one was given.
        ``None`` means "no ladder to ask" — which is NOT the same as a ladder
        that ran and found nothing, and the caller must not conflate them.

        Borrowed by composition: that adapter owns the engine order, the
        per-engine cooldown and the Serper API preference. Duplicating any of
        it here would double this process's request rate against engines that
        already challenge us.
        """
        if self._web_intel is None:
            return None
        search_urls = getattr(self._web_intel, "_search_urls", None)
        if not callable(search_urls):
            return None  # an intel adapter without a ladder to lend
        self._throttle()  # our own clock too, so the ladder never bursts behind us
        try:
            # dom="" -> no site to exclude: the domain is what we are hunting for.
            urls = search_urls(query, "")
        except Exception as exc:
            logger.warning("fallback search ladder failed for %r: %s", query, exc)
            return _SearchOutcome(
                status=_Status.FAILED, detail=f"búsqueda de respaldo falló: {exc}"
            )
        # The ladder already applied `_DENY` itself, so anything it hands back is
        # a real candidate and `denied` is always empty here — we cannot recover
        # that evidence from this leg.
        domains, denied = self._split_domains(urls, limit)
        if not domains:
            # The ladder swallows its own per-engine reasons, so we cannot tell
            # "all engines cooling down" from "genuinely nothing" — never guess
            # a block, since that would abort the caller's remaining queries.
            logger.warning("fallback search ladder found no usable domain for %r", query)
            return _SearchOutcome(status=_Status.NO_MATCH, denied=denied)
        return _SearchOutcome(domains=domains, status=_Status.OK)

    # --- employee discovery without Apollo ---------------------------
    def _employee_fallback(self, domains: list[str]) -> ProspectSearchResult:
        hits: list[ProspectHit] = []
        misses: list[str] = []
        for raw in domains:
            dom = self._domain_of(raw) or raw.strip().lower()
            if not dom:
                continue
            contact = self._homepage_contact(dom)
            if contact is not None:
                hits.append(contact)
            else:
                misses.append(dom)
        if hits:
            return ProspectSearchResult(hits=hits, total=len(hits), provider="scraping")
        target = ", ".join(misses) or "el dominio indicado"
        return ProspectSearchResult(
            provider="scraping",
            error=(
                "Sin APOLLO_API_KEY no hay base de datos de empleados. Intenté "
                f"extraer el contacto público de la web de {target} y no encontré "
                "email ni LinkedIn. Configura Apollo (plan de pago) para buscar "
                "personas reales por cargo."
            ),
        )

    def _homepage_contact(self, dom: str) -> ProspectHit | None:
        """The company's own published contact (email/LinkedIn), or None."""
        for url in (f"https://{dom}", f"http://{dom}"):
            try:
                resp = safe_get(url, headers={"User-Agent": _UA}, timeout=self._timeout)
            except Exception:  # unreachable via this scheme; try the next
                continue
            emails = extract_emails(resp.text)
            linkedin = extract_linkedin(resp.text)
            if not emails and not linkedin:
                return None  # page loads but publishes no extractable contact
            name = dom.split(".")[0].replace("-", " ").title()
            return ProspectHit(
                name=name,
                title="Contacto general (web)",
                company=name,
                company_domain=dom,
                email=emails[0] if emails else None,
                linkedin_url=linkedin,
            )
        return None

    # --- helpers ----------------------------------------------------
    @staticmethod
    def _build_query(f: ProspectFilters) -> str:
        # Industries are already folded into keywords by the use case.
        parts = ([f.keywords] if f.keywords else []) + list(f.org_locations)
        return " ".join(p for p in parts if p).strip()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_search
        if elapsed < self._MIN_SEARCH_INTERVAL:
            time.sleep(self._MIN_SEARCH_INTERVAL - elapsed)
        self._last_search = time.monotonic()

    def _extract_domains(self, html: str, limit: int) -> list[str]:
        """Usable company domains from a search-results page."""
        return self._split_domains(re.findall(r'href="([^"]+)"', html), limit)[0]

    def _domains_from_urls(self, hrefs: list[str], limit: int) -> list[str]:
        """Usable company domains from already-extracted result URLs."""
        return self._split_domains(hrefs, limit)[0]

    def _split_domains(
        self, hrefs: list[str], limit: int
    ) -> tuple[list[str], tuple[str, ...]]:
        """Split result hosts into (usable company domains, hosts `_DENY` cut).

        Returning the denied hosts instead of dropping them silently is what
        makes the three-state outcome possible: both "usable" and "denied" empty
        means the engine gave us NO results (a challenge page), while a non-empty
        "denied" proves it answered and the company just has no site of its own.
        """
        out: list[str] = []
        denied: list[str] = []
        seen: set[str] = set()
        # DuckDuckGo's HTML results are direct hrefs; older builds wrap them in a
        # /l/?uddg=<encoded> redirect. Support both.
        for href in hrefs:
            url = href
            redirect = re.search(r"uddg=([^&\"']+)", href)
            if redirect:
                url = unquote(redirect.group(1))
            if not url.startswith("http"):
                continue
            dom = self._domain_of(url)
            if not dom or dom in seen or self._is_engine_host(dom):
                continue  # the engine's own chrome is on the captcha page too
            seen.add(dom)
            if self._is_denied(dom):
                denied.append(dom)
                continue
            out.append(dom)
            if len(out) >= limit:
                break
        return out, tuple(denied)

    @staticmethod
    def _is_engine_host(domain: str) -> bool:
        return any(
            domain == host or domain.endswith("." + host) for host in _ENGINE_HOSTS
        )

    @staticmethod
    def _domain_of(url: str) -> str | None:
        try:
            net = urlparse(url if "//" in url else f"https://{url}").netloc.lower()
        except Exception:
            return None
        if net.startswith("www."):
            net = net[4:]
        return net.split(":")[0] or None

    @staticmethod
    def _is_denied(domain: str) -> bool:
        for bad in _DENY:
            if bad.startswith("."):  # TLD/suffix, e.g. ".gov"
                if domain.endswith(bad):
                    return True
            elif bad.endswith("."):  # brand prefix, e.g. "google."
                if domain.startswith(bad) or ("." + bad) in domain:
                    return True
            elif domain == bad or domain.endswith("." + bad):  # exact host / subdomain
                return True
        return False

    def _hit(self, domain: str) -> ProspectHit:
        dom = self._domain_of(domain) or domain.strip().lower()
        name = dom.split(".")[0].replace("-", " ").title() if dom else domain
        return ProspectHit(name=name, company=name, company_domain=dom)
