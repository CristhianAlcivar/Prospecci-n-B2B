"""Unit tests for HttpWebIntel (deep site crawl + external search results).

httpx is monkeypatched: no real network.
"""
from __future__ import annotations

import logging

import httpx

from app.infrastructure.external.site_crawler import HttpWebIntel

_HOME = """
<html><head><title>Acme BPO</title></head><body>
  Somos Acme.
  <a href="/nosotros">Nosotros</a>
  <a href="/servicios/">Servicios</a>
  <a href="/blog/post-1">Un post</a>
  <a href="/logo.png">logo</a>
  <a href="https://www.acme.com/contacto">Contacto</a>
  <a href="https://otro-sitio.com/x">Externo</a>
  <a href="mailto:info@acme.com">email</a>
</body></html>
"""

_DDG = """
<a class="result__a" href="https://noticias.ec/acme-crece">Acme crece</a>
<a class="result__a" href="https://www.linkedin.com/company/acme">LinkedIn</a>
<a class="result__a" href="https://acme.com/ya-la-tengo">Propia</a>
<a class="result__a" href="https://prensa.com/articulo-acme">Prensa</a>
"""


def _fake_get(url, headers=None, timeout=None, follow_redirects=None):
    path = httpx.URL(url).path or "/"
    body = {
        "/": _HOME,
        "/nosotros": "<html><title>Nosotros</title><body>Equipo con 120 empleados en Quito.</body></html>",
        "/servicios": "<html><body>Ofrecemos contact center omnicanal.</body></html>",
        "/servicios/": "<html><body>Ofrecemos contact center omnicanal.</body></html>",
        "/contacto": "<html><body>Llámanos al 555.</body></html>",
        "/blog/post-1": "<html><body>Post irrelevante.</body></html>",
        "/acme-crece": "<html><body>Acme abrió 200 posiciones de contact center.</body></html>",
        "/articulo-acme": "<html><body>Acme gana premio CX.</body></html>",
    }.get(path)
    if body is None:
        return httpx.Response(404, text="nope", request=httpx.Request("GET", url))
    return httpx.Response(
        200, text=body, headers={"content-type": "text/html"},
        request=httpx.Request("GET", url),
    )


def test_collect_crawls_homepage_and_priority_internal_pages(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)
    intel = HttpWebIntel().collect("acme.com", max_pages=3)

    urls = [p.url for p in intel.pages]
    assert any(u.endswith("acme.com") or u.endswith("/") for u in urls[:1])  # homepage first
    # nosotros + servicios outrank the blog post; externals/mailto/assets skipped
    joined = " ".join(urls)
    assert "/nosotros" in joined and "/servicios" in joined
    assert "/blog/post-1" not in joined
    assert "otro-sitio.com" not in joined
    assert len([p for p in intel.pages if p.source == "site"]) == 3  # capped
    nosotros = next(p for p in intel.pages if "/nosotros" in p.url)
    assert "120 empleados" in nosotros.text


def test_collect_adds_external_search_pages(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)
    monkeypatch.setattr(
        httpx, "post",
        lambda *a, **k: httpx.Response(
            200, text=_DDG, request=httpx.Request("POST", "https://html.duckduckgo.com/html/")
        ),
    )
    intel = HttpWebIntel().collect("acme.com", search_queries=["acme noticias"], max_pages=1)

    web = [p for p in intel.pages if p.source == "web"]
    web_urls = " ".join(p.url for p in web)
    assert "noticias.ec" in web_urls and "prensa.com" in web_urls
    assert "linkedin.com" not in web_urls  # social network denied
    assert "acme.com/ya-la-tengo" not in web_urls  # own site excluded (already crawled)


