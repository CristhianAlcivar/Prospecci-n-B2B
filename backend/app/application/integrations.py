"""Catálogo de integraciones configurables desde la vista de Configuración.

Cada campo es un atributo de ``Settings``. Lo que se guarda desde la vista
tiene prioridad sobre el ``.env``; borrarlo devuelve el valor del ``.env``.
Solo se exponen campos de proveedores externos (claves, URLs, modelos): nada
que cambie la base de datos, la seguridad o el arranque.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlparse

from .errors import ValidationError


@dataclass(frozen=True)
class IntegrationField:
    key: str  # atributo de Settings
    label: str
    group: str
    kind: str = "text"  # text | secret | url | select | bool | routes | int
    options: tuple[str, ...] = ()
    help: str = ""
    placeholder: str = ""


@dataclass(frozen=True)
class IntegrationGroup:
    key: str
    label: str
    description: str
    test: str | None = None  # proveedor que admite «Probar conexión»


GROUPS: tuple[IntegrationGroup, ...] = (
    IntegrationGroup(
        "llm",
        "Modelos de IA",
        "Proveedor por defecto, claves y URLs de OpenAI y Claude, y qué modelo usa cada agente.",
    ),
    IntegrationGroup("openai", "OpenAI", "Clave y endpoint de OpenAI (o compatible).", test="openai"),
    IntegrationGroup("anthropic", "Claude (Anthropic)", "Clave y endpoint de Anthropic.", test="anthropic"),
    IntegrationGroup(
        "apollo",
        "Apollo",
        "Búsqueda de empresas y personas, mapa de decisores y revelado de contactos.",
        test="apollo",
    ),
    IntegrationGroup(
        "apify",
        "Apify (LinkedIn)",
        "Busca en LinkedIn a las personas de los roles vacíos del mapa de decisores.",
        test="apify",
    ),
    IntegrationGroup(
        "serper",
        "Serper (Google por API)",
        "Respaldo de pago de la búsqueda web: solo se usa cuando SearXNG y OpenSERP no consiguen resultados.",
        test="serper",
    ),
    IntegrationGroup(
        "searxng",
        "SearXNG",
        "Metabuscador propio y gratis: primera fuente de toda búsqueda web.",
        test="searxng",
    ),
    IntegrationGroup(
        "openserp",
        "OpenSERP",
        "Buscador propio con navegador real (Google, Bing, DuckDuckGo): segunda fuente, tras SearXNG.",
        test="openserp",
    ),
    IntegrationGroup(
        "web",
        "Búsqueda web",
        "Encontrar empresas y sus sitios web fuera del registro, y perfiles de LinkedIn.",
    ),
)

FIELDS: tuple[IntegrationField, ...] = (
    IntegrationField(
        "llm_provider", "Proveedor por defecto", "llm", "select", ("fake", "openai", "anthropic"),
        help="«fake» = simulado: no llama a ningún modelo (solo para pruebas).",
    ),
    IntegrationField("llm_model", "Modelo por defecto", "llm", placeholder="gpt-5.6 o claude-sonnet-5-5"),
    IntegrationField(
        "llm_routes", "Modelo por agente", "llm", "routes",
        help=(
            "agente=proveedor:modelo|respaldo; separados por «;». Agentes: research, signals, "
            "brief, outreach, validator, people, orchestrator, memory, identity, notes, filters."
        ),
        placeholder="research=anthropic:claude-sonnet-5-5|openai:gpt-5.6;validator=openai:gpt-5.6",
    ),
    IntegrationField(
        "llm_fallback", "Respaldo del modelo por defecto", "llm",
        help="proveedor:modelo|… — entra si el modelo por defecto falla.",
        placeholder="openai:gpt-5.6",
    ),
    IntegrationField("openai_api_key", "API key", "openai", "secret", placeholder="sk-…"),
    IntegrationField(
        "openai_base_url", "URL base", "openai", "url",
        help="Vacío = endpoint oficial. Útil para un gateway, proxy o Azure OpenAI.",
        placeholder="https://api.openai.com/v1",
    ),
    IntegrationField("anthropic_api_key", "API key", "anthropic", "secret", placeholder="sk-ant-…"),
    IntegrationField(
        "anthropic_base_url", "URL base", "anthropic", "url",
        help="Vacío = endpoint oficial.",
        placeholder="https://api.anthropic.com",
    ),
    IntegrationField("apollo_api_key", "API key", "apollo", "secret"),
    IntegrationField("apollo_base_url", "URL base", "apollo", "url", placeholder="https://api.apollo.io/api/v1"),
    IntegrationField(
        "enrichment_provider", "Revelar contactos con", "apollo", "select", ("mock", "apollo", "http"),
        help="«apollo» gasta créditos al revelar correos; «mock» = datos de demostración.",
    ),
    IntegrationField("apify_api_token", "API token", "apify", "secret", placeholder="apify_api_…"),
    IntegrationField(
        "apify_linkedin_actor", "Actor de LinkedIn", "apify",
        help="Actor que lista empleados de una página de empresa de LinkedIn. Cobra por perfil devuelto.",
        placeholder="harvestapi~linkedin-company-employees",
    ),
    IntegrationField(
        "apify_max_profiles", "Máximo de perfiles por búsqueda", "apify", "int",
        help="Tope de perfiles que puede devolver (y cobrar) cada «Rellenar huecos». Entre 1 y 100.",
        placeholder="10",
    ),
    IntegrationField(
        "prospect_scraping_enabled", "Buscar empresas en la web pública", "web", "bool",
        help="Respaldo sin clave: busca sitios de empresas en buscadores públicos.",
    ),
    IntegrationField(
        "search_api_key", "API key", "serper", "secret",
        help="Clave de serper.dev. Se usa con «API de búsqueda de respaldo» = serper.",
    ),
    IntegrationField(
        "search_api_base_url", "URL base", "serper", "url",
        placeholder="https://google.serper.dev",
    ),
    IntegrationField(
        "searxng_url", "URL", "searxng", "url",
        help="En Docker: http://searxng:8080. Vacío = no se usa.",
        placeholder="http://searxng:8080",
    ),
    IntegrationField(
        "openserp_url", "URL", "openserp", "url",
        help="En Docker: http://openserp:7000. Vacío = no se usa.",
        placeholder="http://openserp:7000",
    ),
    IntegrationField(
        "search_api_provider", "API de búsqueda de respaldo", "web", "select", ("serper", "openai"),
        help="Tras SearXNG y OpenSERP. «serper» = Google por API (clave arriba); «openai» = búsqueda web de OpenAI.",
    ),
    IntegrationField("search_api_model", "Modelo de búsqueda (OpenAI)", "web", placeholder="por defecto, el modelo por defecto"),
    IntegrationField(
        "linkedin_web_search_enabled", "LinkedIn vía buscadores", "web", "bool",
        help="Rellena roles vacíos del mapa de decisores con perfiles que listan los buscadores, gratis y antes de Apify.",
    ),
)

BY_KEY = {f.key: f for f in FIELDS}
_TRUE = {"1", "true", "si", "sí", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def normalize(key: str, raw: object) -> str | None:
    """Valor validado y en texto para guardar; ``None`` = borrar (volver al .env).

    Lanza ``ValidationError`` con un mensaje para la vista si no es válido."""
    f = BY_KEY.get(key)
    if f is None:
        raise ValidationError(f"«{key}» no es una integración configurable")
    if raw is None:
        return None
    value = str(raw).strip()
    if value == "":
        return None
    if f.kind == "bool":
        low = value.lower()
        if low in _TRUE:
            return "true"
        if low in _FALSE:
            return "false"
        raise ValidationError(f"{f.label}: usa sí o no")
    if f.kind == "int":
        try:
            n = int(value)
        except ValueError:
            raise ValidationError(f"{f.label}: escribe un número entero") from None
        if not 1 <= n <= 100:
            raise ValidationError(f"{f.label}: debe estar entre 1 y 100")
        return str(n)
    if f.kind == "select" and value not in f.options:
        raise ValidationError(f"{f.label}: elige una de {', '.join(f.options)}")
    if f.kind == "url":
        u = urlparse(value)
        if u.scheme not in ("http", "https") or not u.netloc:
            raise ValidationError(f"{f.label}: escribe una URL completa (https://…)")
    if f.kind == "routes":
        from .llm_routes import RouteConfigError, parse_routes

        try:
            parse_routes(value)
        except RouteConfigError as exc:
            raise ValidationError(f"{f.label}: {exc}") from exc
    if key == "llm_fallback":
        from .llm_routes import RouteConfigError, parse_chain

        try:
            parse_chain(value)
        except RouteConfigError as exc:
            raise ValidationError(f"{f.label}: {exc}") from exc
    if len(value) > 2000:
        raise ValidationError(f"{f.label}: valor demasiado largo")
    return value


def as_setting(key: str, stored: str) -> object:
    """Texto guardado → tipo del atributo de Settings."""
    kind = BY_KEY[key].kind
    if kind == "bool":
        return stored == "true"
    if kind == "int":
        return int(stored)
    return stored


@dataclass
class IntegrationValue:
    key: str
    source: str  # vista | env | ninguno
    value: str | None  # visible para no secretos; enmascarado para secretos
    configured: bool
    updated_at: str | None = None
    updated_by: str | None = None
    extra: dict = field(default_factory=dict)


def apply_overrides(base, store):
    """``base`` (Settings del .env) con lo guardado desde la vista encima.

    Un valor que no se pudo descifrar o que ya no es configurable se ignora:
    esa integración vuelve a su valor del .env en lugar de tumbar el arranque."""
    try:
        stored = store.all()
    except Exception:  # tabla aún no creada, BD no disponible…
        return base
    update = {
        k: as_setting(k, v.value) for k, v in stored.items() if k in BY_KEY and v.value is not None
    }
    return base.model_copy(update=update) if update else base


def mask(value: str | None) -> str | None:
    """«••••EdA»: suficiente para reconocer la clave, inútil para usarla."""
    if not value:
        return None
    tail = value[-4:] if len(value) > 10 else ""
    return f"••••{tail}"
