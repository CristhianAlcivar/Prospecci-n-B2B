"""Keep a company's web evidence in its own country.

A name like "Banco Pichincha" is also a bank in Peru and in Spain, and the
search engines happily mix them: a Lima job ad became an Ecuadorian
"vacante", a Peruvian vice-president landed in the contact roster. The
queries already say "Ecuador", so the only reliable tell left is the result's
host: a country-code domain (``.com.pe``, ``.es``) or the country subdomain a
job board or LinkedIn uses (``pe.linkedin.com``).

The rule is deliberately narrow: only hosts that NAME another country are
dropped. Generic hosts (``.com``, ``.org``, ``.net``) and the company's own
pages always stay — most real evidence lives there, and a ``.com`` page about
the right company is worth more than a perfect filter.

Pure functions, no I/O.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

from ..domain.entities.target_company import TargetCompany
from .ports.web_intel import SearchHit, WebIntel

logger = logging.getLogger("prospeccion.web_scope")

# The market the product prospects in (every research query says "Ecuador").
DEFAULT_COUNTRY = "ec"

# Country codes whose sites realistically carry a namesake of an Ecuadorian
# company: Spanish/Portuguese-speaking markets. Vanity ccTLDs used as generic
# domains (.io, .tv, .me, .ai, .co bare) are NOT here on purpose.
_COUNTRIES = frozenset({
    "ec", "pe", "mx", "ar", "cl", "bo", "ve", "uy", "py", "es", "pa", "cr", "gt",
    "hn", "sv", "ni", "do", "cu", "pr", "br", "pt", "co",
})
# Bare ".co" is sold worldwide as a ".com" alternative: Colombian only with a
# Colombian second level (empresa.com.co).
_AMBIGUOUS = frozenset({"co"})
_SECOND_LEVELS = frozenset({"com", "net", "org", "gov", "gob", "edu", "mil", "nom"})
# Sites that put the country in a subdomain (pe.linkedin.com/in/...).
_COUNTRY_SUBDOMAIN_SITES = ("linkedin.com", "computrabajo.com", "indeed.com")


def host_country(url_or_host: str) -> str | None:
    """Two-letter country a URL's host names, or None for a generic host."""
    raw = (url_or_host or "").strip().lower()
    host = urlparse(raw).netloc if "//" in raw else raw.split("/", 1)[0]
    host = host.split(":", 1)[0].removeprefix("www.")
    labels = [p for p in host.split(".") if p]
    if len(labels) < 2:
        return None
    for site in _COUNTRY_SUBDOMAIN_SITES:
        if host.endswith("." + site):
            sub = host[: -len(site) - 1].split(".")[-1]
            return sub if sub in _COUNTRIES else None
    tld = labels[-1]
    if tld not in _COUNTRIES:
        return None
    if tld in _AMBIGUOUS and not (len(labels) >= 3 and labels[-2] in _SECOND_LEVELS):
        return None
    return tld


def home_country(company: TargetCompany | None) -> str:
    """The company's country: its own domain's when that names one
    (acme.com.pe -> pe), otherwise the product's market."""
    return host_country((company.domain if company else "") or "") or DEFAULT_COUNTRY


def is_foreign(url: str, country: str) -> bool:
    found = host_country(url)
    return found is not None and found != country


def keep_local_hits(hits: list[SearchHit], country: str) -> list[SearchHit]:
    return [h for h in hits if not is_foreign(h.url, country)]


def scope_to_country(intel: WebIntel | None, country: str) -> WebIntel | None:
    """``intel`` without the external pages and results of other countries.
    The company's own pages (``source="site"``) are never touched."""
    if intel is None:
        return None
    pages = [p for p in intel.pages if p.source != "web" or not is_foreign(p.url, country)]
    hits = keep_local_hits(intel.hits, country)
    dropped = len(intel.pages) - len(pages) + len(intel.hits) - len(hits)
    if not dropped:
        return intel
    logger.info("web scope: dropped %d foreign (non-%s) result(s)", dropped, country)
    return WebIntel(
        pages=pages, error=intel.error, hits=hits, queries_run=intel.queries_run
    )
