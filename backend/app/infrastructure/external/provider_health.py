"""«Probar conexión» de la vista de integraciones.

Llamadas de solo lectura que no consumen créditos ni tokens: listar modelos
(OpenAI, Anthropic), el endpoint de salud de Apollo y el usuario de Apify. Nunca devuelve la clave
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
    except httpx.HTTPError as exc:
        return HealthResult(False, f"No se pudo conectar: {type(exc).__name__}.")
    return HealthResult(False, f"Proveedor desconocido: {provider}")
