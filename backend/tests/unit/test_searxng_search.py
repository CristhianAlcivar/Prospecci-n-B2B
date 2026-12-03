"""SearXNG como API de búsqueda y la cadena SearXNG -> Serper/OpenAI.

Sin red: ``httpx.get`` se sustituye por respuestas sintéticas.
"""
from __future__ import annotations

import httpx
import pytest

from app.infrastructure.external.searxng_search import (
    ChainedSearch,
    SearchUnavailable,
    SearxngSearch,
)
from app.infrastructure.external.site_crawler import HttpWebIntel


def _reply(payload=None, status=200, calls=None):
    def _get(url, params=None, **kw):
        if calls is not None:
            calls.append((url, params))
        req = httpx.Request("GET", url)
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(status, json=payload if payload is not None else {}, request=req)

    return _get


_ROWS = {
    "results": [
        {"url": "https://www.linkedin.com/in/ana-paz", "title": "Ana Paz - Gerente de TI - Acme | LinkedIn",
         "content": "Experiencia: Acme"},
        {"url": "https://acme.com.ec/nosotros", "title": "Nosotros", "content": "Somos Acme"},
        {"url": "https://es.wikipedia.org/wiki/Acme", "title": "Acme", "content": "..."},
        {"title": "sin url"},
        {"url": "http:///go/v1/AXTD", "title": "redirector de Brave"},
    ],
    "unresponsive_engines": [],
}


def test_sends_json_query_and_maps_rows(monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "get", _reply(_ROWS, calls=calls))
    s = SearxngSearch("http://searxng:8080/")
    rows = s.results("acme ecuador", limit=5)
    assert calls[0][0] == "http://searxng:8080/search"
    assert calls[0][1]["format"] == "json" and calls[0][1]["q"] == "acme ecuador"
    # results() drops social hosts and directories, as with Serper.
    assert [r["url"] for r in rows] == ["https://acme.com.ec/nosotros"]
    assert rows[0]["snippet"] == "Somos Acme"
    profiles = s.profile_results('site:linkedin.com/in "Acme"')
    assert [p["title"] for p in profiles] == ["Ana Paz - Gerente de TI - Acme | LinkedIn"]
    assert s.find_domain("Acme") == "acme.com.ec"


@pytest.mark.parametrize(
    "reply,needle",
    [
        (_reply(httpx.ConnectError("x")), "inaccesible"),
        (_reply({}, status=403), "format=json"),
        (_reply({}, status=500), "HTTP 500"),
        (_reply({"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]}), "google"),
    ],
)
def test_failures_raise_so_callers_fall_back(monkeypatch, reply, needle):
    monkeypatch.setattr(httpx, "get", reply)
    with pytest.raises(SearchUnavailable, match=needle):
        SearxngSearch("http://s").results("q")


def test_no_results_with_healthy_engines_is_an_answer(monkeypatch):
    monkeypatch.setattr(httpx, "get", _reply({"results": [], "unresponsive_engines": []}))
    assert SearxngSearch("http://s").results("q") == []


class _Api:
    def __init__(self, rows=None, boom=False):
        self.rows = rows or []
        self.boom = boom
        self.calls = 0

    def results(self, query, *, limit=5):
        self.calls += 1
        if self.boom:
            raise SearchUnavailable("caído")
        return self.rows


def test_chain_uses_secondary_only_when_primary_fails_or_is_empty():
    hit = [{"url": "https://a.ec", "title": "A", "snippet": None}]
    first, second = _Api(hit), _Api([{"url": "https://b.ec"}])
    assert ChainedSearch(first, second).results("q") == hit and second.calls == 0

    assert ChainedSearch(_Api(boom=True), second).results("q") == [{"url": "https://b.ec"}]
    assert ChainedSearch(_Api([]), second).results("q") == [{"url": "https://b.ec"}]


def test_chain_reraises_when_secondary_lacks_the_method():
    with pytest.raises(SearchUnavailable):
        ChainedSearch(_Api(boom=True), object()).results("q")
    assert ChainedSearch(_Api([]), object()).results("q") == []


def test_web_intel_falls_back_to_scraping_when_searxng_is_down(monkeypatch):
    monkeypatch.setattr(httpx, "get", _reply(httpx.ConnectError("x")))
    intel = HttpWebIntel(search_api=SearxngSearch("http://s"))
    scraped = []
    monkeypatch.setattr(
        intel, "_scrape_hits", lambda q, d, **kw: (scraped.append(q) or [], True)
    )
    hits, asked = intel._search_hits("acme", "acme.ec")
    assert scraped == ["acme"] and asked is True and hits == []
