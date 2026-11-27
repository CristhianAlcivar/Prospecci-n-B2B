"""HTTP web-intel adapter: deep-crawl a company site + read search results.

Gives the research agent real evidence instead of a single homepage:
  * the homepage plus the most informative internal pages (about/services/
    team/contact...), same-domain only, capped;
  * optionally, the results of web searches for extra queries (news,
    mentions, contact-center topics), excluding social networks and
    directories: every result's title + snippet is kept as cheap evidence,
    and the top accessible pages are downloaded within a total budget spread
    round-robin across the queries (so one prolific query cannot eat it all).
    The search prefers the API (Serper) when configured and otherwise scrapes
    DuckDuckGo / Startpage / Mojeek / Brave, parking rate-limited engines
    individually.

Everything is best-effort with short timeouts; a dead page is skipped, never
fatal. Crawling stays ToS-friendly: the company's OWN website plus public
pages a search engine already lists — no LinkedIn/social scraping.
"""
from __future__ import annotations

import html as html_lib
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

from ...application.ports.web_intel import PageContent, SearchHit, WebIntel, WebIntelPort
from ..tech_detection.signatures import extract_title, extract_visible_text
from .web_scraping_search import _DENY, _UA

logger = logging.getLogger("prospeccion.webintel")

# Internal paths worth reading, most informative first.
_PRIORITY = (
    "nosotros", "quienes", "about",
    # Management pages name the decision makers (people agent).
    "alta-direccion", "directorio", "gobierno", "equipo", "team", "gerencia",
    "autoridades", "leadership",
    "empresa", "company",
    "servicios", "services", "soluciones", "solutions", "productos", "products",
    "clientes", "customers", "casos", "cases",
    "contacto", "contact",
    # Contact-center evidence: how they serve customers, where, who they hire.
    "atencion", "servicio-al-cliente", "canales", "agencias", "sucursales",
    "trabaja", "empleo", "careers", "noticias", "prensa",
)

# Links that are never content pages.
_SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip",
             ".mp4", ".css", ".js", ".ico", ".xml", ".webmanifest")

_HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\'#]+)["\']', re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
# How far past a result link we look for its snippet when no later result
# bounds the segment (the last result on the page).
_SNIPPET_SPAN = 1500
_SNIPPET_CHARS = 320

