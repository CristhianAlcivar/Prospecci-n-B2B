"""SSRF guard: every hop is validated; DNS is mocked, no real network."""
from __future__ import annotations

import httpx
import pytest

from app.infrastructure.external import safe_http
from app.infrastructure.external.safe_http import UnsafeUrlError, safe_get, validate_url
from app.infrastructure.external.site_crawler import HttpWebIntel
from app.infrastructure.tech_detection.http_detector import HttpTechDetector


def _dns(monkeypatch, mapping):
    monkeypatch.setattr(safe_http, "_resolve", lambda host: mapping[host])


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1", "10.0.0.5", "172.16.3.1", "192.168.1.1", "169.254.169.254",
        "224.0.0.1", "240.0.0.1", "0.0.0.0", "100.64.0.1",
        "::1", "fe80::1", "fc00::1", "ff02::1", "::", "::ffff:127.0.0.1",
    ],
)
def test_rejects_non_public_resolution(monkeypatch, ip):
    _dns(monkeypatch, {"evil.example": [ip]})
    with pytest.raises(UnsafeUrlError):
        validate_url("http://evil.example/")


def test_rejects_when_any_address_is_private(monkeypatch):
    _dns(monkeypatch, {"mixed.example": ["93.184.216.34", "10.0.0.1"]})
    with pytest.raises(UnsafeUrlError):
        validate_url("https://mixed.example/")


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd", "ftp://example.com/", "gopher://example.com/",
        "http://example.com:8080/", "https://example.com:22/",
        "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest/meta-data",
        "http:///nohost",
    ],
)
def test_rejects_scheme_port_and_literal_ips(monkeypatch, url):
    _dns(monkeypatch, {"example.com": ["93.184.216.34"]})
    with pytest.raises(UnsafeUrlError):
        validate_url(url)


def test_accepts_public_host(monkeypatch):
    _dns(monkeypatch, {"example.com": ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]})
    assert validate_url("https://example.com/x") == "https://example.com/x"
    assert validate_url("http://example.com:80/") == "http://example.com:80/"


def test_each_redirect_hop_is_validated(monkeypatch):
    _dns(monkeypatch, {"ok.example": ["93.184.216.34"], "internal.example": ["10.1.1.1"]})
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        assert kw["follow_redirects"] is False
        if "ok.example" in url:
            return httpx.Response(
                302, headers={"location": "http://internal.example/admin"},
                request=httpx.Request("GET", url),
            )
        raise AssertionError("the internal hop must never be requested")

    monkeypatch.setattr(httpx, "get", fake_get)
    with pytest.raises(UnsafeUrlError):
        safe_get("https://ok.example/")
    assert calls == ["https://ok.example/"]


def test_redirect_to_metadata_literal_ip_is_blocked(monkeypatch):
    def fake_get(url, **kw):
        return httpx.Response(
            301, headers={"location": "http://169.254.169.254/latest/meta-data/"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", fake_get)
    with pytest.raises(UnsafeUrlError):
        safe_get("https://example.com/")


def test_follows_safe_redirects_and_caps_loops(monkeypatch):
    def fake_get(url, **kw):
        if url.endswith("/a"):
            return httpx.Response(302, headers={"location": "/b"}, request=httpx.Request("GET", url))
        return httpx.Response(200, text="hola", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    assert safe_get("https://example.com/a").text == "hola"

    monkeypatch.setattr(
        httpx, "get",
        lambda url, **kw: httpx.Response(302, headers={"location": "/a"}, request=httpx.Request("GET", url)),
    )
    with pytest.raises(UnsafeUrlError):
        safe_get("https://example.com/a")


def test_crawler_and_tech_detector_refuse_internal_hosts(monkeypatch):
    _dns(monkeypatch, {"intranet.example": ["192.168.0.10"]})

    def boom(*a, **k):
        raise AssertionError("no request may leave for an internal host")

    monkeypatch.setattr(httpx, "get", boom)
    assert HttpWebIntel()._get("http://intranet.example/") is None
    det = HttpTechDetector().detect("http://intranet.example/")
    assert det.category == "error"
