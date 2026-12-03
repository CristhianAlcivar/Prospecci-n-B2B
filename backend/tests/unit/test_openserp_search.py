"""OpenSERP como API de búsqueda y la cadena SearXNG -> OpenSERP -> API.

Sin red: ``httpx.get`` se sustituye por respuestas sintéticas.
"""
from __future__ import annotations

import httpx
import pytest

from app.infrastructure.external.openserp_search import OpenserpSearch
from app.infrastructure.external.searxng_search import ChainedSearch, SearchUnavailable


def _reply(payload=None, status=200, calls=None):
    def _get(url, params=None, **kw):
        if calls is not None:
            calls.append((url, params))
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(status, json=payload or {}, request=httpx.Request("GET", url))

    return _get


_OK = {
    "meta": {"engines_responded": ["google"], "engines_failed": ["duckduckgo"]},
    "results": [
        {"type": "ad", "url": "https://anuncio.com", "title": "Anuncio"},
        {"type": "organic", "engine": "google", "url": "https://ec.linkedin.com/in/ana-paz",
         "title": "Ana Paz - Gerente de TI - Acme | LinkedIn", "snippet": "Experiencia: Acme"},
        {"type": "organic", "url": "https://acme.com.ec/", "title": "Acme", "snippet": "Somos Acme"},
        {"type": "organic", "url": "/relativa", "title": "sin host"},
    ],
}


def test_megasearch_query_and_row_mapping(monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "get", _reply(_OK, calls=calls))
    s = OpenserpSearch("http://openserp:7000/")
    profiles = s.profile_results('site:linkedin.com/in "Acme"')
    url, params = calls[0]
    assert url == "http://openserp:7000/mega/search"
    assert params["text"] == 'site:linkedin.com/in "Acme"'
    assert params["engines"] == "google,bing,duckduckgo" and params["mode"] == "balanced"
    assert [p["url"] for p in profiles] == ["https://ec.linkedin.com/in/ana-paz"]
    assert profiles[0]["snippet"] == "Experiencia: Acme"
    # Ads and host-less rows never reach the caller.
    assert [r["url"] for r in s.raw_results("acme")] == [
        "https://ec.linkedin.com/in/ana-paz",
        "https://acme.com.ec/",
    ]


@pytest.mark.parametrize(
    "reply,needle",
    [
        (_reply(httpx.ReadTimeout("x")), "inaccesible"),
        (_reply({}, status=503), "HTTP 503"),
        (
            _reply({"error": "all_engines_failed", "message": "google: rate_limited"}, status=502),
            "HTTP 502: google: rate_limited",
        ),
        (
            _reply({
                "meta": {
                    "engines_responded": [],
                    "engines_failed": ["google", "duckduckgo"],
                    "engine_errors": [
                        {"engine": "google", "error": "blocked", "message": "rate_limited"},
                        {"engine": "duckduckgo", "error": "captcha_detected"},
                    ],
                },
                "results": [],
            }),
            "google: rate_limited",
        ),
    ],
)
def test_failures_raise_so_the_chain_moves_on(monkeypatch, reply, needle):
    monkeypatch.setattr(httpx, "get", reply)
    with pytest.raises(SearchUnavailable, match=needle):
        OpenserpSearch("http://o").results("q")


def test_empty_answer_from_a_working_engine_is_not_a_failure(monkeypatch):
    monkeypatch.setattr(
        httpx, "get", _reply({"meta": {"engines_responded": ["bing"]}, "results": []})
    )
    assert OpenserpSearch("http://o").results("q") == []


class _Src:
    def __init__(self, rows=None, boom=False):
        self.rows, self.boom, self.calls = rows or [], boom, 0

    def profile_results(self, query, *, limit=10):
        self.calls += 1
        if self.boom:
            raise SearchUnavailable("bloqueado")
        return self.rows


def test_three_source_chain_stops_at_the_first_that_answers():
    found = [{"url": "https://ec.linkedin.com/in/ana"}]
    searx, openserp, api = _Src(boom=True), _Src(found), _Src([{"url": "x"}])
    chain = ChainedSearch(searx, ChainedSearch(openserp, api))
    assert chain.profile_results("q") == found
    assert (searx.calls, openserp.calls, api.calls) == (1, 1, 0)

    searx, openserp, api = _Src(boom=True), _Src(boom=True), _Src([{"url": "x"}])
    assert ChainedSearch(searx, ChainedSearch(openserp, api)).profile_results("q") == [{"url": "x"}]


def test_container_lines_up_searxng_then_openserp_then_the_api():
    from types import SimpleNamespace

    from app.container import Container
    from app.infrastructure.external.openserp_search import OpenserpSearch as O
    from app.infrastructure.external.searxng_search import SearxngSearch as S

    fake = SimpleNamespace(
        settings=SimpleNamespace(searxng_url="http://s", openserp_url="http://o")
    )
    api = object()
    chain = Container._with_self_hosted(fake, api)
    assert isinstance(chain._primary, S)
    assert isinstance(chain._secondary._primary, O) and chain._secondary._secondary is api

    fake.settings.searxng_url = ""
    assert isinstance(Container._with_self_hosted(fake, None), O)
    fake.settings.openserp_url = None
    assert Container._with_self_hosted(fake, api) is api
