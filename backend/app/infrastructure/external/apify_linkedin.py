"""Personas de LinkedIn de una empresa vía un actor de Apify.

Sirve a UNA cosa: rellenar los roles vacíos del mapa de decisores. Corre un
actor «company employees» (por defecto ``harvestapi~linkedin-company-employees``)
acotado a la página de LinkedIn de la empresa y filtrado por los cargos de los
roles que faltan. Es una búsqueda, no un revelado: no trae correos ni
teléfonos.

Reglas, como en Apollo:
* Sin página de empresa de LinkedIn no se llama: sin ese filtro el actor
  devolvería gente de otras empresas.
* Cobra por perfil devuelto: ``max_profiles`` acota cada búsqueda.
* Nunca lanza: los errores vuelven en ``EmployeeDirectory.error``.

La salida de los actores varía entre versiones y autores, así que se lee
con varias claves alternativas y se descarta lo que no traiga nombre.
"""
from __future__ import annotations

import logging
from urllib.parse import urlparse

import httpx

from ...application.dto.external import EmployeeDirectory, EmployeeRecord

logger = logging.getLogger("prospeccion.enrichment")

SOURCE = "linkedin"
DEFAULT_ACTOR = "harvestapi~linkedin-company-employees"
# El actor corre de forma síncrona: Apify corta a los ``_RUN_TIMEOUT`` s y
# devuelve lo que haya; httpx espera un poco más.
_RUN_TIMEOUT = 120


def company_page(url: str | None) -> str | None:
    """``https://www.linkedin.com/company/<slug>/`` o None si no es una página
    de empresa (un perfil personal o una URL cualquiera no sirven de filtro)."""
    raw = (url or "").strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = f"https://{raw}"
    u = urlparse(raw)
    host = (u.hostname or "").lower()
    if not (host == "linkedin.com" or host.endswith(".linkedin.com")):
        return None
    parts = [p for p in u.path.split("/") if p]
    if len(parts) < 2 or parts[0].lower() not in ("company", "school", "showcase"):
        return None
    return f"https://www.linkedin.com/{parts[0].lower()}/{parts[1]}/"


class ApifyLinkedInPeople:
    def __init__(
        self,
        api_token: str,
        base_url: str = "https://api.apify.com/v2",
        actor: str = DEFAULT_ACTOR,
        *,
        max_profiles: int = 10,
    ) -> None:
        self._token = api_token
        self._base = (base_url or "https://api.apify.com/v2").rstrip("/")
        # La API acepta «usuario~actor»; la consola muestra «usuario/actor».
        self._actor = (actor or DEFAULT_ACTOR).strip().replace("/", "~")
        self._max = max(1, int(max_profiles or 1))

    def find_people(
        self, *, linkedin_url: str | None, name: str, titles: list[str], limit: int = 10
    ) -> EmployeeDirectory:
        page = company_page(linkedin_url)
        if page is None:
            return EmployeeDirectory(
                provider=SOURCE,
                error="la empresa no tiene página de LinkedIn confirmada",
            )
        clean = [t.strip() for t in (titles or []) if (t or "").strip()]
        if not clean:
            return EmployeeDirectory(provider=SOURCE, error="no hay cargos que buscar")
        cap = min(max(limit, 1), self._max)
        body = {"companies": [page], "jobTitles": clean, "maxItems": cap}
        try:
            resp = httpx.post(
                f"{self._base}/acts/{self._actor}/run-sync-get-dataset-items",
                headers={"Authorization": f"Bearer {self._token}"},
                params={"timeout": _RUN_TIMEOUT, "maxItems": cap},
                json=body,
                timeout=_RUN_TIMEOUT + 30,
            )
            resp.raise_for_status()
            items = resp.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            logger.warning("Apify LinkedIn search failed for %s: HTTP %s", page, code)
            return EmployeeDirectory(provider=SOURCE, error=_explain(code))
        except Exception as exc:
            logger.warning("Apify LinkedIn search failed for %s: %s", page, exc)
            return EmployeeDirectory(provider=SOURCE, error=f"Apify: {type(exc).__name__}")
        if not isinstance(items, list):
            return EmployeeDirectory(provider=SOURCE, error="Apify devolvió una respuesta inesperada")
        employees = [e for e in (_to_employee(i, name) for i in items if isinstance(i, dict)) if e]
        employees = employees[:cap]
        return EmployeeDirectory(employees=employees, total=len(employees), provider=SOURCE)


def _explain(code: int) -> str:
    if code in (401, 403):
        return "Apify rechazó el token o no tiene permiso para el actor"
    if code == 402:
        return "Apify: sin saldo o el actor exige un plan de pago"
    if code == 404:
        return "Apify: no existe el actor configurado"
    if code == 408:
        return "Apify: el actor tardó demasiado"
    if code == 429:
        return "Apify: demasiadas solicitudes (cuota)"
    return f"Apify respondió HTTP {code}"


def _first(d: dict, *keys: str) -> str | None:
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def _to_employee(item: dict, company_name: str) -> EmployeeRecord | None:
    name = _first(item, "fullName", "name")
    if not name:
        name = " ".join(
            p for p in (_first(item, "firstName"), _first(item, "lastName")) if p
        ) or None
    if not name:
        return None

    # Cargo actual: el puesto en ESTA empresa si viene la experiencia; si no,
    # el primero actual; si no, el titular del perfil.
    positions = item.get("currentPosition") or item.get("currentPositions") or item.get("experience") or []
    if isinstance(positions, dict):
        positions = [positions]
    title = None
    target = (company_name or "").strip().lower()
    for pos in positions if isinstance(positions, list) else []:
        if not isinstance(pos, dict):
            continue
        t = _first(pos, "position", "title", "jobTitle")
        if not t:
            continue
        comp = (_first(pos, "companyName", "company") or "").lower()
        if title is None:
            title = t
        if target and comp and (target in comp or comp in target):
            title = t
            break
    headline = _first(item, "headline", "occupation", "summary")
    title = title or _first(item, "position", "jobTitle", "title") or headline

    loc = item.get("location")
    if isinstance(loc, dict):
        location = _first(loc, "linkedinText", "text", "name", "default")
        if not location and isinstance(loc.get("parsed"), dict):
            location = _first(loc["parsed"], "text", "city", "country")
    else:
        location = loc.strip() if isinstance(loc, str) and loc.strip() else None

    url = _first(item, "linkedinUrl", "profileUrl", "url")
    if not url and _first(item, "publicIdentifier"):
        url = f"https://www.linkedin.com/in/{_first(item, 'publicIdentifier')}/"
    photo = _first(item, "photo", "pictureUrl", "profilePicture", "avatar")
    if not photo and isinstance(item.get("profilePicture"), dict):
        photo = _first(item["profilePicture"], "url")

    return EmployeeRecord(
        name=name,
        title=title,
        location=location,
        linkedin_url=url,
        photo_url=photo,
        headline=headline,
        source=SOURCE,
        raw={k: item.get(k) for k in ("id", "publicIdentifier") if item.get(k)},
    )
