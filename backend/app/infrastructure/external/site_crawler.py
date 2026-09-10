"""HTTP web-intel adapter: deep-crawl a company site + read search results.

Gives the research agent real evidence instead of a single homepage:
  * the homepage plus the most informative internal pages (about/services/
    team/contact...), same-domain only, capped;
  * optionally, the top accessible pages returned by a web search for extra
    queries (news/mentions), excluding social networks and directories. The
    search prefers the API (Serper) when configured and otherwise scrapes
    DuckDuckGo / Mojeek / Brave, parking rate-limited engines individually.

Everything is best-effort with short timeouts; a dead page is skipped, never
fatal. Crawling stays ToS-friendly: the company's OWN website plus public
pages a search engine already lists — no LinkedIn/social scraping.
"""
from __future__ import annotations

import logging
import re
import time
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from ...application.ports.web_intel import PageContent, WebIntel, WebIntelPort
from ..tech_detection.signatures import extract_title, extract_visible_text
from .web_scraping_search import _DENY, _UA

logger = logging.getLogger("prospeccion.webintel")

# Internal paths worth reading, most informative first.
_PRIORITY = (
    "nosotros", "quienes", "about", "empresa", "company",
    "servicios", "services", "soluciones", "solutions", "productos", "products",
    "clientes", "customers", "casos", "cases",
    "equipo", "team", "contacto", "contact",
)

# Links that are never content pages.
_SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip",
             ".mp4", ".css", ".js", ".ico", ".xml", ".webmanifest")

_HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\'#]+)["\']', re.IGNORECASE)

# A bot challenge does not always arrive as an error code. Startpage answers
# 303 -> /sp/captcha-block, and that page is a plain HTTP 200: raise_for_status
# passes, `_filter_urls` harvests the challenge page's OWN promo links
# (startmail.com, mastodon.social) as if they were results, and `_scrape_urls`
# returns happy — so the engine never gets parked, the ladder never falls
# through to the next one, and the junk ends up stored as research evidence.
# Matched against the URL PATH only: the search terms ride in the query string,
# and a prospect called "Captcha SA" must not park a healthy engine.
_BLOCK_PATHS = ("captcha", "/sorry", "challenge", "blocked", "denied")