# A bot challenge does not always arrive as an error code. Startpage answers
# 303 -> /sp/captcha-block, and that page is a plain HTTP 200: raise_for_status
# passes, `_filter_urls` harvests the challenge page's OWN promo links
# (startmail.com, mastodon.social) as if they were results, and `_scrape_urls`
# returns happy — so the engine never gets parked, the ladder never falls
# through to the next one, and the junk ends up stored as research evidence.
# Matched against the URL PATH only: the search terms ride in the query string,
# and a prospect called "Captcha SA" must not park a healthy engine.
_BLOCK_PATHS = ("captcha", "/sorry", "challenge", "blocked", "denied")
# Some challenges keep the search URL and answer 200: Startpage (live capture,
# Nov 2026) serves an "Anubis" proof-of-work page — "Verificando tu
# solicitud..." — at /sp/search itself. Without this every later query was
# spent on the challenge (0 results, engine never parked). Markers are the
# challenge's own element ids/asset paths, never words a result could contain.
_BLOCK_BODY_MARKERS = ('id="anubis_challenge"', "/.within.website/x/cmd/anubis")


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
    # Own-site pages read because a search pointed at them (per ``collect``).
    _MAX_OWN_RESULTS = 3
    # Concurrent queries against a search API (never against scraped engines).
    _SEARCH_WORKERS = 8
    # Result pages never live on the engines' own hosts.
    _ENGINE_HOSTS = ("duckduckgo.com", "startpage.com", "mojeek.com", "brave.com")

    def __init__(
        self,
        timeout: float = 8.0,
        max_external_pages: int = 6,
        page_text_chars: int = 12000,
        search_api=None,
        *,
        max_queries: int = 8,
        results_per_query: int = 5,
    ) -> None:
        self._timeout = timeout
        # Total external pages downloaded per ``collect`` (all queries
        # together). Snippets cover the rest, so this only bounds latency.
        self._max_external = max_external_pages
        # Generous on purpose: agents pick the relevant passages themselves
        # (see ``application.passages``); cutting here at 2k characters threw
        # away everything below the menu.
        self._chars = page_text_chars
        # Queries honoured per ``collect``. Each one costs >= the politeness
        # interval when scraping, so this caps the worst-case latency.
        self._max_queries = max_queries
        self._per_query = results_per_query
        self._last_search = 0.0
        # Optional real search API (SerperSearch-compatible: ``result_urls``).
        # Scraping engines rate-limit after 2-3 queries, so with a key the
        # API is the primary source and scraping only the fallback.
        self._search_api = search_api
        # Per-engine rate-limit parking (endpoint -> monotonic deadline).
        self._cooldowns: dict[str, float] = {}
        # The scraped ladder (politeness clock + cooldown table) is one
        # shared budget against this IP: whoever falls back to it queues.
        self._scrape_lock = threading.Lock()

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

        queries = self._dedupe(search_queries or [])[: self._max_queries]
        own: list[tuple[str, str]] = []  # (url, query) results on the company's own site
        # A search API answers while the site is being crawled: neither needs
        # the other, and each is seconds of waiting. Scraped engines keep
        # their turn after the crawl, one request at a time.
        ahead = self._search_api is not None and bool(queries)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="web-search-all") as bg:
            job = bg.submit(self._search_all, queries, dom, own) if ahead else None
            home_url, home_html = self._fetch_home(dom)
            if home_html:
                intel.pages.append(self._page(home_url, home_html, "site"))
                links = self._internal_links(home_html, home_url, dom)
                for url in links[: max(0, max_pages - 1)]:
                    html = self._get(url)
                    if html:
                        intel.pages.append(self._page(url, html, "site"))
            else:
                intel.error = f"sitio {dom} inaccesible"
            searched = job.result() if job else self._search_all(queries, dom, own)

        intel.queries_run = []
        per_query: list[list[SearchHit]] = []
        self._read_own_results(intel, own)
        for query, (hits, ran) in zip(queries, searched):
            if ran:
                intel.queries_run.append(query)
            per_query.append(hits)
            intel.hits.extend(hits)
        self._fetch_round_robin(intel, per_query, dom)
        return intel

    def _read_own_results(self, intel: WebIntel, own: list[tuple[str, str]]) -> None:
        """Read the company's OWN pages the searches pointed at. The crawl
        only follows links off the homepage, so a page two menus deep —
        typically the one that names the management team — is never reached
        unless a search finds it. They go right after the homepage: they
        answer a question that was asked, the crawled ones are a guess."""
        fetched = {p.url.rstrip("/") for p in intel.pages}
        picked: list[tuple[str, str]] = []
        for url, query in own:
            key = url.rstrip("/")
            if key not in fetched:
                fetched.add(key)
                picked.append((url, query))
        pages: list[PageContent] = []
        for url, query in picked[: self._MAX_OWN_RESULTS]:
            html = self._get(url)
            if html:
                page = self._page(url, html, "site")
                page.query = query
                pages.append(page)
        intel.pages[1:1] = pages

    def _search_all(
        self, queries: list[str], dom: str, own: list[tuple[str, str]] | None = None
    ) -> list[tuple[list[SearchHit], bool]]:
        """One search worker per query when a search API answers them: each
        is an independent HTTP call that takes seconds, so eight topics cost
        about what one does. Without an API the scraped engines are asked one
        at a time — a burst gets every one of them rate-limited."""
        if self._search_api is None or len(queries) < 2:
            return [self._search_hits(q, dom, own) for q in queries]
        workers = min(self._SEARCH_WORKERS, len(queries))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="web-search") as pool:
            return list(pool.map(lambda q: self._search_hits(q, dom, own), queries))

    def profile_hits(self, queries: list[str], *, limit: int = 10) -> list[SearchHit]:
        out: list[SearchHit] = []
        seen: set[str] = set()
        for query in self._dedupe(queries)[: self._max_queries]:
            found = self._profile_api_hits(query, limit)
            if not found:
                found, _asked = self._scrape_hits(
                    query, "", accept=self._accept_profile, limit=limit
                )
            for hit in found:
                if hit.url not in seen:
                    seen.add(hit.url)
                    out.append(hit)
        return out[:limit]

    def person_hits(self, queries: list[str], *, limit: int = 6) -> list[list[SearchHit]]:
        raw = getattr(self._search_api, "raw_results", None)
        if not callable(raw) or not queries:
            # Scraped engines are no source for this: one query per person
            # is exactly the burst that gets them all parked.
            return [[] for _ in queries]

        def one(query: str) -> list[SearchHit]:
            try:
                rows = raw(query, limit=limit)
            except Exception as exc:
                logger.info("search API failed (%s): %s", query, exc)
                return []
            return [
                SearchHit(
                    url=str(r.get("url") or ""),
                    title=self._clip(r.get("title"), 200),
                    snippet=self._clip(r.get("snippet"), _SNIPPET_CHARS),
                    query=query,
                )
                for r in rows or []
                if isinstance(r, dict) and r.get("url")
            ][:limit]

        workers = min(self._SEARCH_WORKERS * 2, len(queries))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="person-search") as pool:
            return list(pool.map(one, queries))

    def _profile_api_hits(self, query: str, limit: int) -> list[SearchHit]:
        results = getattr(self._search_api, "profile_results", None)
        if not callable(results):
            return []
        try:
            rows = results(query, limit=limit)
        except Exception as exc:  # quota/auth/network -> fall back to scraping
            logger.info("search API failed (%s): %s", query, exc)
            return []
        hits: list[SearchHit] = []
        seen: set[str] = set()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            url = self._accept_profile(str(row.get("url") or ""), "", seen)
            if url is None:
                continue
            hits.append(
                SearchHit(
                    url=url,
                    title=self._clip(row.get("title"), 200),
                    snippet=self._clip(row.get("snippet"), _SNIPPET_CHARS),
                    query=query,
                )
            )
        return hits[:limit]

    def _fetch_round_robin(
        self, intel: WebIntel, per_query: list[list[SearchHit]], dom: str = ""
    ) -> None:
        """Download result pages up to the external budget: every query's #1
        first, then every query's #2... so each topic gets read before any
        topic gets a second page. A result on one of the company's own
        subdomains (soporte.x.com) is read as the company's site, not as
        what the web says about it."""
        fetched = {p.url for p in intel.pages}
        budget = self._max_external
        depth = max((len(h) for h in per_query), default=0)
        for rank in range(depth):
            for hits in per_query:
                if budget <= 0:
                    return
                if rank >= len(hits) or hits[rank].url in fetched:
                    continue
                hit = hits[rank]
                fetched.add(hit.url)
                html = self._get(hit.url)
                if not html:
                    continue
                own = self._own_host(self._host(hit.url), dom)
                page = self._page(hit.url, html, "site" if own else "web")
                page.query = hit.query
                if not page.title:
                    page.title = hit.title
                intel.pages.append(page)
                budget -= 1

    @staticmethod
    def _dedupe(queries: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for q in queries:
            q = (q or "").strip()
            if q and q.lower() not in seen:
                seen.add(q.lower())
                out.append(q)
        return out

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
        search API (reliable) and falls back to engine scraping.

        Kept as a URL list: ``WebScrapingProspectSearch`` borrows it as its
        multi-engine ladder."""
        return [h.url for h in self._search_hits(query, dom)[0]]

    def _search_hits(
        self, query: str, dom: str, own: list[tuple[str, str]] | None = None
    ) -> tuple[list[SearchHit], bool]:
        """(results with snippets, whether any engine/API was actually asked)."""
        hits, asked = self._api_hits(query, dom, own)
        if hits or asked:
            # The API answered. "Nothing found" from a real search API is an
            # answer too: re-asking the scraped engines only burns seconds
            # (and their rate limit) to hear the same thing. They remain the
            # fallback for when the API is down or absent.
            return hits, True
        scraped, scraped_asked = self._scrape_hits(query, dom)
        return scraped, asked or scraped_asked

    def _api_hits(
        self, query: str, dom: str, own: list[tuple[str, str]] | None = None
    ) -> tuple[list[SearchHit], bool]:
        if self._search_api is None:
            return [], False
        limit = self._per_query + 2  # headroom for what the filter drops
        try:
            results = getattr(self._search_api, "results", None)
            if callable(results):
                rows = results(query, limit=limit)
            else:  # a URL-only API (older adapter / test double)
                rows = [{"url": u} for u in self._search_api.result_urls(query, limit=limit)]
        except Exception as exc:  # quota/auth/network -> fall back to scraping
            logger.info("search API failed (%s): %s", query, exc)
            return [], False
        hits: list[SearchHit] = []
        seen: set[str] = set()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            raw_url = str(row.get("url") or "")
            if own is not None and self._own_host(self._host(raw_url), dom):
                if not raw_url.lower().endswith(_SKIP_EXT):
                    own.append((raw_url, query))
                continue
            url = self._accept(raw_url, dom, seen)
            if url is None:
                continue
            hits.append(
                SearchHit(
                    url=url,
                    title=self._clip(row.get("title"), 200),
                    snippet=self._clip(row.get("snippet"), _SNIPPET_CHARS),
                    query=query,
                )
            )
            if len(hits) >= self._per_query:
                break
        return hits, True

    @staticmethod
    def _host(url: str) -> str:
        return urlparse(url).netloc.lower().removeprefix("www.")

    @staticmethod
    def _own_host(host: str, dom: str) -> bool:
        """The company's domain or one of its subdomains."""
        return bool(dom) and (host == dom or host.endswith("." + dom))

    def _scrape_urls(self, query: str, dom: str) -> list[str]:
        return [h.url for h in self._scrape_hits(query, dom)[0]]

    def _scrape_hits(
        self, query: str, dom: str, *, accept=None, limit: int | None = None
    ) -> tuple[list[SearchHit], bool]:
        with self._scrape_lock:
            return self._scrape_ladder(query, dom, accept=accept, limit=limit)

    def _scrape_ladder(
        self, query: str, dom: str, *, accept=None, limit: int | None = None
    ) -> tuple[list[SearchHit], bool]:
        now = time.monotonic()
        engines = [
            eng for eng in self._SEARCH_ENGINES if self._cooldowns.get(eng[0], 0.0) <= now
        ]
        if not engines:
            logger.info("web search skipped (rate-limit cooldown): %s", query)
            return [], False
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
            hits = self._parse_hits(resp.text, dom, query, accept=accept, limit=limit)
            if hits:
                return hits, True
        logger.warning("web search: no engine returned results for %r", query)
        return [], True

    def _parse_hits(
        self, page: str, dom: str, query: str, *, accept=None, limit: int | None = None
    ) -> list[SearchHit]:
        """Result links of an engine's HTML page, each with its snippet.

        Engine-agnostic on purpose (each engine's markup changes often): a
        result's title is its link text and its snippet is the visible text
        between that link and the next accepted result. Repeated links to the
        same result (DuckDuckGo links title AND snippet) stay inside the
        segment, so the snippet still lands on the right result.
        """
        accept = accept or self._accept
        limit = limit or self._per_query
        seen: set[str] = set()
        starts: list[tuple[int, int, str]] = []  # (tag start, tag end, url)
        for m in _HREF_RE.finditer(page):
            url = accept(m.group(1), dom, seen)
            if url is None:
                continue
            starts.append((m.start(), m.end(), url))
            if len(starts) >= limit:
                break
        hits: list[SearchHit] = []
        for i, (_start, end, url) in enumerate(starts):
            stop = starts[i + 1][0] if i + 1 < len(starts) else end + _SNIPPET_SPAN
            segment = page[end:stop]
            segment = segment[segment.find(">") + 1:]  # rest of the <a ...> tag
            close = segment.lower().find("</a>")
            title = self._html_text(segment[:close]) if close >= 0 else ""
            rest = self._html_text(segment[close + 4:] if close >= 0 else segment)
            hits.append(
                SearchHit(
                    url=url,
                    title=title[:200] or None,
                    snippet=rest[:_SNIPPET_CHARS] if len(rest) >= 20 else None,
                    query=query,
                )
            )
        return hits

    @staticmethod
    def _html_text(fragment: str) -> str:
        text = _SCRIPT_RE.sub(" ", fragment)
        text = _TAG_RE.sub(" ", text)
        return " ".join(html_lib.unescape(text).split())

    @staticmethod
    def _clip(value, limit: int) -> str | None:
        text = " ".join(str(value or "").split())
        return text[:limit] or None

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
        if marker:
            return f"HTTP {resp.status_code} → {marker}"
        head = (resp.text or "")[:20000]
        body = next((m for m in _BLOCK_BODY_MARKERS if m in head), None)
        return f"HTTP {resp.status_code} → reto JS ({body})" if body else None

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
            url = self._accept(href, dom, seen)
            if url is None:
                continue
            out.append(url)
            if len(out) >= self._per_query:
                break
        return out

    def _accept(self, href: str, dom: str, seen: set[str]) -> str | None:
        """The usable result URL behind ``href`` (one per host), or None for
        the company's own site, social/directories, engine chrome and assets.
        Records the host in ``seen``."""
        href = self._unwrap_redirect(html_lib.unescape(href.strip()))
        if not href.startswith("http"):
            return None
        host = urlparse(href).netloc.lower().removeprefix("www.")
        if not host or host in seen or host == dom or self._denied(host):
            return None
        if any(host == eh or host.endswith("." + eh) for eh in self._ENGINE_HOSTS):
            return None  # the engine's own nav/help links
        if href.lower().endswith(_SKIP_EXT):
            return None
        seen.add(host)
        return href

    def _accept_profile(self, href: str, dom: str, seen: set[str]) -> str | None:
        """The canonical LinkedIn profile URL behind ``href``, or None for
        anything else. The inverse of ``_accept``: there social hosts are
        noise, here they are the only thing wanted — and many results share
        the host, so dedup is per profile. Records the URL in ``seen``."""
        href = self._unwrap_redirect(html_lib.unescape(href.strip()))
        if not href.startswith("http"):
            return None
        parsed = urlparse(href)
        host = parsed.netloc.lower()
        if host != "linkedin.com" and not host.endswith(".linkedin.com"):
            return None
        path = parsed.path.rstrip("/")
        if not path.startswith("/in/") or len(path) <= len("/in/"):
            return None
        url = f"https://{host}{path}"
        if url in seen:
            return None
        seen.add(url)
        return url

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
