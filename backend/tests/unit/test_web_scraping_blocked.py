"""Unit tests for block detection in the web-scraping prospect fallback.

The bug these cover: DuckDuckGo answers its bot challenge with HTTP **202**, a
success code, so ``raise_for_status()`` passed, the extractor returned [] and
``find_domain`` returned None *silently* — the resolver/discovery routes read
that as "esta empresa no tiene web" while we were simply being turned away.

The mirror-image bug matters just as much: declaring "blocked" whenever zero
USABLE domains come back turns a perfectly healthy answer (a PyME whose only
hits are Facebook/LinkedIn/páginas amarillas, which `_DENY` drops on purpose)
into a fake captcha — and that aborts the caller's remaining queries. Hence
three states, and tests for each.

httpx is monkeypatched: no real network. A blocked search must be logged at
WARNING and, when a multi-engine ladder is injected, retried through it.
"""
from __future__ import annotations

import logging

import httpx
import pytest

from app.application.dto.external import ProspectFilters
from app.config.settings import Settings
from app.container import Container
from app.infrastructure.external.web_scraping_search import WebScrapingProspectSearch

_SEARCH_URL = "https://html.duckduckgo.com/html/"

# A live Startpage result page reaches us as URLs (the ladder pre-extracts them).
_LADDER_URLS = [
    "https://www.acme-cx.com/",
    "https://www.linkedin.com/company/acme",  # denied: social platform
    "https://globex.com/contact",
]

_RESULTS_HTML = '<a class="result__a" href="https://www.acme-cx.com/">Acme CX</a>'


def _blocked(status: int):
    """A search engine turning us away with `status`."""

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        return httpx.Response(status, text="", request=httpx.Request("POST", url))

    return _post


class _FakeLadder:
    """Stands in for HttpWebIntel — only the ``_search_urls`` capability this
    adapter borrows by composition."""

    def __init__(self, urls: list[str] | None = None, raise_it: bool = False) -> None:
        self._urls = urls or []
        self._raise = raise_it
        self.calls: list[tuple[str, str]] = []

    def _search_urls(self, query: str, dom: str) -> list[str]:
        self.calls.append((query, dom))
        if self._raise:
            raise RuntimeError("boom")
        return list(self._urls)


def _searcher(**kw) -> WebScrapingProspectSearch:
    s = WebScrapingProspectSearch(**kw)
    s._MIN_SEARCH_INTERVAL = 0.0  # no politeness sleeps in tests
    return s


@pytest.mark.parametrize("status", [202, 403, 429])
def test_block_statuses_are_logged_as_blocked_not_empty(status, monkeypatch, caplog):
    """202/403/429 = bot challenge or rate limit. 202 especially: it is a 2xx,
    so nothing in httpx flags it."""
    monkeypatch.setattr(httpx, "post", _blocked(status))

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        res = _searcher().search(ProspectFilters(keywords="contact center"))

    assert res.hits == []
    log = caplog.text
    assert "BLOCKED" in log  # the operator's only signal
    assert str(status) in log and "html.duckduckgo.com" in log  # engine + code
    # The run must say "we were blocked", not a bare zero.
    assert "límite temporal" in (res.error or "")
    assert f"HTTP {status}" in (res.error or "")


def test_http_200_with_zero_results_is_treated_as_a_block(monkeypatch, caplog):
    """A captcha/interstitial page returns 200 with no result markup; a real
    "no matches" page still ships result links."""
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **k: httpx.Response(
            200,
            text="<html><body>resuelve el captcha</body></html>",
            request=httpx.Request("POST", _SEARCH_URL),
        ),
    )

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        res = _searcher().search(ProspectFilters(keywords="contact center"))

    assert res.hits == []
    assert "BLOCKED" in caplog.text and "zero parseable results" in caplog.text
    assert "límite temporal" in (res.error or "")


def test_find_domain_warns_instead_of_failing_silently(monkeypatch, caplog):
    """The port contract is str | None, so the WARNING is the ONLY place where
    "blocked" survives for the operator."""
    monkeypatch.setattr(httpx, "post", _blocked(202))

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        found = _searcher().find_domain("Acme SA", "Pichincha")

    assert found is None  # contract unchanged: callers still get None
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings, "un bloqueo no puede pasar sin ninguna señal"
    assert "Acme SA" in caplog.text  # which company we could not resolve
    assert "HTTP 202" in caplog.text


