"""«Probar conexión» de la vista de integraciones.

Llamadas de solo lectura que no consumen créditos ni tokens: listar modelos
(OpenAI, Anthropic), el endpoint de salud de Apollo, el usuario de Apify, la
cuenta de Serper (con su saldo), una búsqueda de prueba en SearXNG (propio,
gratis) y la salud de OpenSERP. Nunca devuelve la clave
ni el cuerpo de la respuesta: solo si funcionó y un mensaje corto.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

import httpx


@dataclass
class HealthResult:
    ok: bool
    message: str
    status: int | None = None

    def as_dict(self) -> dict:
        return {"ok": self.ok, "message": self.message, "status": self.status}


def _get(url: str, headers: dict) -> httpx.Response:
    return httpx.get(url, headers=headers, timeout=10.0, follow_redirects=False)


def _explain(resp: httpx.Response, ok_message: str) -> HealthResult:
    if resp.status_code == 200:
        return HealthResult(True, ok_message, 200)
    if resp.status_code in (401, 403):
        return HealthResult(False, "La clave no es válida o no tiene permiso.", resp.status_code)
    if resp.status_code == 429:
        return HealthResult(False, "El proveedor respondió «demasiadas solicitudes» (cuota).", 429)
    return HealthResult(False, f"El proveedor respondió HTTP {resp.status_code}.", resp.status_code)


def check(provider: str, settings) -> HealthResult:
    try:
        if provider == "openai":
            key = (settings.openai_api_key or "").strip()
            if not key:
                return HealthResult(False, "Falta la API key de OpenAI.")
            base = (settings.openai_base_url or "https://api.openai.com/v1").rstrip("/")
            resp = _get(f"{base}/models", {"Authorization": f"Bearer {key}"})
            return _explain(resp, "OpenAI responde y acepta la clave.")
        if provider == "anthropic":
            key = (settings.anthropic_api_key or "").strip()
            if not key:
                return HealthResult(False, "Falta la API key de Anthropic.")
            base = (settings.anthropic_base_url or "https://api.anthropic.com").rstrip("/")
            resp = _get(f"{base}/v1/models", {"x-api-key": key, "anthropic-version": "2023-06-01"})
            return _explain(resp, "Claude (Anthropic) responde y acepta la clave.")
        if provider == "apollo":
            key = (settings.apollo_api_key or "").strip()
            if not key:
                return HealthResult(False, "Falta la API key de Apollo.")
            u = urlparse(settings.apollo_base_url or "https://api.apollo.io/api/v1")
            resp = _get(f"{u.scheme}://{u.netloc}/v1/auth/health", {"X-Api-Key": key, "Cache-Control": "no-cache"})
            if resp.status_code == 200:
                try:
                    logged = bool(resp.json().get("is_logged_in"))
                except Exception:
                    logged = False
                if not logged:
                    return HealthResult(False, "Apollo responde, pero no reconoce la clave.", 200)
            return _explain(resp, "Apollo responde y acepta la clave.")
        if provider == "apify":
            key = (settings.apify_api_token or "").strip()
            if not key:
                return HealthResult(False, "Falta el token de Apify.")
            base = (settings.apify_base_url or "https://api.apify.com/v2").rstrip("/")
            resp = _get(f"{base}/users/me", {"Authorization": f"Bearer {key}"})
            return _explain(resp, "Apify responde y acepta el token.")
        if provider == "serper":
            return _check_serper(settings)
        if provider == "searxng":
            return _check_searxng(settings)
        if provider == "openserp":
            return _check_openserp(settings)
    except httpx.HTTPError as exc:
        return HealthResult(False, f"No se pudo conectar: {type(exc).__name__}.")
    return HealthResult(False, f"Proveedor desconocido: {provider}")


def _check_serper(settings) -> HealthResult:
    """``/account`` valida la clave sin gastar búsquedas y trae el saldo."""
    key = (settings.search_api_key or "").strip()
    if not key:
        return HealthResult(False, "Falta la API key de Serper.")
    base = (settings.search_api_base_url or "https://google.serper.dev").rstrip("/")
    resp = _get(f"{base}/account", {"X-API-KEY": key})
    if resp.status_code != 200:
        return _explain(resp, "")
    try:
        balance = resp.json().get("balance")
    except Exception:
        balance = None
    extra = f" Quedan {balance} búsquedas." if isinstance(balance, int) else ""
    note = ""
    if (settings.search_api_provider or "serper").lower() != "serper":
        note = " Ojo: la API de respaldo elegida no es «serper», así que no se usa."
    return HealthResult(True, f"Serper responde y acepta la clave.{extra}{note}", 200)


def _check_searxng(settings) -> HealthResult:
    """Una búsqueda real en JSON: comprueba que responde, que acepta
    format=json y cuántos de sus buscadores contestan."""
    url = (settings.searxng_url or "").strip().rstrip("/")
    if not url:
        return HealthResult(False, "Falta la URL de SearXNG.")
    resp = httpx.get(
        f"{url}/search",
        params={"q": "ecuador", "format": "json"},
        timeout=20.0,
        follow_redirects=False,
    )
    if resp.status_code == 403:
        return HealthResult(False, "SearXNG responde, pero no acepta JSON: añade «json» a search.formats.", 403)
    if resp.status_code != 200:
        return HealthResult(False, f"SearXNG respondió HTTP {resp.status_code}.", resp.status_code)
    try:
        data = resp.json()
    except ValueError:
        return HealthResult(False, "Esa URL responde, pero no es SearXNG (no devuelve JSON).", 200)
    down = [str(d[0]) for d in data.get("unresponsive_engines") or [] if isinstance(d, list) and d]
    found = len(data.get("results") or [])
    if not found:
        why = f" Bloqueados: {', '.join(down)}." if down else ""
        return HealthResult(False, f"SearXNG responde, pero ningún buscador devolvió resultados.{why}", 200)
    why = f" Sin respuesta ahora: {', '.join(down)}." if down else ""
    return HealthResult(True, f"SearXNG responde ({found} resultados de prueba).{why}", 200)


def _check_openserp(settings) -> HealthResult:
    """``/health`` dice si el servidor y sus buscadores están listos (no
    lanza ninguna búsqueda: abrir el navegador cuesta segundos)."""
    url = (settings.openserp_url or "").strip().rstrip("/")
    if not url:
        return HealthResult(False, "Falta la URL de OpenSERP.")
    resp = _get(f"{url}/health", {"Accept": "application/json"})
    if resp.status_code != 200:
        hint = " ¿Puerto 7000 en macOS? Ahí responde AirPlay." if resp.status_code == 403 else ""
        return HealthResult(False, f"OpenSERP respondió HTTP {resp.status_code}.{hint}", resp.status_code)
    try:
        data = resp.json()
    except ValueError:
        return HealthResult(False, "Esa URL responde, pero no es OpenSERP (no devuelve JSON).", 200)
    ready = [e.get("name") for e in data.get("engines") or [] if isinstance(e, dict) and e.get("status") == "ready"]
    if not ready:
        return HealthResult(False, "OpenSERP responde, pero no tiene buscadores listos.", 200)
    return HealthResult(True, f"OpenSERP responde. Buscadores listos: {', '.join(ready)}.", 200)
