"""Unit tests for the search-API domain finder (Serper) + composite fallback.

Parsing is tested with synthetic JSON (no network). The composite must prefer
the primary and fall back to scraping when the primary errors or is empty.
"""
from __future__ import annotations

from app.infrastructure.external.http_search import CompositeDomainFinder, SerperSearch


def test_parse_extracts_external_domains_in_order_skipping_directories():
    data = {
        "organic": [
            {"link": "https://www.bancopichincha.com.ec/contacto"},
            {"link": "https://es.wikipedia.org/wiki/Banco_Pichincha"},  # denied
            {"link": "https://www.linkedin.com/company/banco-pichincha"},  # denied
            {"link": "https://bancopichincha.com.ec/personas"},  # dup domain
            {"link": "https://otra-empresa.com"},
        ]
    }
    out = SerperSearch._parse(data, limit=6)
    assert out == ["bancopichincha.com.ec", "otra-empresa.com"]


def test_parse_handles_empty_and_malformed():
    assert SerperSearch._parse({}, limit=6) == []
    assert SerperSearch._parse({"organic": [None, {}, {"link": ""}]}, limit=6) == []


def test_parse_respects_limit():
    data = {"organic": [{"link": f"https://e{i}.com"} for i in range(10)]}
    assert len(SerperSearch._parse(data, limit=3)) == 3


class _Stub:
    def __init__(self, domain=None, candidates=None, raise_it=False):
        self._domain = domain
        self._candidates = candidates or []
        self._raise = raise_it

    def find_domain(self, name, hint=""):
        if self._raise:
            raise RuntimeError("boom")
        return self._domain

    def find_candidates(self, name, ruc="", province="", limit=6):
        if self._raise:
            raise RuntimeError("boom")
        return list(self._candidates)


def test_composite_prefers_primary():
    c = CompositeDomainFinder(_Stub(domain="api.ec", candidates=["api.ec"]), _Stub(domain="scrape.com"))
    assert c.find_domain("X") == "api.ec"
    assert c.find_candidates("X") == ["api.ec"]


def test_composite_falls_back_when_primary_empty():
    c = CompositeDomainFinder(_Stub(domain=None, candidates=[]), _Stub(domain="scrape.com", candidates=["scrape.com"]))
    assert c.find_domain("X") == "scrape.com"
    assert c.find_candidates("X") == ["scrape.com"]


def test_composite_falls_back_when_primary_raises():
    c = CompositeDomainFinder(_Stub(raise_it=True), _Stub(domain="scrape.com", candidates=["scrape.com"]))
    assert c.find_domain("X") == "scrape.com"
    assert c.find_candidates("X") == ["scrape.com"]


def test_results_keep_title_and_snippet(monkeypatch):
    import httpx

    payload = {
        "organic": [
            {"link": "https://www.linkedin.com/company/x", "title": "LI", "snippet": "s"},
            {"link": "https://diario.ec/acme", "title": "Acme contrata",
             "snippet": "Acme busca asesores de call center."},
            {"link": "https://otro.ec/a", "title": "Otro"},
        ]
    }
    monkeypatch.setattr(
        httpx, "post",
        lambda *a, **k: httpx.Response(200, json=payload, request=httpx.Request("POST", "https://x")),
    )
    s = SerperSearch("k")
    rows = s.results("acme", limit=5)
    assert rows == [
        {"url": "https://diario.ec/acme", "title": "Acme contrata",
         "snippet": "Acme busca asesores de call center."},
        {"url": "https://otro.ec/a", "title": "Otro", "snippet": None},
    ]
    assert s.result_urls("acme", limit=1) == ["https://diario.ec/acme"]