def test_blocked_ddg_falls_back_to_the_injected_ladder(monkeypatch):
    """DDG 202 today, Startpage alive -> the route must survive via the ladder
    instead of reporting "sin dominio"."""

    def _no_get(*a, **k):  # the ladder is a fake; nothing else may touch the net
        raise AssertionError("no debe hacer GET directo")

    monkeypatch.setattr(httpx, "post", _blocked(202))
    monkeypatch.setattr(httpx, "get", _no_get)
    ladder = _FakeLadder(_LADDER_URLS)

    found = _searcher(web_intel=ladder).find_domain("Acme SA")

    assert found == "acme-cx.com"
    assert len(ladder.calls) == 1
    query, dom = ladder.calls[0]
    assert "Acme SA" in query
    assert dom == ""  # nothing to exclude: the domain is what we are hunting


def test_search_recovers_hits_through_the_ladder(monkeypatch):
    monkeypatch.setattr(httpx, "post", _blocked(202))
    ladder = _FakeLadder(_LADDER_URLS)

    res = _searcher(web_intel=ladder).search(
        ProspectFilters(keywords="contact center", org_locations=["Ecuador"], per_page=10)
    )

    domains = [h.company_domain for h in res.hits]
    assert domains == ["acme-cx.com", "globex.com"]  # linkedin.com filtered out
    assert res.error is None
    assert res.provider == "scraping"


def test_ladder_is_not_burned_when_duckduckgo_answers(monkeypatch):
    """Politeness: the fallback exists for blocks, not for every query."""
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *a, **k: httpx.Response(
            200, text=_RESULTS_HTML, request=httpx.Request("POST", _SEARCH_URL)
        ),
    )
    ladder = _FakeLadder(_LADDER_URLS)

    found = _searcher(web_intel=ladder).find_domain("Acme SA")

    assert found == "acme-cx.com"
    assert ladder.calls == []


def test_find_candidates_stops_hammering_once_blocked(monkeypatch):
    """Blocked = every extra query digs the rate-limit hole deeper for nothing,
    so the remaining planned queries must not fire."""
    calls: list[str] = []

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        calls.append((data or {}).get("q", ""))
        return httpx.Response(202, text="", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _post)

    out = _searcher().find_candidates("Acme SA", ruc="1790012345001", province="Pichincha")

    assert out == []
    assert len(calls) == 1  # 3 queries were planned; we stop at the first block


def test_ladder_failure_is_graceful(monkeypatch):
    """A broken/absent ladder must never turn a blocked search into a crash."""
    monkeypatch.setattr(httpx, "post", _blocked(202))
    ladder = _FakeLadder(raise_it=True)

    res = _searcher(web_intel=ladder).search(ProspectFilters(keywords="x"))

    assert res.hits == []
    assert res.provider == "scraping"
    assert res.error  # still explains itself
    assert _searcher(web_intel=object()).find_domain("Acme") is None  # no ladder to lend


def test_transport_error_is_reported_as_failure_not_as_a_block(monkeypatch, caplog):
    """A dead network is not a bot challenge — don't cry "blocked" for it."""
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down"))
    )

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        res = _searcher().search(ProspectFilters(keywords="x"))

    assert res.hits == []
    assert "falló" in (res.error or "")
    assert "límite temporal" not in (res.error or "")
    assert "BLOCKED" not in caplog.text


# --- "no usable domain" is NOT "blocked" -----------------------------
# The typical Ecuadorian PyME with no site of its own: the engine answers 200
# with three real hits, and `_DENY` drops all three by design.
_PYME_HTML = """<html><body>
<a class="result__a" href="https://facebook.com/acmeec">Acme EC | Facebook</a>
<a class="result__a" href="https://linkedin.com/company/acme-ec">Acme EC | LinkedIn</a>
<a class="result__a" href="https://paginasamarillas.com.ec/acme">Acme EC</a>
</body></html>"""


def _ddg_200(html: str):
    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        return httpx.Response(200, text=html, request=httpx.Request("POST", url))

    return _post


def test_all_hits_denied_is_reported_as_no_website_not_as_a_block(monkeypatch, caplog):
    """A healthy 200 whose every hit is social/directory means "this company
    has no web propia" — calling it a captcha lies to the operator."""
    monkeypatch.setattr(httpx, "post", _ddg_200(_PYME_HTML))

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        res = _searcher().search(ProspectFilters(keywords="Acme SA"))

    assert res.hits == []
    err = res.error or ""
    assert "no tiene web propia" in err
    # The old message invented a captcha out of a 200 that worked fine.
    assert "límite temporal" not in err and "captcha" not in err
    assert "BLOCKED" not in caplog.text
    # ...and it names the hosts it DID see, so the operator can check.
    assert "facebook.com" in err and "paginasamarillas.com.ec" in err


