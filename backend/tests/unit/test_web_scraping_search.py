"""Unit tests for the web-scraping prospect fallback (no Apollo).

httpx is monkeypatched: no real network. We verify the DuckDuckGo HTML is
turned into clean company domains, platforms are filtered, and the direct
org_domains path / error paths behave.
"""
from __future__ import annotations

import httpx

from app.application.dto.external import ProspectFilters
from app.infrastructure.external.web_scraping_search import WebScrapingProspectSearch

_SEARCH_URL = "https://html.duckduckgo.com/html/"

# Real DuckDuckGo HTML: direct result hrefs, plus one legacy /l/?uddg= redirect.
_HTML = """
<a class="result__a" href="https://www.acme-cx.com/">Acme CX</a>
<a class="result__url" href="https://www.acme-cx.com/">acme-cx.com</a>
<a class="result__a" href="https://globex.com/contact">Globex</a>
<a class="result__a" href="https://www.linkedin.com/company/x">LinkedIn</a>
<a class="result__a" href="https://clutch.co/ec/call-centers">Clutch directory</a>
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.beta-corp.com%2F&rut=z">Beta</a>
"""


def _resp(text: str) -> httpx.Response:
    return httpx.Response(200, text=text, request=httpx.Request("POST", _SEARCH_URL))


def test_extracts_company_domains_and_filters_platforms(monkeypatch):
    captured = {}

    def fake_post(url, data=None, headers=None, timeout=None, follow_redirects=None):
        captured["url"] = url
        captured["q"] = (data or {}).get("q")
        return _resp(_HTML)

    monkeypatch.setattr(httpx, "post", fake_post)

    res = WebScrapingProspectSearch().search(
        ProspectFilters(keywords="contact center", org_locations=["Ecuador"], per_page=10)
    )

    assert res.provider == "scraping"
    domains = [h.company_domain for h in res.hits]
    assert "acme-cx.com" in domains
    assert "globex.com" in domains
    assert "beta-corp.com" in domains  # legacy uddg redirect still decoded
    assert "linkedin.com" not in domains  # social platform filtered
    assert "clutch.co" not in domains  # B2B directory filtered
    assert domains.count("acme-cx.com") == 1  # deduped across result__a/result__url
    # query was built from keywords + locations
    assert "contact center" in captured["q"] and "Ecuador" in captured["q"]
    # company name derived from the domain
    assert any(h.name == "Acme Cx" for h in res.hits)


_HOMEPAGE = """
<html><body>
  Escríbenos a <a href="mailto:ventas@acme.com">ventas@acme.com</a>
  <a href="https://www.linkedin.com/company/acme">LinkedIn</a>
</body></html>
"""


def test_org_domains_returns_public_homepage_contact(monkeypatch):
    """Employee search without Apollo = the company's own published contact."""

    def boom(*a, **k):  # the search engine must NOT be called
        raise AssertionError("should not hit the search engine for explicit domains")

    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return httpx.Response(200, text=_HOMEPAGE, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "post", boom)
    monkeypatch.setattr(httpx, "get", fake_get)

    res = WebScrapingProspectSearch().search(
        ProspectFilters(org_domains=["https://www.acme.com/x"])
    )
    assert res.provider == "scraping"
    assert len(res.hits) == 1
    hit = res.hits[0]
    assert hit.company_domain == "acme.com"  # normalized from the URL form
    assert hit.title == "Contacto general (web)"
    assert hit.email == "ventas@acme.com"
    assert hit.linkedin_url == "https://www.linkedin.com/company/acme"


def test_org_domains_without_public_contact_explains_apollo(monkeypatch):
    def fake_get(url, headers=None, timeout=None, follow_redirects=None):
        return httpx.Response(
            200, text="<html><body>Sin datos</body></html>",
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    res = WebScrapingProspectSearch().search(ProspectFilters(org_domains=["acme.com"]))
    assert res.hits == []
    assert "APOLLO_API_KEY" in (res.error or "")
    assert "acme.com" in (res.error or "")


def test_no_keywords_returns_helpful_error():
    res = WebScrapingProspectSearch().search(ProspectFilters())
    assert res.hits == []
    assert "filtro de interés" in (res.error or "")


def test_empty_results_page_reports_rate_limit_hint(monkeypatch):
    # HTTP 200 but no result links (rate-limit/captcha page) must not be a
    # silent 0 — the run should explain the likely cause.
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: _resp("<html><body>resuelve el captcha</body></html>")
    )
    res = WebScrapingProspectSearch().search(ProspectFilters(keywords="contact center"))
    assert res.hits == []
    assert "límite temporal" in (res.error or "")


def test_network_error_is_graceful(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("blocked")))
    res = WebScrapingProspectSearch().search(ProspectFilters(keywords="x"))
    assert res.provider == "scraping"
    assert res.hits == []
    assert "falló" in (res.error or "")


def test_news_media_are_not_prospects():
    from app.infrastructure.external.web_scraping_search import WebScrapingProspectSearch

    denied = WebScrapingProspectSearch._is_denied
    for media in ("forbes.com.ec", "www.forbes.com", "primicias.ec", "eluniverso.com"):
        assert denied(media.removeprefix("www.")), media
    for company in ("saludsa.com", "bestdoctors.ec", "ecuasanitas.com"):
        assert not denied(company), company
