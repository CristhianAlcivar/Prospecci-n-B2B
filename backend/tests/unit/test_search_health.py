"""«Probar conexión» de Serper, SearXNG y OpenSERP (sin red)."""
from __future__ import annotations

from types import SimpleNamespace

import httpx

from app.application.integrations import BY_KEY, GROUPS
from app.infrastructure.external import provider_health
from app.infrastructure.external.provider_health import check


def _settings(**kw):
    base = dict(
        search_api_key="k" * 20,
        search_api_base_url="https://google.serper.dev",
        search_api_provider="serper",
        searxng_url="http://searxng:8080",
        openserp_url="http://openserp:7000",
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _resp(status, payload=None, url="http://x"):
    return httpx.Response(status, json=payload if payload is not None else {}, request=httpx.Request("GET", url))


def test_groups_and_fields_are_in_the_view():
    groups = {g.key: g.test for g in GROUPS}
    assert groups["serper"] == "serper" and groups["searxng"] == "searxng"
    assert groups["openserp"] == "openserp"
    assert BY_KEY["search_api_key"].group == "serper" and BY_KEY["search_api_key"].kind == "secret"
    assert BY_KEY["searxng_url"].group == "searxng" and BY_KEY["openserp_url"].group == "openserp"


def test_serper_checks_the_account_without_spending_searches(monkeypatch):
    seen = []

    def _get(url, headers):
        seen.append((url, headers))
        return _resp(200, {"balance": 2499})

    monkeypatch.setattr(provider_health, "_get", _get)
    res = check("serper", _settings())
    assert res.ok and "2499" in res.message
    assert seen[0][0] == "https://google.serper.dev/account"
    assert "respaldo" in check("serper", _settings(search_api_provider="openai")).message

    monkeypatch.setattr(provider_health, "_get", lambda url, headers: _resp(403))
    assert not check("serper", _settings()).ok
    assert "Falta" in check("serper", _settings(search_api_key="")).message


def test_searxng_check_reports_json_and_blocked_engines(monkeypatch):
    replies = {
        "ok": _resp(200, {"results": [{"url": "https://a.ec"}], "unresponsive_engines": [["google", "x"]]}),
        "nojson": _resp(403),
        "blocked": _resp(200, {"results": [], "unresponsive_engines": [["bing", "CAPTCHA"]]}),
    }
    for case, expect_ok, needle in (
        ("ok", True, "google"),
        ("nojson", False, "search.formats"),
        ("blocked", False, "bing"),
    ):
        monkeypatch.setattr(httpx, "get", lambda *a, _r=replies[case], **k: _r)
        res = check("searxng", _settings())
        assert res.ok is expect_ok and needle in res.message, case
    assert "Falta" in check("searxng", _settings(searxng_url="")).message


def test_openserp_check_lists_ready_engines(monkeypatch):
    health = {"engines": [{"name": "google", "status": "ready"}, {"name": "bing", "status": "ready"}]}
    monkeypatch.setattr(provider_health, "_get", lambda url, headers: _resp(200, health))
    res = check("openserp", _settings())
    assert res.ok and "google, bing" in res.message
    monkeypatch.setattr(provider_health, "_get", lambda url, headers: _resp(403))
    assert "AirPlay" in check("openserp", _settings()).message
