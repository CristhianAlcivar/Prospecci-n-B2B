"""SSRF-safe fetching of URLs that a user (or a web page) chose.

Every hop is validated, the first request and each redirect: only http/https,
only ports 80/443, and the host must not resolve to a loopback, private,
link-local, multicast, reserved or unspecified address (IPv4 or IPv6).
Redirects are followed by hand so each Location goes through the same check.

Known limit: the name is resolved here and again by the HTTP client, so a DNS
rebinding race is not closed; the network egress policy should back this up.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

ALLOWED_SCHEMES = frozenset({"http", "https"})
ALLOWED_PORTS = frozenset({80, 443})
MAX_REDIRECTS = 5
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})


class UnsafeUrlError(ValueError):
    """The URL (or a redirect target) points somewhere we must not fetch."""


def _resolve(host: str) -> list[str]:
    """All addresses ``host`` resolves to. Isolated so tests can mock DNS."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [i[4][0] for i in infos]


def _is_public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped  # ::ffff:127.0.0.1 is loopback in disguise
    return not (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def validate_url(url: str) -> str:
    """Return ``url`` if it is safe to fetch, else raise UnsafeUrlError."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise UnsafeUrlError(f"esquema no permitido: {parsed.scheme or '(vacío)'}")
    host = parsed.hostname
    if not host:
        raise UnsafeUrlError("URL sin host")
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except ValueError as exc:
        raise UnsafeUrlError("puerto inválido") from exc
    if port not in ALLOWED_PORTS:
        raise UnsafeUrlError(f"puerto no permitido: {port}")
    try:
        ipaddress.ip_address(host)
        addresses = [host]  # literal IP: no DNS involved
    except ValueError:
        try:
            addresses = _resolve(host)
        except OSError as exc:
            raise UnsafeUrlError(f"no se pudo resolver {host}") from exc
    if not addresses:
        raise UnsafeUrlError(f"{host} no resuelve a ninguna IP")
    for ip in addresses:
        if not _is_public(ip):
            raise UnsafeUrlError(f"{host} resuelve a una IP no pública ({ip})")
    return url


def safe_get(
    url: str,
    *,
    max_redirects: int = MAX_REDIRECTS,
    **kwargs,
) -> httpx.Response:
    """``httpx.get`` that validates the URL and every redirect hop."""
    kwargs.pop("follow_redirects", None)
    current = url
    for _ in range(max_redirects + 1):
        validate_url(current)
        resp = httpx.get(current, follow_redirects=False, **kwargs)
        location = resp.headers.get("location")
        if resp.status_code in _REDIRECT_CODES and location:
            current = urljoin(current, location)
            continue
        return resp
    raise UnsafeUrlError("demasiadas redirecciones")
