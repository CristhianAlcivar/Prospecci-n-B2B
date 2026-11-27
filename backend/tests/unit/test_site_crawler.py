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


# --- snippets, query budget and round-robin page fetching -----------------
_DDG_WITH_SNIPPETS = """
<div class="result">
  <a class="result__a" href="https://noticias.ec/acme-crece">Acme crece en Quito</a>
  <a class="result__snippet" href="https://noticias.ec/acme-crece">Acme abrió un
    <b>contact center</b> con 200 agentes &amp; atención por WhatsApp.</a>
</div>
<div class="result">
  <a class="result__a" href="https://prensa.com/articulo-acme">Premio CX</a>
  <a class="result__snippet" href="https://prensa.com/articulo-acme">Acme gana el premio
    a la mejor experiencia del cliente del año en Ecuador.</a>
</div>
"""


def test_parse_hits_keeps_title_and_snippet_per_result():
    w = HttpWebIntel()
    hits = w._parse_hits(_DDG_WITH_SNIPPETS, "acme.com", "acme noticias")
    assert [h.url for h in hits] == [
        "https://noticias.ec/acme-crece",
        "https://prensa.com/articulo-acme",
    ]
    assert hits[0].title == "Acme crece en Quito"
    assert "200 agentes & atención por WhatsApp" in hits[0].snippet
    assert "premio" in hits[1].snippet.lower()
    assert "200 agentes" not in hits[1].snippet  # snippets do not bleed across results
    assert all(h.query == "acme noticias" for h in hits)


def test_collect_runs_every_query_records_them_and_keeps_snippets(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)
    monkeypatch.setattr(
        httpx, "post",
        lambda *a, **k: httpx.Response(
            200, text=_DDG_WITH_SNIPPETS,
            request=httpx.Request("POST", "https://html.duckduckgo.com/html/"),
        ),
    )
    w = HttpWebIntel(max_external_pages=1)
    w._MIN_SEARCH_INTERVAL = 0.0
    queries = ["q1", "q2", "q3", "Q1"]  # the duplicate is dropped
    intel = w.collect("acme.com", search_queries=queries, max_pages=1)

    assert intel.queries_run == ["q1", "q2", "q3"]  # no more [:2] cap
    assert {h.query for h in intel.hits} == {"q1", "q2", "q3"}
    assert intel.has_web_evidence()
    web = [p for p in intel.pages if p.source == "web"]
    assert len(web) == 1  # external page budget respected
    assert web[0].query == "q1"
    # Hits whose page was not downloaded still reach the UI evidence.
    urls = {e["url"] for e in intel.as_evidence()}
    assert "https://prensa.com/articulo-acme" in urls


def test_round_robin_reads_each_query_before_second_pages(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)
    w = HttpWebIntel(max_external_pages=2)
    w._MIN_SEARCH_INTERVAL = 0.0
    from app.application.ports.web_intel import SearchHit, WebIntel

    intel = WebIntel()
    per_query = [
        [SearchHit("https://noticias.ec/acme-crece", query="a"),
         SearchHit("https://otra.ec/acme-crece", query="a")],
        [SearchHit("https://prensa.com/articulo-acme", query="b")],
    ]
    w._fetch_round_robin(intel, per_query)
    assert [p.query for p in intel.pages] == ["a", "b"]  # not "a", "a"


def test_cooled_down_queries_are_not_reported_as_run(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)  # site still readable
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    w = HttpWebIntel()
    for endpoint, _m, _p in w._SEARCH_ENGINES:
        w._cooldowns[endpoint] = 10**12
    intel = w.collect("acme.com", search_queries=["q1", "q2"], max_pages=1)
    assert intel.queries_run == []
    assert intel.hits == []
    assert not intel.has_web_evidence()
    assert intel.pages  # own site still read


class _FakeApi:
    def __init__(self):
        self.calls = []

    def results(self, query, *, limit=5):
        self.calls.append((query, limit))
        return [
            {"url": "https://acme.com/propia", "title": "own", "snippet": "x"},
            {"url": "https://diario.ec/acme", "title": "Acme contrata",
             "snippet": "Acme busca 50 asesores de call center en Guayaquil."},
        ]


def test_api_snippets_become_hits_and_own_site_is_excluded(monkeypatch):
    monkeypatch.setattr(httpx, "get", _fake_get)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    api = _FakeApi()
    intel = HttpWebIntel(search_api=api).collect("acme.com", search_queries=["acme"], max_pages=1)
    assert intel.queries_run == ["acme"]
    assert [h.url for h in intel.hits] == ["https://diario.ec/acme"]
    assert "50 asesores" in intel.hits[0].snippet


def test_search_urls_still_returns_plain_urls_for_the_ladder(monkeypatch):
    monkeypatch.setattr(
        httpx, "post",
        lambda *a, **k: httpx.Response(
            200, text=_DDG_WITH_SNIPPETS,
            request=httpx.Request("POST", "https://html.duckduckgo.com/html/"),
        ),
    )
    urls = HttpWebIntel()._search_urls("acme", "")
    assert urls == ["https://noticias.ec/acme-crece", "https://prensa.com/articulo-acme"]