def test_scrape_falls_back_to_get_engines_when_ddg_challenges(monkeypatch):
    """Both DuckDuckGo endpoints answer 202 (rate-limited) -> the GET engines
    (Mojeek/Brave) still deliver results, and DDG gets parked in cooldown."""
    monkeypatch.setattr(
        httpx, "post",
        lambda url, **k: httpx.Response(202, text="", request=httpx.Request("POST", url)),
    )

    def fake_engine_get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        assert "startpage" in url or "mojeek" in url or "brave" in url
        return httpx.Response(
            200, text=_DDG, headers={"content-type": "text/html"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", fake_engine_get)
    w = HttpWebIntel()
    w._MIN_SEARCH_INTERVAL = 0.0  # no politeness sleeps in tests

    urls = w._scrape_urls("acme noticias", "acme.com")

    joined = " ".join(urls)
    assert "noticias.ec" in joined and "prensa.com" in joined
    assert "linkedin.com" not in joined
    # Both DDG endpoints must now be parked; GET engines stay live.
    assert len(w._cooldowns) == 2
    assert all("duckduckgo" in ep for ep in w._cooldowns)


def test_scrape_skips_search_when_every_engine_is_cooling_down(monkeypatch):
    def _no_network(*a, **k):
        raise AssertionError("no debe tocar la red durante el cooldown")

    monkeypatch.setattr(httpx, "post", _no_network)
    monkeypatch.setattr(httpx, "get", _no_network)
    w = HttpWebIntel()
    for endpoint, _method, _param in w._SEARCH_ENGINES:
        w._cooldowns[endpoint] = 10**12  # far-future monotonic deadline

    assert w._scrape_urls("acme noticias", "acme.com") == []


# --- a 200 that is really a bot challenge ---------------------------------
# Live capture from this network: Startpage answers 303 and lands on
# /sp/captcha-block, a 200 whose only links are the challenge page's own promos.
_CAPTCHA_URL = (
    "https://www.startpage.com/sp/captcha-block?bc=EC&bi=Claro+Ecuador"
    "&query=acme+noticias&cmd=gen_page"
)
_CAPTCHA_HTML = """
<a href="https://www.startmail.com/en/startpage/?pk_campaign=startpage">StartMail</a>
<a href="https://mastodon.social/@StartpageSearch">Startpage en Mastodon</a>
"""


def _ddg_blocked(*a, **k):
    return httpx.Response(
        202, text="", request=httpx.Request("POST", "https://html.duckduckgo.com/html/")
    )


def test_a_captcha_page_behind_a_200_parks_the_engine(monkeypatch, caplog):
    """The live bug: the challenge page's promo links were harvested as
    results, so the engine stayed "healthy", the ladder never fell through to
    Mojeek/Brave, and startmail.com/mastodon.social got stored as evidence."""
    monkeypatch.setattr(httpx, "post", _ddg_blocked)

    def fake_engine_get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        if "startpage" in url:  # 303 -> captcha, but the response is a 200
            return httpx.Response(
                200, text=_CAPTCHA_HTML, request=httpx.Request("GET", _CAPTCHA_URL)
            )
        return httpx.Response(200, text=_DDG, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_engine_get)
    w = HttpWebIntel()
    w._MIN_SEARCH_INTERVAL = 0.0

    with caplog.at_level(logging.WARNING, logger="prospeccion.webintel"):
        urls = w._scrape_urls("acme noticias", "acme.com")

    joined = " ".join(urls)
    assert "startmail.com" not in joined and "mastodon.social" not in joined
    assert "noticias.ec" in joined  # the next engine answered instead
    assert "https://www.startpage.com/sp/search" in w._cooldowns  # parked
    assert "BLOCKED" in caplog.text and "captcha" in caplog.text


def test_a_query_about_captchas_does_not_park_a_healthy_engine(monkeypatch):
    """Only the PATH decides. Search terms travel in the query string, so a
    company literally named "Captcha" must not look like a challenge."""
    monkeypatch.setattr(httpx, "post", _ddg_blocked)

    def fake_engine_get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        final = httpx.URL(url).copy_merge_params(params or {})
        return httpx.Response(200, text=_DDG, request=httpx.Request("GET", final))

    monkeypatch.setattr(httpx, "get", fake_engine_get)
    w = HttpWebIntel()
    w._MIN_SEARCH_INTERVAL = 0.0

    urls = w._scrape_urls("captcha solutions sa", "acme.com")

    assert "noticias.ec" in " ".join(urls)
    # Only the two DuckDuckGo endpoints (real 202s) may be parked.
    assert all("duckduckgo" in ep for ep in w._cooldowns)


def test_collect_unreachable_site_reports_error(monkeypatch):
    monkeypatch.setattr(
        httpx, "get",
        lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("down")),
    )
    intel = HttpWebIntel().collect("muerta.com", max_pages=3)
    assert intel.pages == []
    assert "inaccesible" in (intel.error or "")