class HttpWebIntel(WebIntelPort):
    # Seconds between search-engine requests (same politeness rule as the
    # prospect scraper — bursts get every search rate-limited to empty).
    _MIN_SEARCH_INTERVAL = 3.0
    # Once an engine rate-limits this IP (DuckDuckGo answers HTTP 202 with
    # zero results) the limit lasts on the order of tens of minutes — park
    # THAT engine and keep using the others instead of burning time on
    # empty replies.
    _RATE_LIMIT_COOLDOWN = 900.0
    # Preference order: (endpoint, HTTP method, query param). DuckDuckGo
    # takes POST on its html/lite endpoints; the rest are plain GET.
    # Different operators enforce separate rate limits, so when one
    # challenges, the next often still answers. Startpage serves Google
    # results as server-rendered HTML with direct links.
    _SEARCH_ENGINES = (
        ("https://html.duckduckgo.com/html/", "post", "q"),
        ("https://lite.duckduckgo.com/lite/", "post", "q"),
        ("https://www.startpage.com/sp/search", "get", "query"),
        ("https://www.mojeek.com/search", "get", "q"),
        ("https://search.brave.com/search", "get", "q"),
    )
    # Result pages never live on the engines' own hosts.
    _ENGINE_HOSTS = ("duckduckgo.com", "startpage.com", "mojeek.com", "brave.com")

    def __init__(
        self,
        timeout: float = 8.0,
        max_external_pages: int = 3,
        page_text_chars: int = 2200,
        search_api=None,
    ) -> None:
        self._timeout = timeout
        self._max_external = max_external_pages
        self._chars = page_text_chars
        self._last_search = 0.0
        # Optional real search API (SerperSearch-compatible: ``result_urls``).
        # Scraping engines rate-limit after 2-3 queries, so with a key the
        # API is the primary source and scraping only the fallback.
        self._search_api = search_api
        # Per-engine rate-limit parking (endpoint -> monotonic deadline).
        self._cooldowns: dict[str, float] = {}

    # --- port ---------------------------------------------------------
    def collect(
        self,
        domain: str,
        *,
        search_queries: list[str] | None = None,
        max_pages: int = 5,
    ) -> WebIntel:
        intel = WebIntel()
        dom = self._clean_domain(domain)
        if not dom:
            intel.error = "dominio vacío"
            return intel

        home_url, home_html = self._fetch_home(dom)
        if home_html:
            intel.pages.append(self._page(home_url, home_html, "site"))
            for url in self._internal_links(home_html, home_url, dom)[: max(0, max_pages - 1)]:
                html = self._get(url)
                if html:
                    intel.pages.append(self._page(url, html, "site"))
        else:
            intel.error = f"sitio {dom} inaccesible"

        for query in (search_queries or [])[:2]:
            for url in self._search_urls(query, dom):
                if len([p for p in intel.pages if p.source == "web"]) >= self._max_external:
                    break
                html = self._get(url)
                if html:
                    intel.pages.append(self._page(url, html, "web"))

        return intel

    # --- company site -------------------------------------------------
    def _fetch_home(self, dom: str) -> tuple[str, str | None]:
        for url in (f"https://{dom}", f"http://{dom}"):
            html = self._get(url)
            if html:
                return url, html
        return f"https://{dom}", None

    def _internal_links(self, html: str, base_url: str, dom: str) -> list[str]:
        """Same-domain content links from the homepage, informative first."""
        ranked: list[tuple[int, str]] = []
        seen: set[str] = set()
        for href in _HREF_RE.findall(html):
            href = href.strip()
            if href.startswith(("mailto:", "tel:", "javascript:")):
                continue
            url = urljoin(base_url, href)
            parsed = urlparse(url)
            host = parsed.netloc.lower().removeprefix("www.")
            if not parsed.scheme.startswith("http") or host != dom:
                continue
            path = parsed.path.rstrip("/").lower()
            if not path or path.endswith(_SKIP_EXT):
                continue  # homepage again / assets
            key = f"{host}{path}"
            if key in seen:
                continue
            seen.add(key)
            rank = next((i for i, kw in enumerate(_PRIORITY) if kw in path), len(_PRIORITY))
            ranked.append((rank, f"{parsed.scheme}://{parsed.netloc}{parsed.path}"))
        ranked.sort(key=lambda t: t[0])
        return [url for _rank, url in ranked]

    # --- external search results ---------------------------------------
    def _search_urls(self, query: str, dom: str) -> list[str]:
        """Top result URLs for a query, skipping the company's own site
        (already crawled), social platforms and directories. Prefers the
        search API (reliable) and falls back to engine scraping."""
        return self._api_urls(query, dom) or self._scrape_urls(query, dom)

    def _api_urls(self, query: str, dom: str) -> list[str]:
        if self._search_api is None:
            return []
        try:
            urls = self._search_api.result_urls(query, limit=self._max_external + 2)
        except Exception as exc:  # quota/auth/network -> fall back to scraping
            logger.info("search API failed (%s): %s", query, exc)
            return []
        return self._filter_urls(urls, dom)

    def _scrape_urls(self, query: str, dom: str) -> list[str]:
        now = time.monotonic()
        engines = [
            eng for eng in self._SEARCH_ENGINES if self._cooldowns.get(eng[0], 0.0) <= now
        ]
        if not engines:
            logger.info("web search skipped (rate-limit cooldown): %s", query)
            return []
        for endpoint, method, param in engines:
            elapsed = time.monotonic() - self._last_search
            if elapsed < self._MIN_SEARCH_INTERVAL:
                time.sleep(self._MIN_SEARCH_INTERVAL - elapsed)
            self._last_search = time.monotonic()
            try:
                resp = self._engine_request(endpoint, method, param, query)
                turned_away = self._block_reason(resp)
                if turned_away:  # bot challenge / rate limit
                    logger.warning(
                        "web search BLOCKED at %s (%s) for %r",
                        endpoint,
                        turned_away,
                        query,
                    )
                    self._cooldowns[endpoint] = time.monotonic() + self._RATE_LIMIT_COOLDOWN
                    continue
                resp.raise_for_status()
            except Exception as exc:
                logger.info("web search failed at %s (%s): %s", endpoint, query, exc)
                continue
            urls = self._filter_urls(_HREF_RE.findall(resp.text), dom)
            if urls:
                return urls
        logger.warning("web search: no engine returned results for %r", query)
        return []

    @staticmethod
    def _block_reason(resp: httpx.Response) -> str | None:
        """Why this response is a turn-away rather than results, or None.

        Two shapes, and the second is the one that hurt: the documented
        rate-limit codes (202 especially — httpx sees a 2xx and nothing flags
        it), and a *successful* response that redirected us onto a challenge
        page. Only the path is inspected, see ``_BLOCK_PATHS``.
        """
        if resp.status_code in (202, 403, 429):
            return f"HTTP {resp.status_code}"
        if resp.status_code >= 400:
            return None  # a real error: raise_for_status reports it as failure
        path = urlparse(str(resp.url)).path.lower()
        marker = next((m for m in _BLOCK_PATHS if m in path), None)
        return f"HTTP {resp.status_code} → {marker}" if marker else None

    def _engine_request(
        self, endpoint: str, method: str, param: str, query: str
    ) -> httpx.Response:
        headers = {"User-Agent": _UA, "Accept-Language": "es,en;q=0.8"}
        if method == "post":
            return httpx.post(
                endpoint,
                data={param: query},
                headers=headers,
                timeout=self._timeout,
                follow_redirects=True,
            )
        return httpx.get(
            endpoint,
            params={param: query},
            headers=headers,
            timeout=self._timeout,
            follow_redirects=True,
        )

    def _filter_urls(self, hrefs: list[str], dom: str) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for href in hrefs:
            href = self._unwrap_redirect(href.strip())
            if not href.startswith("http"):
                continue
            host = urlparse(href).netloc.lower().removeprefix("www.")
            if not host or host in seen or host == dom or self._denied(host):
                continue
            if any(host == eh or host.endswith("." + eh) for eh in self._ENGINE_HOSTS):
                continue  # the engine's own nav/help links
            if href.lower().endswith(_SKIP_EXT):
                continue
            seen.add(host)
            out.append(href)
            if len(out) >= self._max_external:
                break
        return out

    @staticmethod
    def _unwrap_redirect(href: str) -> str:
        """DuckDuckGo (lite, and sometimes html) wraps results in
        ``//duckduckgo.com/l/?uddg=<encoded target>`` redirect links."""
        if "uddg=" not in href:
            return href
        target = parse_qs(urlparse(href).query).get("uddg", [""])[0]
        return target or href

    @staticmethod
    def _denied(host: str) -> bool:
        for bad in _DENY:
            if bad.startswith("."):
                if host.endswith(bad):
                    return True
            elif bad.endswith("."):
                if host.startswith(bad) or ("." + bad) in host:
                    return True
            elif host == bad or host.endswith("." + bad):
                return True
        return False

    # --- helpers --------------------------------------------------------
    def _get(self, url: str) -> str | None:
        try:
            resp = httpx.get(
                url,
                headers={"User-Agent": _UA, "Accept-Language": "es,en;q=0.8"},
                timeout=self._timeout,
                follow_redirects=True,
            )
            if resp.status_code >= 400:
                return None
            ctype = resp.headers.get("content-type", "text/html")
            if "html" not in ctype and "text" not in ctype:
                return None
            return resp.text
        except Exception:
            return None

    def _page(self, url: str, html: str, source: str) -> PageContent:
        return PageContent(
            url=url,
            title=extract_title(html),
            text=extract_visible_text(html, self._chars),
            source=source,
        )

    @staticmethod
    def _clean_domain(domain: str) -> str:
        d = (domain or "").strip().lower()
        if "//" in d:
            d = urlparse(d).netloc
        return d.removeprefix("www.").split("/")[0]