def test_a_js_challenge_served_at_the_search_url_parks_the_engine(monkeypatch):
    """Live capture: Startpage answers 200 at /sp/search with an Anubis
    proof-of-work page. The path looks healthy, so the body decides."""
    monkeypatch.setattr(httpx, "post", _ddg_blocked)
    anubis = (
        '<html><head><script id="anubis_challenge" type="application/json">{}</script>'
        '</head><body><p id="status">Verificando tu solicitud...</p>'
        '<script src="/.within.website/x/cmd/anubis/static/js/main.mjs"></script></body></html>'
    )

    def fake_engine_get(url, params=None, headers=None, timeout=None, follow_redirects=None):
        if "startpage" in url:
            return httpx.Response(200, text=anubis, request=httpx.Request("GET", url))
        return httpx.Response(200, text=_DDG, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_engine_get)
    w = HttpWebIntel()
    w._MIN_SEARCH_INTERVAL = 0.0
    urls = w._scrape_urls("acme noticias", "acme.com")
    assert "noticias.ec" in " ".join(urls)  # Mojeek answered instead
    assert "https://www.startpage.com/sp/search" in w._cooldowns


def test_profile_hits_keep_every_linkedin_profile_and_nothing_else():
    page = (
        '<a href="https://ec.linkedin.com/in/carla-mora?trk=x">Carla Mora - Jefa de Servicio - Acme | LinkedIn</a>'
        "<p>Jefa de Servicio al Cliente en Acme · Quito</p>"
        '<a href="https://www.linkedin.com/in/luis-vega/">Luis Vega - CTO - Acme | LinkedIn</a>'
        "<p>CTO en Acme desde 2021 · Guayaquil</p>"
        '<a href="https://www.linkedin.com/company/acme">Acme | LinkedIn</a>'
        '<a href="https://otra-web.com/nota">Nota de prensa</a>'
    )
    w = HttpWebIntel()

    hits = w._parse_hits(page, "", "q", accept=w._accept_profile, limit=10)

    assert [h.url for h in hits] == [
        "https://ec.linkedin.com/in/carla-mora",
        "https://www.linkedin.com/in/luis-vega",
    ]
    assert hits[0].title.startswith("Carla Mora")
    assert "Jefa de Servicio al Cliente" in hits[0].snippet


def test_collect_runs_api_searches_concurrently_and_keeps_their_order(monkeypatch):
    import threading

    gate = threading.Barrier(3, timeout=5)

    class _Api:
        def results(self, query, *, limit=5):
            gate.wait()  # only passes when the three queries are in flight together
            return [{"url": f"https://{query}.example.com/a", "title": query, "snippet": "x" * 30}]

    w = HttpWebIntel(search_api=_Api(), max_external_pages=0)
    monkeypatch.setattr(w, "_fetch_home", lambda dom: (f"https://{dom}", None))

    intel = w.collect("acme.com", search_queries=["uno", "dos", "tres"])

    assert [h.title for h in intel.hits] == ["uno", "dos", "tres"]
    assert intel.queries_run == ["uno", "dos", "tres"]


def test_collect_reads_own_site_pages_that_a_search_points_at(monkeypatch):
    class _Api:
        def results(self, query, *, limit=5):
            return [
                {"url": "https://www.acme.com/nosotros/alta-direccion", "title": "Alta dirección"},
                {"url": "https://prensa.example.com/acme", "title": "Nota", "snippet": "x" * 30},
            ]

    w = HttpWebIntel(search_api=_Api(), max_external_pages=0)
    monkeypatch.setattr(w, "_fetch_home", lambda dom: ("https://acme.com", "<html>Inicio</html>"))
    monkeypatch.setattr(
        w, "_get", lambda url: "<html><body>Gerente General: Ana Ruiz</body></html>"
    )

    intel = w.collect("acme.com", search_queries=["acme directivos"], max_pages=1)

    assert [p.url for p in intel.pages] == [
        "https://acme.com",
        "https://www.acme.com/nosotros/alta-direccion",
    ]
    assert intel.pages[1].source == "site" and "Ana Ruiz" in intel.pages[1].text
    assert [h.url for h in intel.hits] == ["https://prensa.example.com/acme"]


def test_company_subdomains_are_read_as_its_own_site(monkeypatch):
    """soporte.acme.com is Acme talking about itself, not the web about Acme:
    an API result there joins the own-site pages, and a scraped one that gets
    downloaded is labelled as site evidence."""
    monkeypatch.setattr(httpx, "get", _fake_get)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError))

    class _SubdomainApi:
        def results(self, query, *, limit=5):
            return [{"url": "https://soporte.acme.com/nosotros", "title": "Ayuda"},
                    {"url": "https://diario.ec/acme", "title": "Acme contrata"}]

    intel = HttpWebIntel(search_api=_SubdomainApi()).collect(
        "acme.com", search_queries=["acme"], max_pages=1
    )
    assert [h.url for h in intel.hits] == ["https://diario.ec/acme"]
    sub = [p for p in intel.pages if "soporte.acme.com" in p.url]
    assert len(sub) == 1 and sub[0].source == "site" and sub[0].query == "acme"

    from app.application.ports.web_intel import SearchHit, WebIntel

    scraped = WebIntel()
    HttpWebIntel()._fetch_round_robin(
        scraped,
        [[SearchHit("https://soporte.acme.com/nosotros", query="q"),
          SearchHit("https://noticias.ec/acme-crece", query="q")]],
        "acme.com",
    )
    assert [(p.url.split("/")[2], p.source) for p in scraped.pages] == [
        ("soporte.acme.com", "site"), ("noticias.ec", "web")
    ]