def test_denied_hits_do_not_abort_the_remaining_candidate_queries(monkeypatch):
    """The reviewer's exact scenario: 1 of 3 queries fired, killing the RUC and
    province queries — the two most likely to surface a .ec domain."""
    calls: list[str] = []

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        calls.append((data or {}).get("q", ""))
        return httpx.Response(200, text=_PYME_HTML, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _post)

    out = _searcher().find_candidates("Acme SA", ruc="1790012345001", province="Pichincha")

    assert out == []  # genuinely no usable domain...
    assert len(calls) == 3, "una respuesta 200 sana no puede abortar la escalera"
    assert any("1790012345001" in q for q in calls), "la query por RUC debe dispararse"
    assert any("Pichincha" in q for q in calls), "la query por provincia debe dispararse"


def test_a_later_query_still_finds_the_domain_after_denied_hits(monkeypatch):
    """The payoff: the RUC query resolves the domain the first query missed.
    Under the old blocked=True break this domain was unreachable."""

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        q = (data or {}).get("q", "")
        html = _RESULTS_HTML if "RUC" in q else _PYME_HTML
        return httpx.Response(200, text=html, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _post)

    out = _searcher().find_candidates("Acme SA", ruc="1790012345001", province="Pichincha")

    assert out == ["acme-cx.com"]


def test_a_live_ladder_outranks_a_duckduckgo_block(monkeypatch):
    """The real network shape: DDG answers 202 to EVERY request, so a live
    ladder is the only thing actually searching. If the ladder ran and found no
    usable domain we are not blind — letting DDG's block abort here would kill
    the RUC/province queries on every single lookup."""
    calls: list[str] = []

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        calls.append((data or {}).get("q", ""))
        return httpx.Response(202, text="", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _post)
    # Startpage answers, but this PyME's hits are all social/directory — the
    # ladder applies _DENY itself, so it hands back an empty list.
    ladder = _FakeLadder([])

    out = _searcher(web_intel=ladder).find_candidates(
        "Acme SA", ruc="1790012345001", province="Pichincha"
    )

    assert out == []
    assert len(calls) == 3, "un 202 de DDG no puede abortar si la escalera respondió"
    assert len(ladder.calls) == 3


def test_a_duckduckgo_block_still_aborts_when_there_is_no_ladder(monkeypatch):
    """The flip side: with no ladder, DDG's verdict is all we have, so a block
    must still stop the hammering."""
    calls: list[str] = []

    def _post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        calls.append((data or {}).get("q", ""))
        return httpx.Response(202, text="", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _post)

    out = _searcher().find_candidates("Acme SA", ruc="1790012345001")

    assert out == []
    assert len(calls) == 1


def test_a_captcha_page_linking_only_to_the_engine_is_still_blocked(monkeypatch, caplog):
    """Guard for the fix above: a challenge page still carries the engine's own
    nav links. Those must not count as "the engine answered", or every captcha
    would be misread as "no website" — the bug in reverse."""
    captcha = (
        '<html><body>resuelve el captcha'
        '<a href="https://duckduckgo.com/settings">Settings</a>'
        '<a href="https://html.duckduckgo.com/html/">Home</a>'
        "</body></html>"
    )
    monkeypatch.setattr(httpx, "post", _ddg_200(captcha))

    with caplog.at_level(logging.WARNING, logger="prospeccion.scraping"):
        res = _searcher().search(ProspectFilters(keywords="x"))

    assert "BLOCKED" in caplog.text
    assert "límite temporal" in (res.error or "")


# --- the composition root actually injects the ladder ----------------
def _wired(**overrides) -> Container:
    """Container builders without the database: `__init__` opens a real engine,
    and none of the wiring under test needs it."""
    c = object.__new__(Container)
    c.settings = Settings(**overrides)
    c.search_ladder = c._build_search_ladder()
    return c


def test_container_injects_the_shared_ladder_into_both_searchers():
    """HALLAZGO 3: the ladder was never passed, so it was dead code in prod —
    a blocked DDG still meant "sin dominio" no matter what the tests faked."""
    c = _wired(apollo_api_key="", prospect_scraping_enabled=True, search_api_key="")

    prospect_search = c._build_prospect_search()
    domain_finder = c._build_domain_finder()

    assert isinstance(prospect_search, WebScrapingProspectSearch)
    assert prospect_search._web_intel is c.search_ladder
    # Same instance in both: the rate-limit budget is per-IP, so two ladders
    # would each keep a private cooldown table and re-burn parked engines.
    assert domain_finder._web_intel is c.search_ladder


def test_the_search_ladder_survives_company_research_deep_being_off():
    """Resolving a domain is not deep crawling: gating the ladder on that flag
    silently deleted the only working engine path."""
    c = _wired(
        apollo_api_key="", prospect_scraping_enabled=True, company_research_deep=False
    )

    assert c.search_ladder is not None
    assert c._build_prospect_search()._web_intel is c.search_ladder

